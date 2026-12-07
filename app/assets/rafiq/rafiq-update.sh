set -e
# Brings a Rafiq installed on this server up to the newest AFH, keeping everything it has (/var/lib/afh-agent).
# The phone runs it down its own line when Rafiq there is older than the newest AFH, so nobody updates it by hand.
if [ "$(id -u)" = 0 ]; then S=""; else S="sudo -n"; fi
[ -x /opt/afh-agent/venv/bin/python ] || { echo "@@FAIL Rafiq isn't installed on this server."; exit 1; }
T="$(mktemp -d)"
curl -fsSL "__TARBALL__" -o "$T/afh.tgz"
tar -xzf "$T/afh.tgz" -C "$T"
SRC="$(find "$T" -mindepth 1 -maxdepth 1 -type d | head -1)"
[ -f "$SRC/afh/__init__.py" ] || { rm -rf "$T"; echo "@@FAIL The download wasn't AFH."; exit 1; }
$S rm -rf /opt/afh-agent/afh /opt/afh-agent/web /opt/afh-agent/run.py
$S cp -r "$SRC/afh" "$SRC/web" "$SRC/run.py" "$SRC/requirements.txt" /opt/afh-agent/
rm -rf "$T"
$S /opt/afh-agent/venv/bin/pip install --quiet --disable-pip-version-check -r /opt/afh-agent/requirements.txt >/dev/null
$S chown -R root:root /opt/afh-agent
SINCE="$(date '+%Y-%m-%d %H:%M:%S')"
$S systemctl restart afh-agent
for i in $(seq 1 60); do $S journalctl -u afh-agent --since "$SINCE" --no-pager 2>/dev/null | grep -q "AFH is running" && break; sleep 1; done
V="$(grep -o '__version__ = "[^"]*"' /opt/afh-agent/afh/__init__.py | cut -d'"' -f2)"
echo "@@JSON {\"version\": \"$V\"}"
