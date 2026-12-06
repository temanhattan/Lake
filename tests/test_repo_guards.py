import unittest
from types import SimpleNamespace
from unittest.mock import ANY, patch

from scripts.repo_guards import git_paths, violations


class RepoGuardTests(unittest.TestCase):
    def test_rejects_private_database_and_generated_paths(self):
        samples = [
            "data/synthetic.json", "nested/export.DB", "lake.sqlite-wal",
            "lake.sqlite3-shm", "cache/vectors.npy", "pkg/__pycache__/mod.pyc",
            ".pytest_cache/state", ".venv/Lib/site.py", "web/node_modules/app.js",
        ]
        self.assertEqual(set(violations(samples)), set(samples))

    def test_keeps_normal_source_and_docs(self):
        samples = ["lake/library.py", "docs/imports.md", "tests/fixtures/fake.sql"]
        self.assertEqual(violations(samples), [])

    def test_revision_range_guard_reads_only_changed_path_names(self):
        result = SimpleNamespace(stdout=b"data/synthetic.json\0lake/library.py\0", stderr=b"")
        with patch("scripts.repo_guards.subprocess.run", return_value=result) as run:
            paths = git_paths("staged", "origin/master..scale/track-1-security")
        run.assert_called_once_with(
            ["git", "diff", "--name-only", "-z", "origin/master..scale/track-1-security"],
            check=True, stdout=ANY, stderr=ANY)
        self.assertEqual(violations(paths), ["data/synthetic.json"])


if __name__ == "__main__":
    unittest.main()
