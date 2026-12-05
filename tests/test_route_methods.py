import ast
import io
import inspect
import json
import sqlite3
import tempfile
import textwrap
import unittest
from email.message import Message
from pathlib import Path

from lake.config import Config
from lake.db import connect, connect_readonly
from lake.web import Handler


GET_ROUTES = {
    "/", "/welcome", "/design-system", "/static/", "/api/search",
    "/api/welcome/tiles", "/api/duplicates", "/api/similar/", "/api/chat/",
    "/api/export/", "/api/projects", "/api/filters", "/api/embedding-progress",
    "/api/card-progress", "/api/context/",
}
POST_ROUTES = {
    "/api/import", "/api/import-preview", "/api/embeddings/retry",
    "/api/chat/", "/api/card/", "/api/project",
}
STATE_CHANGING_POSTS = {
    "/api/import", "/api/embeddings/retry", "/api/chat/", "/api/card/", "/api/project",
}


def route_constants(method):
    tree = ast.parse(textwrap.dedent(inspect.getsource(getattr(Handler, f"do_{method}"))))
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        test = node.test
        if isinstance(test, ast.Call) and isinstance(test.func, ast.Attribute):
            if isinstance(test.func.value, ast.Name) and test.func.value.id == "path" and test.func.attr == "startswith":
                if test.args and isinstance(test.args[0], ast.Constant):
                    found.add(test.args[0].value)
        if isinstance(test, ast.Compare) and isinstance(test.left, ast.Name) and test.left.id == "path":
            for op, value in zip(test.ops, test.comparators):
                if isinstance(op, ast.Eq) and isinstance(value, ast.Constant):
                    found.add(value.value)
                elif isinstance(op, ast.In) and isinstance(value, (ast.Set, ast.Tuple, ast.List)):
                    found.update(item.value for item in value.elts if isinstance(item, ast.Constant))
    return found


class RouteMethodTests(unittest.TestCase):
    def make_handler(self, db_path=":memory:", managed=False):
        h = object.__new__(Handler)
        h.db = None if managed else connect(db_path)
        h.config = Config(db_path=db_path, session_auth=False)
        h.jobs = type("Jobs", (), {
            "context_results": {},
            "progress": lambda self, db: {"active": None, "queued": [], "pending": 0},
        })()
        h.embeddings = None
        h.semantic = None
        h._manage_request_db = managed
        h._db_readonly = None
        h.path = "/"
        h.headers = Message()
        h.headers["Host"] = "127.0.0.1:8765"
        h.headers["Origin"] = "http://127.0.0.1:8765"
        h.wfile = io.BytesIO()
        h.rfile = io.BytesIO()
        h.statuses = []
        h.send_response = lambda status, *args: h.statuses.append(status)
        h.send_header = lambda *args: None
        h.end_headers = lambda: None
        return h

    def test_route_inventory_matches_every_path_branch(self):
        self.assertEqual(route_constants("GET"), GET_ROUTES)
        self.assertEqual(route_constants("POST"), POST_ROUTES)
        self.assertTrue(STATE_CHANGING_POSTS <= POST_ROUTES)
        self.assertIn("security_error=self._request_security_error(state_changing=True)", inspect.getsource(Handler.do_POST))

    def test_all_get_routes_use_a_query_only_database_and_preserve_schema(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            path = str(Path(folder) / "synthetic.db")
            db = connect(path)
            before = (db.execute("PRAGMA schema_version").fetchone()[0],
                      db.execute("PRAGMA user_version").fetchone()[0],
                      tuple(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                            for table in ("chats", "messages", "cards", "projects", "tags", "embeddings")))
            db.close()
            paths = (
                "/", "/welcome", "/design-system", "/static/theme-init.js",
                "/api/search", "/api/welcome/tiles", "/api/duplicates",
                "/api/similar/synthetic-id", "/api/chat/synthetic-id",
                "/api/export/synthetic-id", "/api/projects", "/api/filters",
                "/api/embedding-progress", "/api/card-progress", "/api/context/missing",
            )
            for path_info in paths:
                with self.subTest(path=path_info):
                    h = self.make_handler(path, managed=True)
                    h.path = path_info
                    h.do_GET()
                    self.assertIn(h.statuses[0], (200, 404, 503))
                    self.assertEqual(h.db.execute("PRAGMA query_only").fetchone()[0], 1)
                    with self.assertRaises(sqlite3.OperationalError):
                        h.db.execute("CREATE TABLE forbidden_get_write(value)")
                    h.db.close()
                    check = connect_readonly(path)
                    after = (check.execute("PRAGMA schema_version").fetchone()[0],
                             check.execute("PRAGMA user_version").fetchone()[0],
                             tuple(check.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                                   for table in ("chats", "messages", "cards", "projects", "tags", "embeddings")))
                    check.close()
                    self.assertEqual(after, before)

    def test_each_mutating_post_rejects_bad_host_and_origin_before_body_or_state_change(self):
        bodies = {
            "/api/import": b"{}", "/api/embeddings/retry": b"{}",
            "/api/chat/synthetic-id": b'{"action":"pin","value":true}',
            "/api/card/synthetic-id": b'{"action":"generate"}',
            "/api/project": b'{"name":"synthetic"}',
        }
        for route, body in bodies.items():
            for bad_header in ("Host", "Origin"):
                with self.subTest(route=route, header=bad_header):
                    h = self.make_handler()
                    if bad_header == "Host":
                        h.headers.replace_header("Host", "remote.example")
                    else:
                        h.headers.replace_header("Origin", "https://remote.example")
                    h.path = route
                    h.command = "POST"
                    h.headers["Content-Type"] = "application/json"
                    h.headers["Content-Length"] = str(len(body))
                    h.rfile = io.BytesIO(body)
                    before = (h.db.execute("SELECT COUNT(*) FROM projects").fetchone()[0],
                              h.db.execute("SELECT COUNT(*) FROM chats").fetchone()[0])
                    h.do_POST()
                    self.assertEqual(h.statuses[0], 403)
                    self.assertEqual(h.rfile.tell(), 0)
                    after = (h.db.execute("SELECT COUNT(*) FROM projects").fetchone()[0],
                             h.db.execute("SELECT COUNT(*) FROM chats").fetchone()[0])
                    self.assertEqual(after, before)
                    h.db.close()


if __name__ == "__main__":
    unittest.main()
