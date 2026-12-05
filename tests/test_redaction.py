import unittest

from lake.redaction import redact_text, redact_tree


class RedactionTests(unittest.TestCase):
    def test_common_credentials_are_redacted(self):
        samples = [
            "ghp_" + "A" * 36,
            "github_pat_" + "B" * 36,
            "AKIA" + "ABCD1234EFGH5678",
            "Bearer " + "eyJhbGciOiJIUzI1NiJ9." + "a" * 12 + "." + "b" * 12,
            "api_key=" + "fictional_key_123456789",
            "password: " + "example-password-12345",
        ]
        for sample in samples:
            with self.subTest(sample=sample[:12]):
                self.assertNotIn(sample.split("=")[-1].split(": ")[-1], redact_text(sample))

    def test_plain_language_and_short_placeholders_are_preserved(self):
        for text in ("token=short", "password: test", "the API key is documented", "AKIA is an example prefix"):
            self.assertEqual(redact_text(text), text)

    def test_recursive_redaction_preserves_non_text_values(self):
        clean = redact_tree({"text": "api_key=" + "x" * 24, "count": 3, "items": ["safe"]})
        self.assertEqual(clean["count"], 3)
        self.assertIn("[REDACTED SECRET]", clean["text"])
        self.assertEqual(clean["items"], ["safe"])


if __name__ == "__main__":
    unittest.main()
