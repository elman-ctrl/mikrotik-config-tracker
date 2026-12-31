# MikroTik Config Tracker

Review a RouterOS change window without sending router exports to a server. This offline Python CLI compares two local text exports, produces a masked report and optionally records reviews in SQLite.

![Synthetic review of a branch router](template/previews/preview.png)

## Run the branch office demo

Use Python 3.11+ with the standard library. Run from the repository root.

```sh
python frontend/tracker.py diff template/examples/before.rsc template/examples/after.rsc --html review.html --db reviews.db
python frontend/tracker.py history reviews.db
python -m unittest discover -s frontend -v
```

Open `review.html` in a browser. Use a new filename for each report to avoid overwriting earlier evidence. Reuse the database to append timestamped reviews. History opens an existing Tracker review database read-only and returns JSON with the newest review first. Missing databases or databases without a reviews table are errors; a history lookup never initializes them.

| Observation | What to verify |
| --- | --- |
| VLAN 20 added | Check that the guest VLAN was approved. |
| Pool removed | Confirm that no clients still depend on the old pool. |
| Route distance changed from 1 to 2 | Confirm the intended route preference. |
| PPP entry changed with identical summaries | Both credentials are hidden. Check the rotation record privately. |

The files under examples are fictional excerpts for testing. Do not import them into a router.

## Automation

```sh
python frontend/tracker.py diff template/examples/before.rsc template/examples/after.rsc --check
```

Standard output contains a JSON array. Exit code 0 means success, 1 indicates differences when using --check and 2 indicates an input or processing error. The example above intentionally exits 1. A partial output may exist if a later database write fails.

## Comparison and privacy

1. Read UTF-8 section-based exports with menu headings on separate lines. Skip blank lines and standalone comments. Join backslash continuations.
2. Compare ordered command strings within each menu using Python's SequenceMatcher. Compare before masking so credential-only changes are detectable.
3. Report one-based command positions, recognized menu names and command verbs. Only simple unquoted commands can expose numeric mtu, vlan-id, distance, pvid and yes/no disabled values. Other values are suppressed. Unrecognized menus share the label Other menu.
4. Save only the reduced change rows and review metadata. No original files, device names, raw commands or credential hashes are needed to retrieve a review.

Keep original exports outside the repository. Use exports with sensitive fields hidden whenever possible. Review reports privately because menu names, counts and numeric settings may reveal network details. SQLite history is local and unencrypted. Keep a separate database per device.

## Scope

This is a textual review aid for small to medium exports. It handles add, set, enable, disable and remove commands in the supplied format. Binary backups, inline menu commands, arbitrary scripts and full RouterOS grammar are outside scope. Formatting changes inside commands can appear as drift. Reordering whole menus is ignored. Moved commands may appear as removals and additions. Replacement blocks are paired by position, so check the originals for object identity. The tool never connects to a router or applies configuration.

## Workspace

The Python command-line interfaces live in `frontend/` and sample inputs in `template/`. Run `docker compose run --rm demo` or use the optional pnpm shortcuts `pnpm demo` and `pnpm test` with Python on PATH.
