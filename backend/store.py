from fastapi import HTTPException

from .page_index import live_sources


def required(row):
    if row is None:
        raise HTTPException(404, "This item could not be found.")
    return dict(row)


def conflict():
    raise HTTPException(
        409, "Something changed. Copy your draft and refresh to see the latest version."
    )


def check_revision(cur):
    if cur.rowcount != 1:
        conflict()


def notes(db):
    return [
        dict(r)
        for r in db.execute(
            "SELECT id,category,date,text,created,updated,revision FROM history WHERE deleted=0 ORDER BY updated DESC,id DESC"
        )
    ]


def note(db, data, uid=None, delete=False):
    if delete:
        check_revision(
            db.execute(
                "UPDATE history SET deleted=1,revision=revision+1,updated=CURRENT_TIMESTAMP WHERE id=? AND revision=? AND deleted=0",
                (uid, data.revision),
            )
        )
    else:
        fields = data.category, data.text, data.date.isoformat() if data.date else None
        if uid is None:
            uid = db.execute(
                "INSERT INTO history(category,text,date) VALUES(?,?,?)", fields
            ).lastrowid
        else:
            check_revision(
                db.execute(
                    "UPDATE history SET category=?,text=?,date=?,revision=revision+1,updated=CURRENT_TIMESTAMP WHERE id=? AND revision=? AND deleted=0",
                    (*fields, uid, data.revision),
                )
            )
    db.execute(
        "INSERT INTO revisions SELECT id,revision,category,text,date,updated,deleted FROM history WHERE id=?",
        (uid,),
    )
    if not delete:
        return next(n for n in notes(db) if n["id"] == uid)


def questions(db):
    live = {s.id for s in live_sources(db)}
    result = []
    links_by_question = {}
    for qid, source_id in db.execute(
        "SELECT question,source FROM links ORDER BY question,source"
    ):
        links_by_question.setdefault(qid, []).append(source_id)
    for r in db.execute(
        "SELECT id,text,original,revision,done FROM questions ORDER BY id DESC"
    ):
        links = links_by_question.get(r["id"], [])
        result.append(dict(r, links=links, stale=bool(set(links) - live)))
    return result


def question(db, data, uid=None):
    if uid is None:
        uid = db.execute(
            "INSERT INTO questions(text,original) VALUES(?,?)",
            (data.text, data.original),
        ).lastrowid
    else:
        check_revision(
            db.execute(
                "UPDATE questions SET text=?,done=?,revision=revision+1 WHERE id=? AND revision=?",
                (data.text, data.done, uid, data.revision),
            )
        )
    if data.links is not None:
        if set(data.links) - {s.id for s in live_sources(db)}:
            conflict()
        db.execute("DELETE FROM links WHERE question=?", (uid,))
        db.executemany(
            "INSERT INTO links VALUES(?,?)", [(uid, s) for s in set(data.links)]
        )
    return next(x for x in questions(db) if x["id"] == uid)
