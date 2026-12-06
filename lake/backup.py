"""Integrity checked local backup and restore operations."""
import hashlib
import json
import os
import sqlite3
import tempfile
from pathlib import Path


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def integrity_check(path):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    try:
        row = db.execute("PRAGMA integrity_check").fetchone()
        if not row or row[0] != "ok":
            raise ValueError(f"SQLite integrity check failed: {row[0] if row else 'no result'}")
    finally:
        db.close()


def create_backup(db, path, overwrite=False):
    out = Path(path).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists() and not out.is_dir():
        raise ValueError("Backup destination must be a directory")
    with tempfile.TemporaryDirectory(prefix=".lake-backup-", dir=out.parent) as temp_name:
        stage = Path(temp_name)
        target = stage / "lake.db"
        dst = sqlite3.connect(str(target))
        try:
            db.backup(dst)
        finally:
            dst.close()
        integrity_check(target)
        data = []
        for chat in db.execute("SELECT * FROM chats ORDER BY created_at"):
            item = dict(chat)
            item["messages"] = [dict(m) for m in db.execute(
                "SELECT role,content,created_at FROM messages WHERE chat_id=? ORDER BY idx", (item["id"],))]
            card = db.execute("SELECT * FROM cards WHERE chat_id=?", (item["id"],)).fetchone()
            item["card"] = dict(card) if card else None
            item["tags"] = [r[0] for r in db.execute(
                "SELECT t.name FROM tags t JOIN chat_tags ct ON t.id=ct.tag_id WHERE ct.chat_id=?", (item["id"],))]
            data.append(item)
            markdown = "# " + item["title"] + "\n\n" + "\n\n".join(
                "## " + msg["role"].title() + "\n\n" + msg["content"] for msg in item["messages"])
            (stage / (item["id"] + ".md")).write_text(markdown, encoding="utf-8")
        export = {"projects": [dict(r) for r in db.execute("SELECT * FROM projects")], "chats": data}
        (stage / "chats.json").write_text(json.dumps(export, ensure_ascii=False, indent=2), encoding="utf-8")
        files = {p.name: _sha256(p) for p in sorted(stage.iterdir()) if p.is_file()}
        (stage / "manifest.json").write_text(json.dumps(
            {"format": "lake-backup-v1", "files": files}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        generated = list(stage.iterdir())
        if out.exists():
            conflicts = [p.name for p in generated if (out / p.name).exists()]
            if conflicts and not overwrite:
                raise FileExistsError("Backup files already exist: " + ", ".join(sorted(conflicts)) + "; pass --overwrite explicitly")
            for source in generated:
                os.replace(source, out / source.name)
        else:
            os.replace(stage, out)
    return out


def restore_backup(path, target, overwrite=False):
    source = Path(path).expanduser().resolve()
    destination = Path(target).expanduser().resolve()
    if source == destination or source in destination.parents:
        raise ValueError("Restore target must be outside the backup directory")
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("format") != "lake-backup-v1" or not isinstance(manifest.get("files"), dict):
        raise ValueError("Unsupported backup manifest")
    for name, digest in manifest["files"].items():
        if Path(name).name != name:
            raise ValueError("Backup manifest contains an unsafe path")
        artifact = source / name
        if not artifact.is_file() or _sha256(artifact) != digest:
            raise ValueError(f"Backup hash mismatch: {name}")
    source_db = source / "lake.db"
    if "lake.db" not in manifest["files"]:
        raise ValueError("Backup manifest does not include lake.db")
    integrity_check(source_db)
    if destination.exists() and not overwrite:
        raise FileExistsError(f"Restore target already exists: {destination}; pass --overwrite explicitly")
    sidecars=[Path(str(destination)+suffix) for suffix in ("-wal","-shm")]
    existing_sidecars=[sidecar for sidecar in sidecars if sidecar.exists()]
    if existing_sidecars and not overwrite:
        raise FileExistsError("Restore target sidecar exists: "+", ".join(str(x) for x in existing_sidecars))
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".lake-restore-", suffix=".db", dir=destination.parent)
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        src = sqlite3.connect(source_db.resolve().as_uri() + "?mode=ro", uri=True)
        dst = sqlite3.connect(str(temp_path))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        integrity_check(temp_path)
        if destination.exists() and not overwrite:
            raise FileExistsError(f"Restore target already exists: {destination}")
        for sidecar in existing_sidecars:sidecar.unlink()
        os.replace(temp_path, destination)
    finally:
        if temp_path.exists():
            temp_path.unlink()
    return destination
