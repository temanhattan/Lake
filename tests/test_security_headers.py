import io
import unittest
from email.message import Message
from html.parser import HTMLParser
from pathlib import Path

from lake.config import Config
from lake.db import connect
from lake.web import Handler


CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


class ShellAudit(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.inline_scripts = []
        self.dangerous_attributes = []
        self.inline_styles = []
        self.inline_style_blocks = []
        self.in_inline_script = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag.lower() == "script" and "src" not in attrs:
            self.inline_scripts.append(tag)
            self.in_inline_script = True
        if tag.lower() == "style":
            self.inline_style_blocks.append(tag)
        for name, value in attrs.items():
            value = value or ""
            if name.lower().startswith("on"):
                self.dangerous_attributes.append((name, value))
            if name.lower() == "style":
                self.inline_styles.append(value)
            if name.lower() in {"href", "src", "xlink:href", "action", "formaction"} and value.strip().lower().startswith("javascript:"):
                self.dangerous_attributes.append((name, value))

    def handle_endtag(self, tag):
        if tag.lower() == "script":
            self.in_inline_script = False


class SecurityHeaderTests(unittest.TestCase):
    def setUp(self):
        self.handler = object.__new__(Handler)
        self.handler.db = connect(":memory:")
        self.handler.config = Config(session_auth=False)
        self.handler.semantic = None
        self.handler.jobs = type("Jobs", (), {"context_results": {}})()
        self.handler.embeddings = None
        self.handler.headers = Message()
        self.handler.headers["Host"] = "127.0.0.1:8765"
        self.handler.send_response = lambda *args: None
        self.handler.send_header = lambda name, value: self.captured.__setitem__(name.lower(), value)
        self.handler.end_headers = lambda: None

    def tearDown(self):
        self.handler.db.close()

    def get(self, path):
        self.captured = {}
        self.handler.path = path
        self.handler.headers = Message()
        self.handler.headers["Host"] = "127.0.0.1:8765"
        self.handler.wfile = io.BytesIO()
        self.handler.do_GET()
        return self.handler.wfile.getvalue(), dict(self.captured)

    def assert_security_headers(self, headers, api=False):
        self.assertEqual(headers["content-security-policy"], CSP)
        self.assertEqual(headers["referrer-policy"], "no-referrer")
        self.assertEqual(headers["x-frame-options"], "DENY")
        self.assertEqual(headers["cross-origin-opener-policy"], "same-origin")
        self.assertEqual(headers["cross-origin-resource-policy"], "same-origin")
        self.assertIn("camera=()", headers["permissions-policy"])
        self.assertIn("microphone=()", headers["permissions-policy"])
        self.assertEqual(headers["x-content-type-options"], "nosniff")
        self.assertEqual(headers["cache-control"], "no-store")
        if api:
            self.assertEqual(headers["cache-control"], "no-store")

    def test_all_served_html_shells_have_no_inline_script_handlers_or_javascript_urls(self):
        for path in ("/", "/welcome", "/design-system", "/static/index.html"):
            with self.subTest(path=path):
                body, headers = self.get(path)
                self.assert_security_headers(headers)
                audit = ShellAudit()
                audit.feed(body.decode("utf-8"))
                self.assertEqual(audit.inline_scripts, [])
                self.assertEqual(audit.dangerous_attributes, [])
                self.assertEqual(audit.inline_styles, [])
                self.assertEqual(audit.inline_style_blocks, [])

    def test_static_javascript_has_no_markup_style_attributes_or_css_text(self):
        import re
        static = Path(__file__).resolve().parents[1] / "lake" / "static"
        for source_path in static.rglob("*.js"):
            with self.subTest(path=source_path.name):
                source = source_path.read_text(encoding="utf-8")
                self.assertNotRegex(source, re.compile(r"\bstyle\s*=", re.IGNORECASE))
                self.assertNotRegex(source, re.compile(r"\.setAttribute\s*\(\s*['\"]style['\"]", re.IGNORECASE))
                self.assertNotRegex(source, re.compile(r"\bcssText\b", re.IGNORECASE))

    def test_headers_cover_api_static_and_application_errors(self):
        _, api_headers = self.get("/api/not-a-route")
        self.assert_security_headers(api_headers, api=True)
        _, static_headers = self.get("/static/theme-init.js")
        self.assert_security_headers(static_headers)
        _, static_error_headers = self.get("/static/missing-file.js")
        self.assert_security_headers(static_error_headers)

    def test_standard_http_error_response_also_receives_security_headers(self):
        self.handler.request_version = "HTTP/1.1"
        self.handler.command = "GET"
        self.handler.requestline = "GET /missing HTTP/1.1"
        self.handler.log_request = lambda *args: None
        self.handler.send_response = Handler.send_response.__get__(self.handler, Handler)
        self.handler.send_header = Handler.send_header.__get__(self.handler, Handler)
        self.handler.end_headers = Handler.end_headers.__get__(self.handler, Handler)
        self.handler.wfile = io.BytesIO()
        self.handler.send_error(404, "Not found")
        response = self.handler.wfile.getvalue().decode("latin-1")
        header_text = response.split("\r\n\r\n", 1)[0].lower()
        for header in ("content-security-policy:", "referrer-policy:", "x-frame-options:",
                       "cross-origin-opener-policy:", "cross-origin-resource-policy:", "permissions-policy:"):
            self.assertIn(header, header_text)


if __name__ == "__main__":
    unittest.main()
