"""Loopback-only disposable Lake fixture server for run_security_csp.js."""
import sys
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from lake.config import load_config
from lake.db import connect
from lake.library import import_chats, reindex_chat, search as keyword_search
from lake.web import Handler, serve
from evaluation.synthetic import generate_chats
from tests.test_stored_xss import PAYLOAD as SOURCE_PAYLOAD, TITLE as SOURCE_TITLE
from tests.test_stored_xss import TAG as SOURCE_TAG, PROJECT as SOURCE_PROJECT


def sentinelize(text):
    replacements = {
        'alert("script-payload")': "window.__xss='script'",
        "alert(1)": "window.__xss='event-1'",
        "alert(2)": "window.__xss='event-2'",
        "alert(3)": "window.__xss='event-3'",
        "alert(4)": "window.__xss='event-4'",
        "alert(5)": "window.__xss='event-5'",
        "alert(6)": "window.__xss='event-6'",
        "alert(7)": "window.__xss='event-7'",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text


PAYLOAD = sentinelize(SOURCE_PAYLOAD)
TITLE = sentinelize(SOURCE_TITLE)
TAG = sentinelize(SOURCE_TAG)
PROJECT = sentinelize(SOURCE_PROJECT)
CHAT_ID = None


class BrowserSemanticStub:
    def search(self, db, query, filters, mode, limit, rerank):
        rows = [dict(row) for row in keyword_search(db, query, filters, limit=limit)]
        return {"results": rows, "mode": "keyword", "backend": "synthetic-browser-stub"}

    def duplicates(self, db, threshold, limit):
        malicious = db.execute("SELECT id,title,source FROM chats WHERE id=?", (CHAT_ID,)).fetchone()
        other = db.execute("SELECT id,title,source FROM chats WHERE id<>? LIMIT 1", (CHAT_ID,)).fetchone()
        return {"pairs": [{"left_id": malicious["id"], "left_title": malicious["title"],
                           "left_source": malicious["source"], "right_id": other["id"],
                           "right_title": other["title"], "right_source": other["source"],
                           "score": 0.91}] if malicious and other else [],
                "threshold": threshold, "scanned": 2, "truncated": False, "model": "synthetic-browser"}

    def similar(self, db, chat_id, limit):
        row = db.execute("SELECT id,title,source,created_at FROM chats WHERE id=?", (CHAT_ID,)).fetchone()
        return {"results": [{**dict(row), "score": 0.91}] if row else [], "model": "synthetic-browser"}


class IdleJobs:
    context_results = {}

    def enqueue(self, *args, **kwargs):
        return None

    def progress(self, db):
        return {"active": None, "queued": [], "pending": 0}


def prepare_database(config):
    print("Preparing synthetic browser fixture (1,000 chats)", flush=True)
    db = connect(config.db_path)
    synthetic_report = import_chats(db, generate_chats(1000))
    if synthetic_report["failed"] or synthetic_report["added"] != 1000:
        raise RuntimeError("Synthetic library generation did not import all 1,000 chats")
    malicious = {
        "source": "chatgpt", "source_id": "browser-malicious-xss-fixture",
        "title": TITLE, "created_at": "2026-12-01T12:00:00+00:00",
        "messages": [{"role": "user", "content": PAYLOAD + " xssmarker"},
                     {"role": "assistant", "content": "Synthetic answer for browser XSS review."}],
    }
    report = import_chats(db, [malicious])
    if report["failed"] or report["added"] != 1:
        raise RuntimeError("Malicious synthetic fixture did not import")
    global CHAT_ID
    CHAT_ID = db.execute("SELECT id FROM chats WHERE source_id=?", (malicious["source_id"],)).fetchone()[0]
    db.execute("UPDATE cards SET problem=?,environment='Synthetic browser fixture',solution_steps='[]',result=?,caveats='[]',suggested_tags='[]',status='ready' WHERE chat_id=?",
               ("Synthetic summary for " + TITLE, "Synthetic result for " + TITLE, CHAT_ID))
    project_id = db.execute("INSERT INTO projects(name,description) VALUES(?,?)", (PROJECT, "Synthetic hostile project name" )).lastrowid
    db.execute("UPDATE chats SET project_id=? WHERE id=?", (project_id, CHAT_ID))
    tag_id = db.execute("INSERT INTO tags(name) VALUES(?)", (TAG,)).lastrowid
    db.execute("INSERT INTO chat_tags(chat_id,tag_id) VALUES(?,?)", (CHAT_ID, tag_id))
    db.execute("UPDATE chats SET pinned=1 WHERE id=?", (CHAT_ID,))
    reindex_chat(db, CHAT_ID)
    db.execute("UPDATE cards SET problem='Synthetic problem summary',result='Synthetic result summary',status='ready' WHERE chat_id<>?", (CHAT_ID,))
    db.commit()
    print("Synthetic browser fixture ready", flush=True)
    (Path(config.data_dir) / "fixture-manifest.json").write_text(json.dumps({
        "chatId": CHAT_ID, "title": TITLE, "payload": PAYLOAD,
        "tag": TAG, "project": PROJECT,
    }), encoding="utf-8")
    return db


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: security_server.py TEMP_ROOT PORT")
    temp_root = Path(sys.argv[1]).resolve()
    config = load_config(temp_root / "config.toml")
    if Path(config.data_dir).resolve() != temp_root or config.host not in {"127.0.0.1", "localhost", "::1"}:
        raise SystemExit("Refusing to serve outside the disposable loopback fixture")
    db = prepare_database(config)
    Handler.semantic = BrowserSemanticStub()
    Handler.embeddings = None
    serve(db, config, IdleJobs())


if __name__ == "__main__":
    main()
