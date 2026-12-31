"""Review two RouterOS text exports offline."""
import argparse
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from difflib import SequenceMatcher
from html import escape
from pathlib import Path

# Only fixed menu labels and strictly typed settings can reach a report.
MENUS = set("""
/interface vlan
/interface bridge
/interface bridge port
/interface ethernet
/interface wireguard
/ip address
/ip route
/ip pool
/ip dns
/ip dhcp-server
/ip dhcp-server network
/ip firewall filter
/ip firewall nat
/ip service
/ppp secret
/system identity
/system script
/user
""".splitlines()[1:])
PUBLIC = re.compile(r"(?:(?:mtu|vlan-id|distance|pvid)=[0-9]{1,5}|disabled=(?:yes|no))")


def parse(text):
    sections = {}
    menu = None
    pending = ""
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not pending and (not line or line.startswith("#")):
            continue
        line = pending + line
        if (len(line) - len(line.rstrip("\\"))) % 2:
            pending = line[:-1]
            if not pending:
                raise ValueError(f"invalid continuation at line {number}")
            continue
        pending = ""
        if re.fullmatch(r"/[a-zA-Z0-9_-]+(?:[ /][a-zA-Z0-9_-]+)*", line):
            menu = "/" + line[1:].replace("/", " ")
        elif menu and re.match(r"^(add|set|enable|disable|remove)\s", line):
            sections.setdefault(menu, []).append(line)
        else:
            raise ValueError(f"unsupported export syntax at line {number}")
    if pending or not sections:
        raise ValueError("incomplete or empty export")
    return sections


def summary(command):
    if command is None:
        return "—"
    verb = command.split()[0]
    # Quoted strings, selectors and scripts are deliberately opaque.
    if any(c in command for c in '"\\[]{};$'):
        return verb + " · masked"
    fields = [word for word in command.split()[1:] if PUBLIC.fullmatch(word)]
    return " ".join([verb, *fields]) + " · masked"


def compare(before, after):
    old, new = parse(before), parse(after)
    changes = []
    for menu in sorted(old.keys() | new.keys()):
        a, b = old.get(menu, []), new.get(menu, [])
        for op, i, j, k, end in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op == "equal":
                continue
            for offset in range(max(j-i, end-k)):
                left = a[i+offset] if i+offset < j else None
                right = b[k+offset] if k+offset < end else None
                kind = "added" if left is None else "removed" if right is None else "changed"
                changes.append(dict(menu=menu if menu in MENUS else "Other menu",
                                    kind=kind, old=i+offset+1 if left else None,
                                    new=k+offset+1 if right else None,
                                    before=summary(left), after=summary(right)))
    return changes


def history(path, changes=None):
    if changes is None:
        # A history lookup must never initialize or modify a supplied database.
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            return [dict(id=i, utc=t, changes=json.loads(data))
                    for i, t, data in db.execute(
                        "SELECT id, utc, data FROM reviews ORDER BY id DESC")]
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS reviews (id INTEGER PRIMARY KEY, utc TEXT, data TEXT)")
        db.execute("INSERT INTO reviews(utc,data) VALUES (?,?)",
                   (datetime.now(timezone.utc).isoformat(), json.dumps(changes)))


def report(rows):
    cards = "".join(f"<div>{kind.title()}<b>{sum(r['kind']==kind for r in rows)}</b></div>"
                    for kind in ("added", "changed", "removed"))
    body = ""
    for row in rows:
        values = [row["menu"], row["kind"], row["old"] or "—", row["new"] or "—",
                  row["before"], row["after"]]
        body += "<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in values) + "</tr>"
    if not body:
        body = '<tr><td colspan="6">No command changes detected.</td></tr>'
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>RouterOS change review</title>
<style>
body{{background:#eff4f7;color:#142e45;font:16px system-ui;margin:6% auto;width:92%;max-width:1040px}}
header{{color:#06645c;letter-spacing:2px;font:bold 13px monospace}}
h1{{letter-spacing:-.04em}}section{{display:flex;gap:12px;margin:26px 0}}
div{{flex:1;background:#16354b;color:white;padding:16px;border-radius:10px}}
b{{display:block;font-size:32px;color:#77ead0}}article{{overflow:auto;border-radius:10px}}
table{{background:white;width:100%;border-collapse:collapse;text-align:left;white-space:nowrap}}
td,th{{padding:16px 12px;border-bottom:1px solid #dae4e8}}
td{{font:14px monospace}}th{{background:#dce8ed}}p{{line-height:1.6;color:#456073}}
</style><header>ROUTEROS / OFFLINE REVIEW</header><h1>Configuration changes</h1>
<section>{cards}</section><article><table><thead><tr><th>Menu</th><th>Change</th>
<th>Old #</th><th>New #</th><th>Before</th><th>After</th></tr></thead>
<tbody>{body}</tbody></table></article>
<p>Numbers indicate command positions within each menu. Identical summaries can hide a change
in a masked field. Review the original exports privately before applying changes.</p></html>"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    diff = commands.add_parser("diff")
    diff.add_argument("before", type=Path)
    diff.add_argument("after", type=Path)
    diff.add_argument("--html", type=Path)
    diff.add_argument("--db", type=Path)
    diff.add_argument("--check", action="store_true", help="exit 1 on drift")
    commands.add_parser("history").add_argument("db", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "history":
            if not args.db.is_file():
                parser.error("history file missing")
            print(json.dumps(history(args.db), indent=2))
            return 0
        rows = compare(args.before.read_text(encoding="utf-8-sig"),
                       args.after.read_text(encoding="utf-8-sig"))
        if args.html:
            with args.html.open("x", encoding="utf-8") as output:
                output.write(report(rows))
        if args.db:
            history(args.db, rows)
        print(json.dumps(rows, indent=2))
        return int(args.check and bool(rows))
    except UnicodeError:
        parser.error("expected UTF-8 text exports")
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
