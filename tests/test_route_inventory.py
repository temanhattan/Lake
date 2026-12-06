"""Explicit information-flow classification for every HTTP route and MCP tool."""
import ast
import inspect
import textwrap
import unittest

from lake.mcp_server import make_server
from lake.web import Handler
from tests.test_http import HttpHandlerTests
from tests.test_mcp import MCPTests
from tests.test_route_methods import route_constants


MESSAGE = "returns message text, redacted"
NONE = "no message text"

# Keep in sync with the table in docs/THREAT_MODEL.md. Pattern routes use the
# prefix form found in Handler's route branches.
HTTP_INVENTORY = {
    ("GET", "/"): (NONE, None),
    ("GET", "/welcome"): (NONE, None),
    ("GET", "/design-system"): (NONE, None),
    ("GET", "/static/"): (NONE, None),
    ("GET", "/api/search"): (MESSAGE, "test_every_http_message_text_route_redacts_fake_credentials"),
    ("GET", "/api/welcome/tiles"): (MESSAGE, "test_every_http_message_text_route_redacts_fake_credentials"),
    ("GET", "/api/duplicates"): (MESSAGE, "test_every_http_message_text_route_redacts_fake_credentials"),
    ("GET", "/api/similar/"): (MESSAGE, "test_every_http_message_text_route_redacts_fake_credentials"),
    ("GET", "/api/chat/"): (MESSAGE, "test_every_http_message_text_route_redacts_fake_credentials"),
    ("GET", "/api/export/"): (MESSAGE, "test_ui_json_context_and_export_redact_fake_credentials"),
    ("GET", "/api/projects"): (NONE, None),
    ("GET", "/api/filters"): (NONE, None),
    ("GET", "/api/embedding-progress"): (NONE, None),
    ("GET", "/api/card-progress"): (NONE, None),
    ("GET", "/api/context/"): (MESSAGE, "test_every_http_message_text_route_redacts_fake_credentials"),
    ("POST", "/api/import"): (NONE, None),
    ("POST", "/api/import-preview"): (NONE, None),
    ("POST", "/api/embeddings/retry"): (NONE, None),
    ("POST", "/api/chat/"): (NONE, None),
    ("POST", "/api/card/"): (MESSAGE, "test_every_http_message_text_route_redacts_fake_credentials"),
    ("POST", "/api/project"): (NONE, None),
}

MCP_INVENTORY = {
    "search_chats": (MESSAGE, "test_all_mcp_message_text_tools_redact_fake_credentials"),
    "get_card": (MESSAGE, "test_all_mcp_message_text_tools_redact_fake_credentials"),
    "get_context_block": (MESSAGE, "test_all_mcp_message_text_tools_redact_fake_credentials"),
    "get_chat_excerpt": (MESSAGE, "test_all_mcp_message_text_tools_redact_fake_credentials"),
    "list_projects": (NONE, None),
    "list_tags": (NONE, None),
}


def registered_mcp_tools():
    tree = ast.parse(textwrap.dedent(inspect.getsource(make_server)))
    result = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if any(isinstance(decorator, ast.Call)
               and isinstance(decorator.func, ast.Attribute)
               and decorator.func.attr == "tool" for decorator in node.decorator_list):
            result.add(node.name)
    return result


class RouteInventoryTests(unittest.TestCase):
    def test_every_http_route_and_mcp_tool_has_one_explicit_classification(self):
        actual_http = ({("GET", route) for route in route_constants("GET")}
                       | {("POST", route) for route in route_constants("POST")})
        self.assertEqual(actual_http, set(HTTP_INVENTORY))
        self.assertEqual(registered_mcp_tools(), set(MCP_INVENTORY))
        for (method, route), (classification, test_name) in HTTP_INVENTORY.items():
            with self.subTest(method=method, route=route):
                self.assertIn(classification, (MESSAGE, NONE))
                if classification == MESSAGE:
                    self.assertTrue(test_name)
                    self.assertTrue(hasattr(HttpHandlerTests, test_name), test_name)
                else:
                    self.assertIsNone(test_name)
        for tool, (classification, test_name) in MCP_INVENTORY.items():
            with self.subTest(tool=tool):
                self.assertIn(classification, (MESSAGE, NONE))
                if classification == MESSAGE:
                    self.assertTrue(test_name)
                    self.assertTrue(hasattr(MCPTests, test_name), test_name)
                else:
                    self.assertIsNone(test_name)


if __name__ == "__main__":
    unittest.main()
