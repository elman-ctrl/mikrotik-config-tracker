"""Review two RouterOS text exports offline."""
import argparse
import json
import re
import sqlite3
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
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS reviews (id INTEGER PRIMARY KEY, utc TEXT, data TEXT)")
        if changes is not None:
            db.execute("INSERT INTO reviews(utc,data) VALUES (?,?)",
                       (datetime.now(timezone.utc).isoformat(), json.dumps(changes)))
            return
        return [dict(id=i, utc=t, changes=json.loads(data))
                for i, t, data in db.execute("SELECT * FROM reviews ORDER BY id DESC")]
