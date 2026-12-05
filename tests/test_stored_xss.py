import io
import json
import unittest
from email.message import Message
from pathlib import Path

from lake.config import Config
from lake.db import connect
from lake.web import Handler


ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = (
    '<script>alert("script-payload")</script> '
    '<img src=x onerror="alert(1)"> '
    '<a href="javascript:alert(2)">link</a> '
    '<svg onload="alert(3)"><circle></circle></svg> '
    '**markdown** <iframe srcdoc="<script>alert(4)</script>"></iframe> '
    'xssmarker'
)
TITLE = '"/><img src=x onerror="alert(5)"> hostile title'
TAG = '<svg onload="alert(6)">tag</svg>'
PROJECT = '<img src=x onerror="alert(7)"> hostile project'


class StoredXssTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.handler = object.__new__(Handler)
        self.handler.db = self.db
        self.handler.config = Config(db_path=":memory:", secret_scan=False, session_auth=False)
        self.handler.semantic = None
        self.handler.embeddings = None
        self.handler.jobs = type("Jobs", (), {"enqueue": lambda *args, **kwargs: None})()
        self.response_headers = {}
        self.handler.send_response = lambda *args: None
        self.handler.send_header = lambda key, value: self.response_headers.__setitem__(key.lower(), value)
        self.handler.end_headers = lambda: None
        self.handler.headers = Message()
        self.handler.headers["Host"] = "127.0.0.1:8765"
        self.handler.headers["Origin"] = "http://127.0.0.1:8765"
        self.handler.jobs.context_results = {}

        imported = self.request("POST", "/api/import", {
            "filename": "malicious.json",
            "text": json.dumps({"conversations": [{
                "conversation_id": "stored-xss-fixture",
                "title": TITLE,
                "current_node": "node-1",
                "mapping": {"node-1": {"parent": None, "message": {
                    "author": {"role": "user"}, "content": {"parts": [PAYLOAD]},
                }}},
            }]}),
        })
        self.assertEqual(imported["added"], 1)
        self.chat_id = self.db.execute(
            "SELECT id FROM chats WHERE source_id='stored-xss-fixture'"
        ).fetchone()[0]
        for index in range(5):
            self.request("POST", "/api/import", {
                "filename": f"fixture-{index}.txt",
                "text": f"User: synthetic welcome summary {index}\nAssistant: synthetic result {index}",
            })
        project = self.request("POST", "/api/project", {"name": PROJECT})
        self.project_id = project["id"]
        self.request("POST", f"/api/chat/{self.chat_id}", {"action": "project", "value": self.project_id})
        self.request("POST", f"/api/chat/{self.chat_id}", {"action": "tag", "value": TAG})
        self.db.execute(
            "UPDATE cards SET problem=?,result=?,status='ready' WHERE chat_id=?",
            (PAYLOAD, PAYLOAD, self.chat_id),
        )
        self.db.execute(
            "UPDATE cards SET problem='synthetic fixture',result='synthetic result',status='ready' WHERE chat_id<>?",
            (self.chat_id,),
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def request(self, method, path, value=None):
        self.handler.path = path
        self.handler.headers = Message()
        self.handler.headers["Host"] = "127.0.0.1:8765"
        self.handler.headers["Origin"] = "http://127.0.0.1:8765"
        raw = json.dumps(value or {}).encode("utf-8") if method == "POST" else b""
        if method == "POST":
            self.handler.headers["Content-Type"] = "application/json"
            self.handler.headers["Content-Length"] = str(len(raw))
        self.handler.rfile = io.BytesIO(raw)
        self.handler.wfile = io.BytesIO()
        self.response_headers = {}
        getattr(self.handler, f"do_{method}")()
        body = self.handler.wfile.getvalue()
        if self.response_headers.get("content-type", "").startswith("application/json"):
            return json.loads(body)
        return body

    def test_malicious_import_is_data_in_json_and_static_html_shell(self):
        search = self.request("GET", "/api/search?q=xssmarker")
        self.assertTrue(search["results"])
        self.assertEqual(search["results"][0]["match_content"], PAYLOAD)
        self.assertEqual(search["results"][0]["title"], TITLE)

        detail = self.request("GET", f"/api/chat/{self.chat_id}")
        self.assertEqual(detail["messages"][0]["content"], PAYLOAD)
        self.assertEqual(detail["chat"]["title"], TITLE)
        self.assertIn(TAG, self.request("GET", "/api/filters")["tags"])
        self.assertIn(PROJECT, [item["name"] for item in self.request("GET", "/api/projects")])

        tiles = self.request("GET", "/api/welcome/tiles")
        self.assertGreaterEqual(len(tiles), 6)
        tile = next(item for item in tiles if item["id"] == self.chat_id)
        self.assertEqual(tile["project"], PROJECT)
        self.assertEqual(tile["title"], TITLE)

        page = self.request("GET", "/")
        self.assertIn(b"text/html", self.response_headers["content-type"].encode())
        self.assertNotIn(TITLE.encode(), page)
        self.assertNotIn(PAYLOAD.encode(), page)

        exported = self.request("GET", f"/api/export/{self.chat_id}")
        self.assertIn(PAYLOAD.encode(), exported)
        self.assertEqual(self.response_headers["content-type"], "text/markdown; charset=utf-8")

    def test_static_dom_renderers_escape_imported_values_and_avoid_dynamic_code_sinks(self):
        app = (ROOT / "lake" / "static" / "app.js").read_text(encoding="utf-8")
        welcome = (ROOT / "lake" / "static" / "welcome.js").read_text(encoding="utf-8")
        loader = (ROOT / "lake" / "static" / "lake-loader.js").read_text(encoding="utf-8")

        self.assertIn("function esc(s='')", app)
        self.assertIn("let safe=esc(text)", app)
        self.assertIn("esc(x.title)", app)
        self.assertIn("esc(c.title)", app)
        self.assertIn("${markdown(m.content)}", app)
        self.assertIn("esc(tile.title", welcome)
        self.assertIn("esc(shortSummary)", welcome)
        self.assertIn("esc(tile.project", welcome)
        self.assertIn("tags.map(tag => `<span class=\"welcome-tag\">${esc(tag)}", welcome)
        self.assertNotIn("document.write", app + welcome + loader)
        self.assertNotIn("eval(", app + welcome + loader)
        self.assertNotIn("new Function", app + welcome + loader)

    def test_feedback_global_is_written_with_text_content(self):
        app = (ROOT / "lake" / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("status.textContent=window.__lakeFeedback||''", app)
        self.assertNotIn("(window.__lakeFeedback||'')+'</span>'", app)

    def test_loader_label_is_written_as_text_not_html(self):
        loader = (ROOT / "lake" / "static" / "lake-loader.js").read_text(encoding="utf-8")
        self.assertIn("text.textContent=String(label)", loader)
        self.assertNotIn("root.innerHTML", loader)
        self.assertNotIn("this.style.cssText", loader)


if __name__ == "__main__":
    unittest.main()
