set -e
# Gives a phone or a computer its own key to the Rafiq already on this server, for its line (an SSH tunnel to
# 127.0.0.1:8850). The key is printed once, here, to the SSH connection that asked: it goes nowhere else.
if [ "$(id -u)" = 0 ]; then S=""; else S="sudo -n"; fi
$S systemctl cat afh-agent >/dev/null 2>&1 || { echo "@@FAIL Rafiq isn't on this server yet."; exit 1; }
DEVICE="$(echo __DEVICE__ | base64 -d)"
TOKEN="$($S journalctl -u afh-agent --no-pager 2>/dev/null | grep -o "token=[A-Za-z0-9_-]*" | tail -1 | cut -d= -f2)"
key() { python3 - "$1" "$DEVICE" <<'PY'
import json, sys, urllib.request
req = urllib.request.Request("http://127.0.0.1:8850/api/developer/keys", method="POST", data=json.dumps({"name": "Rafiq line: " + sys.argv[2]}).encode(),
                             headers={"x-afh-token": sys.argv[1], "content-type": "application/json"})
v = json.loads(urllib.request.urlopen(req, timeout=30).read())
ver = json.loads(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8850/api/developer", headers={"x-afh-token": sys.argv[1]}), timeout=10).read() or b"{}")
print("@@JSON " + json.dumps({"key": v["key"], "version": ver.get("version")}))
PY
}
if [ -n "$TOKEN" ] && key "$TOKEN" 2>/dev/null; then exit 0; fi
echo "@@STEP Waking it up"
SINCE="$(date '+%Y-%m-%d %H:%M:%S')"
$S systemctl restart afh-agent
for i in $(seq 1 60); do $S journalctl -u afh-agent --since "$SINCE" --no-pager 2>/dev/null | grep -q "AFH is running" && break; sleep 1; done
sleep 2
TOKEN="$($S journalctl -u afh-agent --since "$SINCE" --no-pager | grep -o "token=[A-Za-z0-9_-]*" | tail -1 | cut -d= -f2)"
key "$TOKEN" || { echo "@@FAIL Rafiq is on this server but didn't answer. Install it again from AFH."; exit 1; }
