"""从可审阅的 SQL 建立独立人物库，生成库与原文索引分开。"""
import hashlib
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path


def people_index(corpus, notes):
    script = Path(__file__).with_name("人物.sql")
    target = script.parents[1] / ".reading-cache" / "人物.sqlite"
    source = script.read_bytes()
    version = hashlib.sha256(source).hexdigest()
    if target.exists():
        with closing(sqlite3.connect(target)) as db:
            if db.execute("select version from meta").fetchone() == (version,):
                return sqlite3.connect(target)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        snapshot = Path(temp) / "people"
        with closing(sqlite3.connect(snapshot)) as db:
            db.execute("pragma foreign_keys=on")
            db.executescript(source.decode("utf-8"))
            validate(db, corpus, notes)
            db.execute("create table meta(version text)")
            db.execute("insert into meta values (?)", (version,))
            db.commit()
        snapshot.replace(target)
    return sqlite3.connect(target)


def validate(db, corpus, notes):
    for person, line, anchor, card in db.execute("select person,line,anchor,card from event"):
        row = corpus.execute("select body from passage where source='新版' and line=?", (line,)).fetchone()
        if not row or not anchor or anchor not in row[0] or (card and card not in notes):
            raise ValueError(f"{person} 人物事件失配：新版 {line} / {card}")


def display(db, word):
    rows = db.execute("""select name,appellations,focus from person
        where instr(name,?) or instr(appellations,?) or name in
        (select person from event where instr(period,?) or instr(action,?) or instr(card,?))
        order by name""", (word,) * 5)
    for name, names, focus in rows:
        print(name, "｜", names, "｜", focus)
        events = db.execute("select period,line,action,card from event where person=? order by line", (name,))
        for period, line, action, card in events:
            print(f"  新版 {line} · {period} · {action}", card or "")
