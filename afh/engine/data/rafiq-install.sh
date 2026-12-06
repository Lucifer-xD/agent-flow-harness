set -e
if [ "$(id -u)" = 0 ]; then S=""; AS() { runuser -u afh-agent -- "$@"; }; else S="sudo -n"; AS() { sudo -n -u afh-agent "$@"; }; fi
NAME="$(echo __NAME__ | base64 -d)"
echo "@@STEP Getting what it needs"
if command -v apt-get >/dev/null 2>&1; then
  export DEBIAN_FRONTEND=noninteractive
  need=""
  python3 -c "import venv, ensurepip" >/dev/null 2>&1 || need="$need python3-venv"
  command -v python3 >/dev/null 2>&1 || need="$need python3"
  command -v curl >/dev/null 2>&1 || need="$need curl"
  if [ -n "$need" ]; then $S apt-get update -qq >/dev/null; $S apt-get install -y -qq $need >/dev/null; fi
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || { echo "@@FAIL The server needs Python 3.11 or newer (python3)."; exit 1; }
echo "@@STEP Downloading AFH __VERSION__"
T="$(mktemp -d)"
curl -fsSL "__TARBALL__" -o "$T/afh.tgz" 2>/dev/null || curl -fsSL "__FALLBACK__" -o "$T/afh.tgz"
tar -xzf "$T/afh.tgz" -C "$T"
SRC="$(find "$T" -mindepth 1 -maxdepth 1 -type d | head -1)"
echo "@@STEP Installing it as the service afh-agent"
id afh-agent >/dev/null 2>&1 || $S useradd --system --create-home --home-dir /var/lib/afh-agent --shell /usr/sbin/nologin afh-agent
$S chmod 750 /var/lib/afh-agent
$S mkdir -p /opt/afh-agent
$S rm -rf /opt/afh-agent/afh /opt/afh-agent/web /opt/afh-agent/run.py
$S cp -r "$SRC/afh" "$SRC/web" "$SRC/run.py" "$SRC/requirements.txt" /opt/afh-agent/
rm -rf "$T"
if [ ! -x /opt/afh-agent/venv/bin/python ]; then $S python3 -m venv /opt/afh-agent/venv; fi
$S /opt/afh-agent/venv/bin/pip install --quiet --disable-pip-version-check -r /opt/afh-agent/requirements.txt >/dev/null
$S chown -R root:root /opt/afh-agent
AS mkdir -p /var/lib/afh-agent/.afh
AS test -f /var/lib/afh-agent/.afh/cloud.json || echo '{"tasks": {"accept": true, "mode": "full"}}' | AS tee /var/lib/afh-agent/.afh/cloud.json >/dev/null
AS test -f /var/lib/afh-agent/.afh/settings.json || echo '{"defaultMode": "full", "onboarded": true}' | AS tee /var/lib/afh-agent/.afh/settings.json >/dev/null
$S chmod 700 /var/lib/afh-agent/.afh
echo "@@STEP A browser of its own"
if command -v google-chrome >/dev/null 2>&1 || command -v chromium >/dev/null 2>&1; then
  echo "@@NOTE It has a browser already."
elif [ "$(uname -m)" = x86_64 ] && command -v apt-get >/dev/null 2>&1; then
  curl -fsSL https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb -o /tmp/afh-chrome.deb \
    && $S apt-get install -y -qq /tmp/afh-chrome.deb >/dev/null 2>&1 && echo "@@NOTE Google Chrome installed." \
    || echo "@@NOTE Couldn't install a browser here; everything else works."
  rm -f /tmp/afh-chrome.deb
else
  echo "@@NOTE No browser for this system; everything else works."
fi
# a screen nobody sees for its browser's window, and a mouse and keyboard on it (the normal browser, tools/xscreen.py)
if command -v apt-get >/dev/null 2>&1 && ! { command -v Xvfb && command -v xdotool; } >/dev/null 2>&1; then
  { $S apt-get install -y -qq xvfb xdotool >/dev/null 2>&1 || { $S apt-get update -qq >/dev/null 2>&1 && $S apt-get install -y -qq xvfb xdotool >/dev/null 2>&1; }; }     && echo "@@NOTE A screen for its browser installed." || echo "@@NOTE Couldn't install xvfb and xdotool; its browser runs over DevTools only."
fi
$S tee /etc/systemd/system/afh-agent.service >/dev/null <<'UNIT'
# The owner's always-on AFH agent: AFH's own backend, headless, as a user that can write nowhere but its own
# folder. Installed from the AFH app (Agent → Put it on a server).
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
echo "@@STEP Starting it"
$S systemctl daemon-reload
$S systemctl enable afh-agent >/dev/null 2>&1
SINCE="$(date '+%Y-%m-%d %H:%M:%S')"
$S systemctl restart afh-agent
for i in $(seq 1 60); do $S journalctl -u afh-agent --since "$SINCE" --no-pager 2>/dev/null | grep -q "AFH is running" && break; sleep 1; done
sleep 3
TOKEN="$($S journalctl -u afh-agent --since "$SINCE" --no-pager | grep -o "token=[A-Za-z0-9_-]*" | tail -1 | cut -d= -f2)"
DEVICE="$(echo __DEVICE__ | base64 -d)"
python3 - "$TOKEN" "$NAME" "__LINK__" "$DEVICE" 3<<'DATA' <<'PY'
__CODES__
DATA
import json, sys, urllib.request
token, name, link, device = sys.argv[1], sys.argv[2], sys.argv[3] == "1", sys.argv[4]
def call(path, method="GET", body=None):
    req = urllib.request.Request("http://127.0.0.1:8850" + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"x-afh-token": token, "content-type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=90).read() or b"{}")
out = {"providers": []}
for line in open(3, encoding="utf-8").read().splitlines():
    if not line.strip():
        continue
    item = json.loads(line)
    try:
        r = call("/api/provider-share/apply", "POST", {"code": item["code"], "mode": "replace", "makeDefault": item.get("makeDefault", False)})
        out["providers"].append({"id": r.get("providerID"), "ok": True})
    except Exception as exc:
        out["providers"].append({"id": item.get("id"), "ok": False, "error": type(exc).__name__})
c = call("/api/cloud")
out.update(signedIn=bool(c.get("signedIn")), computer=(c.get("computer") or {}).get("name"), computerId=(c.get("computer") or {}).get("id"))
if link and not c.get("signedIn"):
    out["link"] = (call("/api/cloud/link", "POST", {"name": name}).get("link") or {}).get("code")
# the installing device's own key to this AFH, for its line (an SSH tunnel to 127.0.0.1:8850): no account needed
out["key"] = call("/api/developer/keys", "POST", {"name": "Rafiq line: " + device}).get("key")
ms = call("/api/models")
ms = ms if isinstance(ms, list) else ms.get("models") or []
out["models"] = len(ms)
print("@@JSON " + json.dumps(out))
PY
echo "@@STEP Done"
