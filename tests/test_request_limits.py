import io
import json
import tempfile
import unittest
from email.message import Message
from unittest.mock import patch

from lake.config import Config
from lake.db import connect
from lake.web import Handler, MAX_JSON_BODY_BYTES


class CountingReader(io.BytesIO):
    def __init__(self, value=b""):
        super().__init__(value)
        self.read_calls = 0

    def read(self, size=-1):
        self.read_calls += 1
        return super().read(size)


class RequestLimitTests(unittest.TestCase):
    def setUp(self):
        self.handler = object.__new__(Handler)
        self.handler.db = connect(":memory:")
        self.handler.config = Config(max_import_bytes=8, session_auth=False)
        self.handler.semantic = None
        self.handler.jobs = type("Jobs", (), {"enqueue": lambda *args, **kwargs: None})()
        self.handler.embeddings = None
        self.handler.headers = Message()
        self.handler.headers["Host"] = "127.0.0.1:8765"
        self.handler.headers["Origin"] = "http://127.0.0.1:8765"
        self.handler.send_response = lambda *args: None
        self.handler.send_header = lambda *args: None
        self.handler.end_headers = lambda: None
        self.handler.path = "/api/project"
        self.handler.wfile = io.BytesIO()
        self.handler.rfile = CountingReader()

    def tearDown(self):
        self.handler.db.close()

    def post(self, path, body=b"{}", content_length=None):
        self.handler.path = path
        self.handler.headers = Message()
        self.handler.headers["Host"] = "127.0.0.1:8765"
        self.handler.headers["Origin"] = "http://127.0.0.1:8765"
        self.handler.headers["Content-Type"] = "application/json"
        if content_length is not None:
            self.handler.headers["Content-Length"] = str(content_length)
        elif body is not None:
            self.handler.headers["Content-Length"] = str(len(body))
        self.handler.rfile = CountingReader(body or b"")
        self.handler.wfile = io.BytesIO()
        status = []
        self.handler.send_response = lambda code, *args: status.append(code)
        self.handler.do_POST()
        response = json.loads(self.handler.wfile.getvalue())
        return (status[0] if status else 200), response, self.handler.rfile

    def test_missing_negative_and_non_numeric_content_length_are_structured(self):
        self.handler.path = "/api/project"
        self.handler.headers = Message()
        self.handler.headers["Host"] = "127.0.0.1:8765"
        self.handler.headers["Origin"] = "http://127.0.0.1:8765"
        self.handler.rfile = CountingReader(b"ignored")
        self.handler.wfile = io.BytesIO()
        status = []
        self.handler.send_response = lambda code, *args: status.append(code)
        self.handler.do_POST()
        self.assertEqual(status, [411])
        self.assertEqual(json.loads(self.handler.wfile.getvalue())["error"], "Content-Length is required")

        for value in ("-1", "nope"):
            code, result, reader = self.post("/api/project", b"ignored", value)
            self.assertEqual(code, 400)
            self.assertIn("error", result)
            self.assertEqual(reader.read_calls, 0)

    def test_duplicate_length_and_chunked_transfer_are_rejected_before_read(self):
        self.handler.path = "/api/project"
        self.handler.headers = Message()
        self.handler.headers["Host"] = "127.0.0.1:8765"
        self.handler.headers["Origin"] = "http://127.0.0.1:8765"
        self.handler.headers.add_header("Content-Length", "2")
        self.handler.headers.add_header("Content-Length", "2")
        self.handler.rfile = CountingReader(b"{}")
        self.handler.wfile = io.BytesIO()
        statuses = []
        self.handler.send_response = lambda code, *args: statuses.append(code)
        self.handler.do_POST()
        self.assertEqual(statuses, [400])
        self.assertEqual(self.handler.rfile.read_calls, 0)

        self.handler.headers["Transfer-Encoding"] = "chunked"
        self.handler.headers.replace_header("Content-Length", "2")
        self.handler.wfile = io.BytesIO()
        statuses.clear()
        self.handler.do_POST()
        self.assertEqual(statuses, [400])
        self.assertIn("Transfer-Encoding", json.loads(self.handler.wfile.getvalue())["error"])
        self.assertEqual(self.handler.rfile.read_calls, 0)

    def test_oversize_json_and_import_are_rejected_without_reading(self):
        code, result, reader = self.post("/api/project", b"", MAX_JSON_BODY_BYTES + 1)
        self.assertEqual(code, 413)
        self.assertIn("too large", result["error"])
        self.assertEqual(reader.read_calls, 0)

        code, result, reader = self.post("/api/import", b"", 9)
        self.assertEqual(code, 413)
        self.assertEqual(reader.read_calls, 0)

    def test_import_temp_file_is_closed_when_json_parse_fails(self):
        created = []
        real_temporary_file = tempfile.TemporaryFile

        def tracked_temp_file(*args, **kwargs):
            file = real_temporary_file(*args, **kwargs)
            created.append(file)
            return file

        with patch("lake.web.tempfile.TemporaryFile", side_effect=tracked_temp_file):
            code, result, _ = self.post("/api/import", b"{")
        self.assertEqual(code, 400)
        self.assertIn("Invalid import request", result["error"])
        self.assertEqual(len(created), 1)
        self.assertTrue(created[0].closed)


if __name__ == "__main__":
    unittest.main()
