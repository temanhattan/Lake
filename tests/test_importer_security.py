import io
import json
import random
import unittest
import zipfile

from lake.library import parse_import, parse_import_report
from lake.db import connect
from lake.library import import_chats


class ImporterSecurityTests(unittest.TestCase):
    def test_rejects_control_surrogate_deep_and_large_text(self):
        for bad in ("nul\0text", "lone\ud800", "hidden\u202e", "x" * 2_000_001):
            with self.subTest(sample=bad[:12]):
                chats, failures = parse_import_report("chat.json", json.dumps({"messages": [{"content": bad}]}))
                self.assertEqual(chats, [])
                self.assertTrue(failures)
        deep = "[]"
        for _ in range(90):
            deep = "[" + deep + "]"
        with self.assertRaises(ValueError):
            parse_import("deep.json", deep)

    def test_zip_path_and_entry_limits(self):
        for entry in ("../escape.txt", "C:/escape.txt", "/escape.txt"):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as archive:
                archive.writestr(entry, "synthetic")
            with self.assertRaises(ValueError):
                parse_import("export.zip", buf.getvalue())

    def test_zip_imports_synthetic_text(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as archive:
            archive.writestr("chat.txt", "User: synthetic question\nAssistant: synthetic answer")
        chats = parse_import("export.zip", buf.getvalue())
        self.assertEqual(len(chats), 1)
        self.assertEqual(chats[0]["messages"][0]["content"], "synthetic question\n")

    def test_bad_chat_is_reported_without_dropping_neighbor(self):
        export = [
            {"id": "one", "title": "Synthetic valid", "messages": [{"role": "user", "content": "safe"}]},
            {"id": "two", "title": "Synthetic invalid", "messages": [{"role": "user", "content": "bad\u0000text"}]},
        ]
        chats, failures = parse_import_report("export.json", json.dumps(export))
        self.assertEqual([chat["title"] for chat in chats], ["Synthetic valid"])
        self.assertEqual([failure["title"] for failure in failures], ["Synthetic invalid"])

    def test_mixed_batch_import_keeps_good_rows_and_reports_middle_failure(self):
        export = [
            {"id": "before", "name": "Synthetic before", "messages": [{"role": "user", "content": "first good"}]},
            {"id": "bad", "name": "Synthetic middle bad", "messages": [{"role": "user", "content": "invalid\u0000body"}]},
            {"id": "after", "name": "Synthetic after", "messages": [{"role": "assistant", "content": "last good"}]},
        ]
        chats, parse_failures = parse_import_report("batch.json", json.dumps(export))
        db = connect(":memory:")
        try:
            report = import_chats(db, chats)
            failures = parse_failures + report["failed"]
            titles = [row[0] for row in db.execute("SELECT title FROM chats ORDER BY source_id")]
            self.assertEqual(titles, ["Synthetic after", "Synthetic before"])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 2)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(report["added"], 2)
            self.assertEqual([failure["title"] for failure in failures], ["Synthetic middle bad"])
        finally:
            db.close()

    def test_seeded_unicode_and_nested_inputs_never_escape_as_parser_crashes(self):
        rng = random.Random(731_044)
        alphabet = ["a", "Z", "0", "\u200b", "\u202e", "\0", "\ud800"]
        for _ in range(100):
            body = "".join(rng.choice(alphabet) for _ in range(rng.randrange(1, 60)))
            encoded = json.dumps({"messages": [{"content": body}]})
            chats, failures = parse_import_report("generated.json", encoded)
            self.assertLessEqual(len(chats), 1)
            self.assertLessEqual(len(failures), 1)


if __name__ == "__main__":
    unittest.main()
