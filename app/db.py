import json
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import DATA


def index_terms(text):
    """FTS5 unicode61 treats a whole Chinese sentence as a token. Add bigrams at write time."""
    text = unicodedata.normalize("NFKC", text).casefold()
    sequences = re.findall(r"[\u3400-\u9fff]+|[^\W_]+", text)
    for part in sequences:
        if "\u3400" <= part[0] <= "\u9fff" and len(part) > 1:
            yield from (part[i : i + 2] for i in range(len(part) - 1))
        else:
            yield part


def fts_text(text):
    return " ".join(index_terms(text or ""))


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect():
    connection = sqlite3.connect(DATA / "library.sqlite3", timeout=30)
    connection.row_factory = sqlite3.Row
    connection.create_function("fts_text", 1, fts_text, deterministic=True)
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db():
    with connect() as db:
        db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS documents (
            id TEXT PRIMARY KEY, filename TEXT NOT NULL, title TEXT NOT NULL,
            authors TEXT DEFAULT '', abstract TEXT DEFAULT '', year TEXT DEFAULT '',
            arxiv_id TEXT DEFAULT '', doi TEXT DEFAULT '', sha256 TEXT NOT NULL UNIQUE,
            status TEXT DEFAULT 'queued', progress INTEGER DEFAULT 0,
            page_count INTEGER DEFAULT 0, chunk_count INTEGER DEFAULT 0,
            error TEXT DEFAULT '', warnings TEXT DEFAULT '[]', metadata TEXT DEFAULT '{}',
            created_at TEXT NOT NULL, source_url TEXT DEFAULT '', starred INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            page INTEGER NOT NULL, ordinal INTEGER NOT NULL, text TEXT NOT NULL,
            bbox TEXT NOT NULL, kind TEXT DEFAULT 'paragraph', heading TEXT DEFAULT '',
            embedding BLOB, embedding_model TEXT DEFAULT '', UNIQUE(doc_id, ordinal)
        );
        CREATE INDEX IF NOT EXISTS chunk_document ON chunks(doc_id,page);
        CREATE INDEX IF NOT EXISTS indexed_rows ON chunks(doc_id,embedding_model) WHERE embedding IS NOT NULL;
        CREATE INDEX IF NOT EXISTS ordered_blocks ON chunks(doc_id,ordinal);
        CREATE VIRTUAL TABLE IF NOT EXISTS passage_index USING fts5(terms, tokenize='unicode61 remove_diacritics 2');
        CREATE TRIGGER IF NOT EXISTS passage_add AFTER INSERT ON chunks BEGIN
            INSERT INTO passage_index(rowid, terms) VALUES (new.id, fts_text(new.text));
        END;
        CREATE TRIGGER IF NOT EXISTS passage_remove AFTER DELETE ON chunks BEGIN
            DELETE FROM passage_index WHERE rowid=old.id;
        END;
        CREATE TRIGGER IF NOT EXISTS passage_edit AFTER UPDATE OF text ON chunks BEGIN
            UPDATE passage_index SET terms=fts_text(new.text) WHERE rowid=new.id;
        END;
        CREATE TABLE IF NOT EXISTS schema_revisions (revision TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS frontier_checks (key TEXT PRIMARY KEY, result TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research_runs (
            id TEXT PRIMARY KEY, question TEXT NOT NULL, scope TEXT NOT NULL,
            result TEXT NOT NULL, created_at TEXT NOT NULL, owner TEXT NOT NULL DEFAULT 'local'
        );
        CREATE INDEX IF NOT EXISTS runs_owner ON research_runs(owner,created_at DESC);
        CREATE TABLE IF NOT EXISTS paper_references (
            id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            label TEXT NOT NULL, text TEXT NOT NULL, page INTEGER NOT NULL,
            chunk_id INTEGER REFERENCES chunks(id) ON DELETE SET NULL,
            target_doc_id TEXT REFERENCES documents(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS translations (
            chunk_id INTEGER PRIMARY KEY REFERENCES chunks(id) ON DELETE CASCADE,
            text TEXT NOT NULL, model TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS reference_doc ON paper_references(doc_id,label);
        CREATE TABLE IF NOT EXISTS notes (
            id TEXT PRIMARY KEY, title TEXT NOT NULL, text TEXT NOT NULL,
            sources TEXT DEFAULT '[]', created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS drafts (
            owner TEXT NOT NULL, id TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, text TEXT NOT NULL,
            generated TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            revision INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(owner,id)
        );
        CREATE INDEX IF NOT EXISTS drafts_recent ON drafts(owner,updated_at DESC);
        CREATE TABLE IF NOT EXISTS clips (
            id TEXT PRIMARY KEY, owner TEXT NOT NULL, doc_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            sha256 TEXT NOT NULL, ordinal INTEGER NOT NULL, page INTEGER NOT NULL,
            text_sha256 TEXT NOT NULL, snapshot TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','include','exclude')),
            revision INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            UNIQUE(owner,doc_id,sha256,ordinal,page,text_sha256)
        );
        CREATE INDEX IF NOT EXISTS clips_recent ON clips(owner,updated_at DESC);
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS catalog_papers (
            id TEXT PRIMARY KEY, payload TEXT NOT NULL, retrieved_at TEXT NOT NULL, sample INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS catalog_queries (
            key TEXT PRIMARY KEY, results TEXT NOT NULL, fetched REAL NOT NULL, retrieved_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS repo_checks (
            repo TEXT PRIMARY KEY, result TEXT NOT NULL, fetched REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS preferences (
            owner TEXT NOT NULL, arxiv_id TEXT NOT NULL, vote INTEGER NOT NULL CHECK(vote IN (-1,1)),
            updated_at TEXT NOT NULL, PRIMARY KEY(owner,arxiv_id)
        );
        CREATE TABLE IF NOT EXISTS subscriptions (
            owner TEXT NOT NULL, topic TEXT NOT NULL, enabled INTEGER DEFAULT 1, interval_hours INTEGER DEFAULT 24,
            next_run REAL DEFAULT 0, last_run TEXT DEFAULT '', error TEXT DEFAULT '', PRIMARY KEY(owner,topic)
        );
        CREATE TABLE IF NOT EXISTS topic_papers (
            owner TEXT NOT NULL, topic TEXT NOT NULL, arxiv_id TEXT NOT NULL, payload TEXT NOT NULL,
            found_at TEXT NOT NULL, is_new INTEGER DEFAULT 1, PRIMARY KEY(owner,topic,arxiv_id),
            FOREIGN KEY(owner,topic) REFERENCES subscriptions(owner,topic) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS tracking_topics (
            topic TEXT PRIMARY KEY, enabled INTEGER DEFAULT 1, interval_hours INTEGER DEFAULT 24,
            next_run REAL DEFAULT 0, last_run TEXT DEFAULT '', error TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS discoveries (
            topic TEXT NOT NULL, arxiv_id TEXT NOT NULL, payload TEXT NOT NULL,
            found_at TEXT NOT NULL, is_new INTEGER DEFAULT 1, PRIMARY KEY(topic,arxiv_id)
        );
        CREATE TABLE IF NOT EXISTS formulas (
            chunk_id INTEGER PRIMARY KEY REFERENCES chunks(id) ON DELETE CASCADE,
            latex TEXT NOT NULL, model TEXT NOT NULL, reviewed INTEGER DEFAULT 0, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS formula_readings (
            chunk_id INTEGER NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
            model TEXT NOT NULL, crop TEXT NOT NULL, sha256 TEXT NOT NULL,
            latex TEXT NOT NULL, updated_at TEXT NOT NULL,
            PRIMARY KEY(chunk_id,model)
        );
        CREATE TABLE IF NOT EXISTS activity (
            id INTEGER PRIMARY KEY, kind TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS translation_jobs (
            doc_id TEXT PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
            status TEXT NOT NULL, completed INTEGER DEFAULT 0, total INTEGER DEFAULT 0,
            error TEXT DEFAULT '', updated_at TEXT NOT NULL
        );
        """)
        if not db.execute("SELECT 1 FROM schema_revisions WHERE revision='fts-v1'").fetchone():
            db.execute(
                "INSERT OR REPLACE INTO passage_index(rowid,terms) SELECT id,fts_text(text) FROM chunks"
            )
            db.execute("INSERT INTO schema_revisions VALUES('fts-v1')")
        if not db.execute("SELECT 1 FROM schema_revisions WHERE revision='subscriptions-v2'").fetchone():
            db.execute("INSERT OR IGNORE INTO subscriptions SELECT 'local',* FROM tracking_topics")
            db.execute(
                "INSERT OR IGNORE INTO topic_papers SELECT 'local',* FROM discoveries WHERE topic IN (SELECT topic FROM tracking_topics)"
            )
            db.execute("INSERT INTO schema_revisions VALUES('subscriptions-v2')")
        if not db.execute("SELECT 1 FROM schema_revisions WHERE revision='drafts-v2'").fetchone():
            db.execute(
                "INSERT OR IGNORE INTO drafts SELECT 'local',id,'legacy',title,text,text,"
                "json_object('sources',json(CASE WHEN json_valid(sources) THEN sources ELSE '[]' END)),"
                "created_at,created_at,1 FROM notes"
            )
            db.execute("INSERT INTO schema_revisions VALUES('drafts-v2')")


def recover_interrupted():
    """Only the serving process recovers leases. CLI imports must not cancel other jobs."""
    with connect() as db:
        db.execute(
            "UPDATE documents SET status='interrupted',error='上次解析被中断，请重新解析' WHERE status IN ('queued','parsing')"
        )
        db.execute(
            "UPDATE documents SET status='ready',error='上次索引被中断，已保留已有向量，可继续索引' WHERE status='indexing'"
        )
        db.execute(
            "UPDATE translation_jobs SET status='interrupted',error='服务重启，已完成译文仍保留，可继续' WHERE status IN ('running','queued')"
        )


def record(kind, message):
    with connect() as db:
        db.execute("INSERT INTO activity(kind,message,created_at) VALUES(?,?,?)", (kind, message, now()))


def document(doc_id):
    with connect() as db:
        row = db.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    return decode_document(row) if row else None


def decode_document(row):
    result = dict(row)
    for key in ("metadata", "warnings"):
        result[key] = json.loads(result[key])
    return result
