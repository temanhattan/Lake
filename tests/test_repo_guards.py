import unittest

from scripts.repo_guards import violations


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


if __name__ == "__main__":
    unittest.main()
