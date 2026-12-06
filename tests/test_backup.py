import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from lake.backup import create_backup, restore_backup
from lake.db import connect
from lake.library import import_chats


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.root = Path(self.temp.name)
        self.db = connect(str(self.root / "source.db"))
        import_chats(self.db, [{"source": "manual", "source_id": "synthetic", "title": "Synthetic backup fixture",
            "messages": [{"role": "user", "content": "fictional backup content"}]}])
        self.backup_dir = self.root / "backup"

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_backup_manifest_restore_integrity_and_no_overwrite(self):
        create_backup(self.db, self.backup_dir)
        manifest = json.loads((self.backup_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["format"], "lake-backup-v1")
        self.assertIn("lake.db", manifest["files"])
        with self.assertRaises(FileExistsError):
            create_backup(self.db, self.backup_dir)
        restored = self.root / "restored.db"
        restore_backup(self.backup_dir, restored)
        copy = sqlite3.connect(restored)
        try:
            self.assertEqual(copy.execute("SELECT title FROM chats").fetchone()[0], "Synthetic backup fixture")
            self.assertEqual(copy.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        finally:
            copy.close()
        with self.assertRaises(FileExistsError):
            restore_backup(self.backup_dir, restored)
        restore_backup(self.backup_dir, restored, overwrite=True)

    def test_tampered_backup_is_rejected_before_restore(self):
        create_backup(self.db, self.backup_dir)
        with (self.backup_dir / "chats.json").open("a", encoding="utf-8") as stream:
            stream.write("tampered")
        target = self.root / "should-not-exist.db"
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            restore_backup(self.backup_dir, target)
        self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
