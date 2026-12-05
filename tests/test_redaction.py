import unittest
import inspect

from lake.redaction import redact_text, redact_tree
from lake.web import Handler
from lake.mcp_server import LakeMCP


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

    def test_message_output_boundaries_keep_shared_redaction(self):
        self.assertIn("redact_tree(obj)", inspect.getsource(Handler._json))
        export_source = inspect.getsource(Handler.do_GET)
        self.assertIn('path.startswith("/api/export/")', export_source)
        self.assertIn('redact_text(d["chat"]["title"])', export_source)
        self.assertIn("redact_text(m['content'])", export_source)
        self.assertIn("delimited(text,self.redact)", inspect.getsource(LakeMCP.get_context_block))
        self.assertIn("sanitize_text(v,self.redact)", inspect.getsource(LakeMCP._wrap))
        self.assertIn('delimited(message["content"],self.redact)', inspect.getsource(LakeMCP.get_chat_excerpt))


if __name__ == "__main__":
    unittest.main()
