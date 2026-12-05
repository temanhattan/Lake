import io, json, unittest
from email.message import Message
from lake.config import Config
from lake.db import connect
from lake.web import Handler

class HttpHandlerTests(unittest.TestCase):
    def setUp(self):
        self.h=object.__new__(Handler); self.h.db=connect(":memory:"); self.h.config=Config(session_auth=False);self.h.semantic=None;self.h.embeddings=None
        self.h.jobs=type("Jobs",(),{"enqueue":lambda *a,**k:None,"enqueue_context":lambda *a,**k:"job","context_results":{}})()
        self.h.headers=Message(); self.h.headers["Host"]="127.0.0.1:8765"; self.h.headers["Origin"]="http://127.0.0.1:8765"; self.h.wfile=io.BytesIO(); self.h.rfile=io.BytesIO()
        self.h.send_response=lambda *a:None; self.h.send_header=lambda *a:None; self.h.end_headers=lambda *a:None
    def tearDown(self): self.h.db.close()
    def response(self): return json.loads(self.h.wfile.getvalue())
    def test_untrusted_host_is_rejected_for_read_and_write(self):
        del self.h.headers["Host"]
        self.h.headers["Host"]="lake.example"
        self.h.path="/api/search?q=secret"; self.h.do_GET()
        self.assertEqual(self.response()["error"],"Unexpected Host header")
        self.h.wfile=io.BytesIO(); self.h.rfile=io.BytesIO(b"{}")
        self.h.headers["Content-Length"]="2"; self.h.headers["Content-Type"]="application/json"
        self.h.path="/api/import"; self.h.do_POST()
        self.assertEqual(self.response()["error"],"Unexpected Host header")

    def test_cross_origin_is_rejected_for_read_and_write(self):
        del self.h.headers["Origin"]
        self.h.headers["Origin"]="https://evil.example"
        self.h.path="/api/search?q=secret"; self.h.do_GET()
        self.assertEqual(self.response()["error"],"Cross-origin request rejected")
        self.h.wfile=io.BytesIO(); self.h.rfile=io.BytesIO(b"{}")
        self.h.headers["Content-Length"]="2"; self.h.headers["Content-Type"]="application/json"
        self.h.path="/api/import"; self.h.do_POST()
        self.assertEqual(self.response()["error"],"Cross-origin request rejected")

    def test_state_changing_request_requires_same_origin_proof(self):
        del self.h.headers["Origin"]
        self.h.path="/api/import"; self.h.rfile=io.BytesIO(b"{}")
        self.h.headers["Content-Length"]="2"; self.h.headers["Content-Type"]="application/json"
        self.h.do_POST()
        self.assertEqual(self.response()["error"],"Origin or Referer required")
    def test_page_import_search_and_reader(self):
        self.h.path="/"; self.h.do_GET(); self.assertIn(b"Lake",self.h.wfile.getvalue())
        self.assertIn(b"/static/entry.js",self.h.wfile.getvalue())
        self.assertNotIn(b"/static/app.js",self.h.wfile.getvalue())
        for path in ("/welcome","/design-system"):
            self.h.wfile=io.BytesIO(); self.h.path=path; self.h.do_GET()
            self.assertIn(b"/static/entry.js",self.h.wfile.getvalue())
        self.h.headers["Content-Type"]="application/json"; self.h.wfile=io.BytesIO()
        body=json.dumps({"filename":"Pasted transcript.txt","text":"User: keep a heliotrope phrase\nAssistant: saved"}).encode()
        self.h.rfile=io.BytesIO(body); self.h.headers["Content-Length"]=str(len(body)); self.h.path="/api/import"; self.h.do_POST()
        self.assertEqual(self.response()["added"],1)
        chat_id=self.h.db.execute("SELECT id FROM chats").fetchone()[0]
        self.h.db.execute("INSERT INTO tags(name) VALUES('NLP')")
        tag_id=self.h.db.execute("SELECT id FROM tags WHERE name='NLP'").fetchone()[0]
        self.h.db.execute("INSERT INTO chat_tags(chat_id,tag_id) VALUES(?,?)",(chat_id,tag_id)); self.h.db.commit()
        self.h.wfile=io.BytesIO(); self.h.path="/api/search?q=heliotrope"; self.h.do_GET(); rows=self.response()["results"]
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["tags"],["NLP"])
        self.h.semantic=type("Semantic",(),{"search":lambda self,db,query,filters,mode,limit,rerank:{"results":[{"id":chat_id,"chat_id":chat_id,"created_at":"2026-10-27"}],"mode":mode}})()
        self.h.wfile=io.BytesIO(); self.h.path="/api/search?q=heliotrope&mode=hybrid"; self.h.do_GET()
        self.assertEqual(self.response()["results"][0]["tags"],["NLP"])
        self.h.wfile=io.BytesIO(); self.h.path="/api/chat/"+rows[0]["id"]; self.h.do_GET(); d=self.response()
        self.assertEqual(d["messages"][1]["content"],"saved")

    def test_ui_json_context_and_export_redact_fake_credentials(self):
        from lake.library import import_chats
        fake="ghp_"+"Z"*36
        import_chats(self.h.db,[{"source":"manual","source_id":"redaction-fixture","title":"Synthetic credential fixture","messages":[{"role":"user","content":"Example " + fake}]}])
        chat_id=self.h.db.execute("SELECT id FROM chats WHERE source_id='redaction-fixture'").fetchone()[0]
        self.h.wfile=io.BytesIO(); self.h.path="/api/search?q=Example"; self.h.do_GET()
        self.assertNotIn(fake,json.dumps(self.response()))
        self.h.wfile=io.BytesIO(); self.h.path="/api/chat/"+chat_id; self.h.do_GET()
        self.assertNotIn(fake,self.response()["messages"][0]["content"])
        body=json.dumps({"action":"context"}).encode(); self.h.rfile=io.BytesIO(body)
        self.h.headers["Content-Length"]=str(len(body)); self.h.headers["Content-Type"]="application/json"
        self.h.wfile=io.BytesIO(); self.h.path="/api/card/"+chat_id; self.h.do_POST()
        self.assertNotIn(fake,self.response()["text"])
        self.h.wfile=io.BytesIO(); self.h.path="/api/export/"+chat_id; self.h.do_GET()
        self.assertNotIn(fake,self.h.wfile.getvalue().decode())

    def test_json_response_wrapper_redacts_nested_message_text(self):
        from lake.redaction import redact_text
        fake="AKIA"+"ABCD1234EFGH5678"
        self.h._json({"results":[{"snippet":"synthetic "+fake,"summary":{"text":fake}}]})
        output=json.loads(self.h.wfile.getvalue())
        self.assertNotIn(fake,json.dumps(output))
        self.assertTrue(redact_text(fake) in json.dumps(output))

if __name__=="__main__": unittest.main()
