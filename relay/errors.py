"""Error reports from AFH apps that turned them on (afh/reports.py), grouped into issues.

Each report has a fingerprint: the same problem on any computer, any number of times, is one issue
with a count, the installs it hit, the versions it shows up in and its last reports in full. A
resolved issue that comes back opens again, marked as a regression. Kept in its own database, apart
from the accounts. Only the site owner reads it (website/admin.html → Errors).
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from pathlib import Path

DB_PATH = Path(os.environ.get("AFH_ERRORS_DB", "/var/lib/afh-relay/errors.db"))
KINDS = ("exception", "provider", "client", "crash")
FIELDS = ("id", "time", "install", "kind", "title", "fingerprint", "count", "app", "breadcrumbs", "exception", "provider", "client", "crash", "context")
MAX_REPORT = 64 * 1024
KEEP_EVENTS = 40  # newest reports kept in full per issue
KEEP_DAYS = 180
STATUSES = ("open", "resolved", "ignored")
HEX = re.compile(r"^[0-9a-f]{8,40}$")


class ClosingConnection(sqlite3.Connection):
    """`with db() as con:` closes the connection at the end (a plain one stays open until collected)."""

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


def db() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None, factory=ClosingConnection)
    con.row_factory = sqlite3.Row
    return con


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with db() as con:
        con.execute("PRAGMA journal_mode = WAL")
        con.executescript("""
            CREATE TABLE IF NOT EXISTS issues (
                fp TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL,
                first_seen REAL NOT NULL, last_seen REAL NOT NULL, events INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'open', note TEXT NOT NULL DEFAULT '',
                first_version TEXT, last_version TEXT, regressed INTEGER NOT NULL DEFAULT 0,
                resolved_at REAL, resolved_version TEXT, provider TEXT, status_code INTEGER);
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY, fp TEXT NOT NULL, time REAL NOT NULL, sent REAL, install TEXT,
                version TEXT, os TEXT, count INTEGER NOT NULL DEFAULT 1, data TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS events_fp ON events(fp, time);
            CREATE INDEX IF NOT EXISTS events_time ON events(time);
            CREATE TABLE IF NOT EXISTS installs (
                fp TEXT NOT NULL, install TEXT NOT NULL, first REAL NOT NULL, last REAL NOT NULL,
                PRIMARY KEY (fp, install));
            CREATE INDEX IF NOT EXISTS installs_last ON installs(last);
            CREATE TABLE IF NOT EXISTS daily (
                fp TEXT NOT NULL, day TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY (fp, day));
        """)


def _day(t: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(t))


def version_key(v: str | None) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4]) or (0,)


def clean(item) -> dict | None:
    """One report as the app sent it, checked; None if it isn't one."""
    if not isinstance(item, dict):
        return None
    out = {k: item[k] for k in FIELDS if k in item}
    if out.get("kind") not in KINDS or not HEX.match(str(out.get("fingerprint") or "")):
        return None
    if not re.fullmatch(r"[0-9a-f]{16,40}", str(out.get("id") or "")) or not re.fullmatch(r"[0-9a-f]{32}", str(out.get("install") or "")):
        return None
    out["title"] = str(out.get("title") or "")[:200] or "(no title)"
    try:
        out["count"] = max(1, min(int(out.get("count") or 1), 10_000))
    except (TypeError, ValueError):
        out["count"] = 1
    if not isinstance(out.get("app"), dict):
        out["app"] = {}
    if len(json.dumps(out, ensure_ascii=False)) > MAX_REPORT:
        return None
    return out


def ingest(items: list) -> int:
    now = time.time()
    accepted = 0
    with db() as con:
        for raw in items:
            r = clean(raw)
            if not r:
                continue
            fp, app = r["fingerprint"], r["app"]
            version = str(app.get("version") or "")[:40]
            osname = str(app.get("os") or "")[:120]
            if con.execute("SELECT 1 FROM events WHERE id = ?", (r["id"],)).fetchone():
                continue  # sent twice (a retry after a lost answer)
            prov = r.get("provider") if isinstance(r.get("provider"), dict) else {}
            row = con.execute("SELECT * FROM issues WHERE fp = ?", (fp,)).fetchone()
            if not row:
                con.execute("INSERT INTO issues (fp, kind, title, first_seen, last_seen, events, first_version, last_version, provider, status_code) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (fp, r["kind"], r["title"], now, now, r["count"], version, version, str(prov.get("kind") or "")[:60] or None,
                             prov.get("status") if isinstance(prov.get("status"), int) else None))
            else:
                status, regressed = row["status"], row["regressed"]
                if status == "resolved" and (not row["resolved_version"] or version_key(version) > version_key(row["resolved_version"])):
                    status, regressed = "open", 1  # it came back after it was fixed
                newer = version if version_key(version) >= version_key(row["last_version"]) else row["last_version"]
                con.execute("UPDATE issues SET last_seen = ?, events = events + ?, last_version = ?, status = ?, regressed = ? WHERE fp = ?",
                            (now, r["count"], newer, status, regressed, fp))
            con.execute("INSERT INTO events (id, fp, time, sent, install, version, os, count, data) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (r["id"], fp, now, (r.get("time") or 0) / 1000 if isinstance(r.get("time"), (int, float)) else None,
                         r["install"], version, osname, r["count"], json.dumps(r, ensure_ascii=False)))
            con.execute("DELETE FROM events WHERE fp = ? AND id NOT IN (SELECT id FROM events WHERE fp = ? ORDER BY time DESC LIMIT ?)",
                        (fp, fp, KEEP_EVENTS))
            con.execute("INSERT INTO installs (fp, install, first, last) VALUES (?, ?, ?, ?) ON CONFLICT(fp, install) DO UPDATE SET last = excluded.last",
                        (fp, r["install"], now, now))
            con.execute("INSERT INTO daily (fp, day, n) VALUES (?, ?, ?) ON CONFLICT(fp, day) DO UPDATE SET n = n + excluded.n",
                        (fp, _day(now), r["count"]))
            accepted += 1
        if accepted and int(now) % 50 == 0:  # now and then, forget what is very old
            old = now - KEEP_DAYS * 86400
            con.execute("DELETE FROM events WHERE time < ?", (old,))
            con.execute("DELETE FROM daily WHERE day < ?", (_day(old),))
    return accepted


def _days(n: int) -> list[str]:
    now = time.time()
    return [_day(now - i * 86400) for i in range(n - 1, -1, -1)]


def overview(days: int = 14, status: str = "", kind: str = "", q: str = "", version: str = "", sort: str = "recent") -> dict:
    days = max(1, min(int(days or 14), 180))
    span = _days(days)
    since_day, since = span[0], time.time() - days * 86400
    with db() as con:
        one = lambda sql, *a: con.execute(sql, a).fetchone()[0] or 0  # noqa: E731
        summary = {
            "eventsToday": one("SELECT SUM(n) FROM daily WHERE day = ?", span[-1]),
            "eventsPeriod": one("SELECT SUM(n) FROM daily WHERE day >= ?", since_day),
            "newIssues": one("SELECT COUNT(*) FROM issues WHERE first_seen >= ?", since),
            "open": one("SELECT COUNT(*) FROM issues WHERE status = 'open'"),
            "regressions": one("SELECT COUNT(*) FROM issues WHERE status = 'open' AND regressed = 1"),
            "installs": one("SELECT COUNT(DISTINCT install) FROM installs WHERE last >= ?", since),
            "issues": one("SELECT COUNT(*) FROM issues"),
        }
        chart: dict[str, dict[str, int]] = {d: {k: 0 for k in KINDS} for d in span}
        for r in con.execute("SELECT d.day, i.kind, SUM(d.n) n FROM daily d JOIN issues i ON i.fp = d.fp WHERE d.day >= ? GROUP BY d.day, i.kind", (since_day,)):
            if r["day"] in chart:
                chart[r["day"]][r["kind"]] = r["n"]
        by_kind = {r["kind"]: r["n"] for r in con.execute(
            "SELECT i.kind, SUM(d.n) n FROM daily d JOIN issues i ON i.fp = d.fp WHERE d.day >= ? GROUP BY i.kind", (since_day,))}
        providers = [dict(r) for r in con.execute(
            "SELECT i.provider AS name, SUM(d.n) AS n, COUNT(DISTINCT i.fp) AS issues FROM daily d JOIN issues i ON i.fp = d.fp "
            "WHERE d.day >= ? AND i.kind = 'provider' AND i.provider IS NOT NULL GROUP BY i.provider ORDER BY n DESC LIMIT 8", (since_day,))]
        versions = [dict(r) for r in con.execute(
            "SELECT version AS name, SUM(count) AS n FROM events WHERE time >= ? GROUP BY version ORDER BY n DESC LIMIT 8", (since,))]
        systems = [dict(r) for r in con.execute(
            "SELECT substr(os, 1, instr(os || ' (', ' (') - 1) AS name, SUM(count) AS n FROM events WHERE time >= ? GROUP BY name ORDER BY n DESC LIMIT 6", (since,))]

        where, args = ["1 = 1"], []
        if status in STATUSES:
            where.append("i.status = ?")
            args.append(status)
        if kind in KINDS:
            where.append("i.kind = ?")
            args.append(kind)
        if q:
            where.append("(i.title LIKE ? OR i.fp LIKE ? OR i.provider LIKE ? OR i.note LIKE ?)")
            args += [f"%{q}%", f"{q}%", f"%{q}%", f"%{q}%"]
        if version:
            where.append("i.fp IN (SELECT fp FROM events WHERE version = ?)")
            args.append(version)
        order = {"events": "period DESC, i.last_seen DESC", "installs": "installs DESC, i.last_seen DESC",
                 "new": "i.first_seen DESC"}.get(sort, "i.last_seen DESC")
        rows = con.execute(
            f"SELECT i.*, (SELECT COALESCE(SUM(n), 0) FROM daily d WHERE d.fp = i.fp AND d.day >= ?) AS period, "
            f"(SELECT COUNT(*) FROM installs s WHERE s.fp = i.fp) AS installs FROM issues i WHERE {' AND '.join(where)} ORDER BY {order} LIMIT 300",
            [since_day] + args).fetchall()
        spark_days = _days(14)
        sparks: dict[str, dict[str, int]] = {}
        if rows:
            marks = ",".join("?" * len(rows))
            for r in con.execute(f"SELECT fp, day, n FROM daily WHERE day >= ? AND fp IN ({marks})", [spark_days[0]] + [r["fp"] for r in rows]):
                sparks.setdefault(r["fp"], {})[r["day"]] = r["n"]
        issues = [{**_issue(r), "period": r["period"], "installs": r["installs"],
                   "spark": [sparks.get(r["fp"], {}).get(d, 0) for d in spark_days]} for r in rows]
        all_versions = [r[0] for r in con.execute("SELECT DISTINCT version FROM events WHERE version != '' ORDER BY time DESC LIMIT 30")]
    return {"days": days, "summary": summary, "chart": [{"day": d, **chart[d]} for d in span], "byKind": by_kind,
            "providers": providers, "versions": versions, "systems": systems, "issues": issues,
            "allVersions": sorted(set(all_versions), key=version_key, reverse=True)}


def _issue(r: sqlite3.Row) -> dict:
    return {"fp": r["fp"], "kind": r["kind"], "title": r["title"], "firstSeen": r["first_seen"], "lastSeen": r["last_seen"],
            "events": r["events"], "status": r["status"], "note": r["note"], "firstVersion": r["first_version"],
            "lastVersion": r["last_version"], "regressed": bool(r["regressed"]), "resolvedAt": r["resolved_at"],
            "resolvedVersion": r["resolved_version"], "provider": r["provider"], "statusCode": r["status_code"]}


def issue(fp: str) -> dict | None:
    with db() as con:
        row = con.execute("SELECT * FROM issues WHERE fp = ?", (fp,)).fetchone()
        if not row:
            return None
        events = [{**json.loads(r["data"]), "received": r["time"]} for r in con.execute(
            "SELECT data, time FROM events WHERE fp = ? ORDER BY time DESC LIMIT ?", (fp, KEEP_EVENTS))]
        span = _days(30)
        daily = {r["day"]: r["n"] for r in con.execute("SELECT day, n FROM daily WHERE fp = ? AND day >= ?", (fp, span[0]))}
        versions = [dict(r) for r in con.execute(
            "SELECT version AS name, SUM(count) AS n FROM events WHERE fp = ? GROUP BY version ORDER BY n DESC", (fp,))]
        systems = [dict(r) for r in con.execute(
            "SELECT substr(os, 1, instr(os || ' (', ' (') - 1) AS name, SUM(count) AS n FROM events WHERE fp = ? GROUP BY name ORDER BY n DESC", (fp,))]
        installs = con.execute("SELECT COUNT(*) FROM installs WHERE fp = ?", (fp,)).fetchone()[0]
    return {**_issue(row), "installs": installs, "reports": events, "daily": [{"day": d, "n": daily.get(d, 0)} for d in span],
            "versions": versions, "systems": systems}


def update(fp: str, status: str | None = None, note: str | None = None) -> dict | None:
    with db() as con:
        row = con.execute("SELECT * FROM issues WHERE fp = ?", (fp,)).fetchone()
        if not row:
            return None
        if status in STATUSES:
            if status == "resolved":
                con.execute("UPDATE issues SET status = 'resolved', regressed = 0, resolved_at = ?, resolved_version = last_version WHERE fp = ?",
                            (time.time(), fp))
            else:
                con.execute("UPDATE issues SET status = ?, regressed = CASE WHEN ? = 'open' THEN regressed ELSE 0 END WHERE fp = ?", (status, status, fp))
        if note is not None:
            con.execute("UPDATE issues SET note = ? WHERE fp = ?", (str(note)[:4000], fp))
    return issue(fp)


def delete(fp: str) -> bool:
    with db() as con:
        n = con.execute("DELETE FROM issues WHERE fp = ?", (fp,)).rowcount
        for table in ("events", "installs", "daily"):
            con.execute(f"DELETE FROM {table} WHERE fp = ?", (fp,))
    return bool(n)
