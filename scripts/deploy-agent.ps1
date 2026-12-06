# Put this checkout's AFH on the server as the owner's always-on agent, or update the one that is there.
# (The app does the same from Agent → Put it on a server, with the released code: afh/engine/agent_install.py.)
#
#   powershell -ExecutionPolicy Bypass -File scripts/deploy-agent.ps1
#
# The agent is AFH's own backend, headless (run.py --headless), as the system user afh-agent that can write
# nowhere but its own folder: code in /opt/afh-agent (root-owned, with its own venv), its AFH home in
# /var/lib/afh-agent/.afh, the service afh-agent on 127.0.0.1:8850. Nothing listens on the network: the agent
# reaches the owner's other computers through the AFH account (one outgoing socket to the relay).
# A first install leaves it signed out and switched on for tasks in Full mode; link it to the account with the
# code this script prints, and give it a model provider (see the note at the end). An update keeps its home,
# its sign-ins, its conversation and its memory.
# Uses this computer's SSH key for the server in AFH_AGENT_SERVER, AFH_SERVER or deploy\server.local (user@host).

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$serverFile = Join-Path $root "deploy\server.local"
$hostname = if ($env:AFH_AGENT_SERVER) { $env:AFH_AGENT_SERVER } elseif ($env:AFH_SERVER) { $env:AFH_SERVER } elseif (Test-Path $serverFile) { (Get-Content $serverFile -Raw).Trim() } else { throw "Set AFH_AGENT_SERVER, or put user@host in deploy\server.local" }
$ssh = @("-o", "BatchMode=yes", "-o", "ConnectTimeout=30")

# The connection to the server drops now and then, often right after an upload. A copy is safe to repeat; the
# install is repeated only when ssh itself could not connect (255).
function Invoke-Step([string]$what, [scriptblock]$step, [switch]$OnlyIfNoConnection) {
  for ($n = 1; $n -le 8; $n++) {
    & $step
    if ($LASTEXITCODE -eq 0) { return }
    if ($OnlyIfNoConnection -and $LASTEXITCODE -ne 255) { break }
    Write-Host "    ${what}: no connection (try $n of 8), waiting"
    Start-Sleep -Seconds 20
  }
  throw "$what failed"
}

$tmp = Join-Path $env:TEMP "afh-agent.tgz"
Write-Host "==> Packing AFH"
Push-Location $root
git archive --format=tar.gz -o $tmp HEAD afh web run.py requirements.txt
$packed = $LASTEXITCODE
Pop-Location
if ($packed -ne 0) { throw "git archive failed" }

Write-Host "==> Uploading"
Invoke-Step "upload" { scp @ssh -q $tmp "${hostname}:/tmp/afh-agent.tgz" }

$remote = @'
set -e
id afh-agent >/dev/null 2>&1 || sudo useradd --system --create-home --home-dir /var/lib/afh-agent --shell /usr/sbin/nologin afh-agent
sudo chmod 750 /var/lib/afh-agent
sudo rm -rf /opt/afh-agent/afh /opt/afh-agent/web /opt/afh-agent/run.py
sudo mkdir -p /opt/afh-agent
sudo tar -xzf /tmp/afh-agent.tgz -C /opt/afh-agent
rm -f /tmp/afh-agent.tgz
if [ ! -x /opt/afh-agent/venv/bin/python ]; then sudo python3 -m venv /opt/afh-agent/venv; fi
sudo /opt/afh-agent/venv/bin/pip install --quiet --disable-pip-version-check -r /opt/afh-agent/requirements.txt 2>&1 | tail -3
sudo chown -R root:root /opt/afh-agent
sudo -u afh-agent mkdir -p /var/lib/afh-agent/.afh
sudo -u afh-agent test -f /var/lib/afh-agent/.afh/cloud.json || echo '{"tasks": {"accept": true, "mode": "full"}}' | sudo -u afh-agent tee /var/lib/afh-agent/.afh/cloud.json >/dev/null
sudo -u afh-agent test -f /var/lib/afh-agent/.afh/settings.json || echo '{"defaultMode": "full", "onboarded": true}' | sudo -u afh-agent tee /var/lib/afh-agent/.afh/settings.json >/dev/null
sudo chmod 700 /var/lib/afh-agent/.afh
{ command -v Xvfb && command -v xdotool; } >/dev/null 2>&1 || sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq xvfb xdotool >/dev/null 2>&1 || true
sudo tee /etc/systemd/system/afh-agent.service >/dev/null <<'UNIT'
# The owner's always-on AFH agent: AFH's own backend, headless, as a user that can write nowhere but its own
# folder. Installed by scripts/deploy-agent.ps1.
[Unit]
Description=AFH agent (always-on Agent Flow Harness)
After=network-online.target
Wants=network-online.target

[Service]
User=afh-agent
Group=afh-agent
WorkingDirectory=/var/lib/afh-agent
Environment=AFH_HOME=/var/lib/afh-agent/.afh
Environment=HOME=/var/lib/afh-agent
Environment=PYTHONUNBUFFERED=1
Environment=AFH_BROWSER_NO_SANDBOX=1
ExecStart=/opt/afh-agent/venv/bin/python /opt/afh-agent/run.py --headless --port 8850
Restart=always
RestartSec=5
MemoryMax=1200M
CPUQuota=150%
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=/var/lib/afh-agent
InaccessiblePaths=-/var/lib/afh-relay -/etc/afh-relay.env -/etc/letsencrypt -/var/www

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable afh-agent >/dev/null 2>&1
sudo systemctl restart afh-agent
for i in $(seq 1 40); do sudo journalctl -u afh-agent --since "-45s" --no-pager 2>/dev/null | grep -q "AFH is running" && break; sleep 1; done
sleep 5
T=$(sudo journalctl -u afh-agent -n 300 --no-pager | grep -o "token=[A-Za-z0-9_-]*" | tail -1 | cut -d= -f2)
python3 - "$T" <<'PY'
import json, sys, urllib.request
T = sys.argv[1]
def call(path, method="GET", body=None):
    req = urllib.request.Request("http://127.0.0.1:8850" + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"x-afh-token": T, "content-type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read() or b"{}")
c = call("/api/cloud")
info = call("/api/info") if False else {}
print("AFH agent:", "signed in as " + str((c.get("computer") or {}).get("name")) if c.get("signedIn") else "NOT signed in", "| state:", c.get("state"), "| takes tasks:", c.get("tasks"))
if not c.get("signedIn"):
    l = (call("/api/cloud/link", "POST", {"name": "Server agent"}).get("link") or {})
    print("To add it to your AFH account, open", l.get("url"), "and approve the code", l.get("code"))
ms = call("/api/models")
ms = ms if isinstance(ms, list) else ms.get("models") or []
print("models it can use:", len(ms), "(none: copy a provider's sign-in into /var/lib/afh-agent/.afh/providers.json)" if not ms else "")
PY
systemctl is-active afh-agent
'@
$script = Join-Path $env:TEMP "afh-agent-install.sh"
[IO.File]::WriteAllText($script, ($remote -replace "`r", ""), (New-Object Text.UTF8Encoding $false))
Invoke-Step "install script copy" { scp @ssh -q $script "${hostname}:/tmp/afh-agent-install.sh" }
Write-Host "==> Installing on the server"
Invoke-Step "remote install" { ssh @ssh $hostname 'bash /tmp/afh-agent-install.sh; s=$?; rm -f /tmp/afh-agent-install.sh; exit $s' } -OnlyIfNoConnection
Remove-Item $script, $tmp -ErrorAction SilentlyContinue
Write-Host "Done: the agent is running on the server." -ForegroundColor Green
