import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path

from tracker import compare, history, main, parse, report


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.a = Path("template/examples/before.rsc").read_text()
        self.b = Path("template/examples/after.rsc").read_text()
        self.rows = compare(self.a, self.b)

    def test_example(self):
        self.assertCountEqual([r["kind"] for r in self.rows],
                              ["added", "removed", "changed", "changed"])
        self.assertIn("distance=2", report(self.rows))

    def test_headers(self):
        self.assertEqual(compare(self.a, "# new date\n" + self.a), [])

    def test_wrapping(self):
        self.assertEqual(compare(self.a, self.a.replace(" mtu", " \\\n    mtu")), [])

    def test_duplicates(self):
        self.assertEqual(len(compare(self.b, self.b + self.b.splitlines()[-1])), 1)

    def test_order(self):
        self.assertTrue(compare("/ip route\nadd distance=1\nadd distance=2",
                                "/ip route\nadd distance=2\nadd distance=1"))

    def test_invalid(self):
        for text in ("", "# only", "add name=private", "/ip route\nset x=1\\"):
            with self.assertRaises(ValueError):
                parse(text)

    def test_masked_rotation(self):
        new = self.a.replace("example A", "NEVER_STORE <script> distance=12345")
        rows = compare(self.a, new)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["before"], rows[0]["after"])
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "audit.db"
            history(db, rows)
            history(db, [])
            self.assertEqual(history(db)[1]["changes"], rows)
            for token in ("NEVER_STORE", "example A", "<script>", "12345"):
                self.assertNotIn(token, report(rows) + json.dumps(rows))
                self.assertNotIn(token.encode(), db.read_bytes())

    def test_unknown_section(self):
        rows = compare(self.a, self.a + "/private-name\nadd key=hidden")
        self.assertNotIn("private-name", report(rows))

    def test_check(self):
        with redirect_stdout(io.StringIO()):
            for filename, expected in (("after", 1), ("before", 0)):
                self.assertEqual(main(["diff", "template/examples/before.rsc",
                                       f"template/examples/{filename}.rsc", "--check"]), expected)


    def test_history_cli_does_not_initialize_an_unrelated_database(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "unrelated.db"
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute("CREATE TABLE inventory (id INTEGER)")
                conn.execute("INSERT INTO inventory VALUES (42)")
            original = db.read_bytes()
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    main(["history", str(db)])
                self.assertEqual(error.exception.code, 2)
            self.assertEqual(db.read_bytes(), original)
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT * FROM inventory").fetchall(), [(42,)])
                self.assertEqual(conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'").fetchall(), [("inventory",)])

    def test_history_read_does_not_create_missing_database(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "missing.db"
            with self.assertRaises(sqlite3.OperationalError):
                history(db)
            self.assertFalse(db.exists())

    def test_history_read_preserves_existing_bytes_and_handles_special_path(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "audit # example.db"
            history(db, self.rows)
            history(db, [])
            original = db.read_bytes()
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["history", str(db)]), 0)
            reviews = json.loads(output.getvalue())
            self.assertEqual([r["changes"] for r in reviews], [[], self.rows])
            self.assertEqual(db.read_bytes(), original)
