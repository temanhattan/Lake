import io
import json
import logging
import tempfile
import unittest
from contextlib import redirect_stdout
from email.message import Message
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from lake.config import Config, load_config
from lake.db import connect
from lake.web import BOOTSTRAP_TOKEN_TTL_SECONDS, Handler, serve


class SessionAuthTests(unittest.TestCase):
    def setUp(self):
        self.old = (Handler.bootstrap_token, Handler.bootstrap_expires_at, Handler.session_cookie_token, Handler.bootstrap_consumed)
        Handler.bootstrap_token = "boot-test-token"
        Handler.bootstrap_expires_at = __import__("time").time() + BOOTSTRAP_TOKEN_TTL_SECONDS
        Handler.session_cookie_token = "cookie-test-token"
        Handler.bootstrap_consumed = False
        self.handler = object.__new__(Handler)
        self.handler.db = connect(":memory:")
        self.handler.config = Config(session_auth=True)
        self.handler.semantic = None
        self.handler.embeddings = None
        self.handler.jobs = type("Jobs", (), {"context_results": {}})()
        self.handler._manage_request_db = False
        self.handler.headers = Message()
        self.handler.headers["Host"] = "127.0.0.1:8765"
        self.handler.headers["Origin"] = "http://127.0.0.1:8765"
        self.handler.statuses = []
        self.handler.response_headers = {}
        self.handler.send_response = lambda status, *args: self.handler.statuses.append(status)
        self.handler.send_header = lambda name, value: self.handler.response_headers.__setitem__(name.lower(), value)
        self.handler.end_headers = lambda: None
        self.handler.rfile = io.BytesIO()
        self.handler.wfile = io.BytesIO()

    def tearDown(self):
        self.handler.db.close()
        (Handler.bootstrap_token, Handler.bootstrap_expires_at,
         Handler.session_cookie_token, Handler.bootstrap_consumed) = self.old

    def request(self, method, path, cookie=None, body=b""):
        self.handler.path = path
        self.handler.statuses = []
        self.handler.response_headers = {}
        self.handler.headers = Message()
        self.handler.headers["Host"] = "127.0.0.1:8765"
        self.handler.headers["Origin"] = "http://127.0.0.1:8765"
        if cookie:
            self.handler.headers["Cookie"] = cookie
        if method == "POST":
            self.handler.headers["Content-Type"] = "application/json"
            self.handler.headers["Content-Length"] = str(len(body))
        self.handler.rfile = io.BytesIO(body)
        self.handler.wfile = io.BytesIO()
        getattr(self.handler, f"do_{method}")()
        return self.handler.statuses[0], self.handler.wfile.getvalue()

    def test_launch_token_is_exchanged_once_for_httponly_strict_cookie(self):
        code, body = self.request("GET", "/?lake_token=boot-test-token")
        self.assertEqual(code, 303)
        self.assertEqual(body, b"")
        self.assertEqual(self.handler.response_headers["location"], "/")
        cookie = self.handler.response_headers["set-cookie"]
        self.assertIn("lake_session=cookie-test-token", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertIn("Path=/", cookie)
        self.assertTrue(Handler.bootstrap_consumed)

        code, body = self.request("GET", "/?lake_token=boot-test-token")
        self.assertEqual(code, 403)
        self.assertEqual(json.loads(body), {"error": "Launch token is invalid"})
        self.assertNotIn(b"boot-test-token", body)

    def test_expired_launch_token_is_rejected_with_generic_error(self):
        Handler.bootstrap_expires_at = 1234.0
        with patch("lake.web.time.time", return_value=1234.0):
            code, body = self.request("GET", "/?lake_token=boot-test-token")
        self.assertEqual(code, 403)
        self.assertEqual(json.loads(body), {"error": "Launch token is invalid"})
        self.assertNotIn(b"boot-test-token", body)
        self.assertEqual(BOOTSTRAP_TOKEN_TTL_SECONDS, 300)

    def test_bootstrap_secret_is_not_echoed_after_exchange_or_in_access_logs(self):
        boot = Handler.bootstrap_token
        code, body = self.request("GET", "/?lake_token=" + boot)
        self.assertEqual(code, 303)
        self.assertNotIn(boot.encode(), body)
        self.assertEqual(self.handler.response_headers["location"], "/")
        self.assertNotIn("lake_token", self.handler.response_headers["location"])
        self.assertNotIn(boot, self.handler.response_headers["set-cookie"])

        supplied = "request-secret-should-not-be-echoed"
        code, body = self.request("GET", "/?lake_token=" + supplied)
        self.assertEqual(code, 403)
        self.assertNotIn(supplied.encode(), body)
        output = io.StringIO()
        with redirect_stdout(output):
            Handler.log_message(self.handler, "path=%s", boot)
        self.assertEqual(output.getvalue(), "")

    def test_session_auth_defaults_on_and_off_requires_explicit_config(self):
        self.assertTrue(Config().session_auth)
        with tempfile.TemporaryDirectory(dir="tests") as folder:
            config_path = __import__("pathlib").Path(folder) / "explicit.toml"
            config_path.write_text("[lake]\nsession_auth = false\n", encoding="utf-8")
            self.assertFalse(load_config(config_path).session_auth)

    def test_api_routes_require_valid_cookie_and_still_check_origin(self):
        code, body = self.request("GET", "/api/filters")
        self.assertEqual(code, 401)
        self.assertIn(b"Session authentication required", body)

        code, _ = self.request("GET", "/api/filters", "lake_session=wrong")
        self.assertEqual(code, 401)
        code, _ = self.request("GET", "/api/filters", "lake_session=cookie-test-token")
        self.assertEqual(code, 200)

        body = b'{"name":"must-not-be-created"}'
        code, _ = self.request("POST", "/api/project", body=body)
        self.assertEqual(code, 401)
        self.assertEqual(self.handler.rfile.tell(), 0)

        self.handler.headers.replace_header("Origin", "https://attacker.example")
        self.handler.headers["Cookie"] = "lake_session=cookie-test-token"
        self.handler.path = "/api/project"
        self.handler.headers["Content-Length"] = str(len(body))
        self.handler.rfile = io.BytesIO(body)
        self.handler.wfile = io.BytesIO()
        self.handler.statuses = []
        self.handler.do_POST()
        self.assertEqual(self.handler.statuses[0], 403)
        self.assertEqual(self.handler.rfile.tell(), 0)

    def test_launch_prints_one_time_url_and_disable_option_keeps_plain_url(self):
        db = connect(":memory:")
        try:
            class FakeServer:
                def __init__(self, address, handler_class):
                    self.address = address
                    self.handler_class = handler_class
                def serve_forever(self):
                    return None

            with patch("lake.web.ThreadingHTTPServer", FakeServer):
                output = io.StringIO()
                with redirect_stdout(output):
                    serve(db, Config(port=8765, session_auth=True), object())
                launch = output.getvalue().strip().rsplit(" ", 1)[-1]
                query = parse_qs(urlsplit(launch).query)
                self.assertIn("lake_token", query)
                self.assertEqual(query["lake_token"][0], Handler.bootstrap_token)
                self.assertEqual(len(Handler.bootstrap_token), 43)
                self.assertGreater(Handler.bootstrap_expires_at, 0)
                self.assertLessEqual(Handler.bootstrap_expires_at, __import__("time").time()+BOOTSTRAP_TOKEN_TTL_SECONDS)

                output = io.StringIO()
                with redirect_stdout(output):
                    serve(db, Config(port=8765, session_auth=False), object())
                self.assertEqual(output.getvalue().strip(), "Lake is ready at http://127.0.0.1:8765/")
                self.assertIsNone(Handler.bootstrap_token)
                self.assertIsNone(Handler.bootstrap_expires_at)
                self.assertIsNone(Handler.session_cookie_token)
        finally:
            db.close()

    def test_tokenized_launch_url_only_goes_to_stdout_not_logging_or_file(self):
        db = connect(":memory:")
        records = []

        class Capture(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        class FakeServer:
            def __init__(self, address, handler_class):
                self.address = address
            def serve_forever(self):
                return None

        logger = logging.getLogger("lake.web")
        capture = Capture()
        with tempfile.TemporaryDirectory() as folder:
            log_path = __import__("pathlib").Path(folder) / "captured.log"
            file_handler = logging.FileHandler(log_path, encoding="utf-8")
            logger.addHandler(capture)
            logger.addHandler(file_handler)
            output = io.StringIO()
            try:
                with patch("lake.web.ThreadingHTTPServer", FakeServer), redirect_stdout(output):
                    serve(db, Config(port=8765, session_auth=True), object())
                token = Handler.bootstrap_token
                Handler.log_message(self.handler, "request=%s", token)
                file_handler.flush()
                self.assertIn(f"lake_token={token}", output.getvalue())
                self.assertNotIn(token, log_path.read_text(encoding="utf-8"))
                self.assertFalse(any(token in record for record in records))
            finally:
                logger.removeHandler(capture)
                logger.removeHandler(file_handler)
                file_handler.close()
                db.close()

    def test_auth_can_be_disabled_for_compatible_local_clients(self):
        self.handler.config = Config(session_auth=False)
        code, _ = self.request("GET", "/api/filters")
        self.assertEqual(code, 200)


if __name__ == "__main__":
    unittest.main()
