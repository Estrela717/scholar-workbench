from . import language
from .db import connect, now, record


def translate_document(doc_id):
    try:
        with connect() as db:
            claimed = db.execute(
                "UPDATE translation_jobs SET status='running',updated_at=? WHERE doc_id=? AND status='queued'",
                (now(), doc_id),
            )
            if not claimed.rowcount:
                return
            completed = db.execute(
                "SELECT count(*) FROM translations t JOIN chunks c ON c.id=t.chunk_id WHERE c.doc_id=?",
                (doc_id,),
            ).fetchone()[0]
            db.execute("UPDATE translation_jobs SET completed=? WHERE doc_id=?", (completed, doc_id))
        while True:
            with connect() as db:
                batch = db.execute(
                    "SELECT c.id FROM chunks c LEFT JOIN translations t ON t.chunk_id=c.id "
                    "WHERE c.doc_id=? AND t.chunk_id IS NULL ORDER BY c.ordinal LIMIT 32",
                    (doc_id,),
                ).fetchall()
            if not batch:
                break
            for row in batch:
                with connect() as db:
                    job = db.execute(
                        "SELECT status FROM translation_jobs WHERE doc_id=?", (doc_id,)
                    ).fetchone()
                if not job or job["status"] != "running":
                    return
                language.translate_chunk(row["id"])
                completed += 1
                with connect() as db:
                    db.execute(
                        "UPDATE translation_jobs SET completed=MIN(?,total),updated_at=? WHERE doc_id=? AND status='running'",
                        (completed, now(), doc_id),
                    )
        with connect() as db:
            finished = db.execute(
                "UPDATE translation_jobs SET status='done',completed=total,updated_at=? WHERE doc_id=? AND status='running'",
                (now(), doc_id),
            )
            if not finished.rowcount:
                return
        record("translate", "文献全文翻译完成，译文已在本地缓存")
    except Exception as error:
        with connect() as db:
            db.execute(
                "UPDATE translation_jobs SET status='error',error=?,updated_at=? WHERE doc_id=?",
                (str(error)[:300], now(), doc_id),
            )
