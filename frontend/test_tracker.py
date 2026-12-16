import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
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
