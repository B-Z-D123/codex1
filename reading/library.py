"""《黑暗血时代》本地检索。运行 python3 reading/library.py -h 查看用法。"""
import argparse
import hashlib
import json
import re
import sqlite3
import tempfile
from contextlib import closing
from graphlib import TopologicalSorter
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

import people

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "新版": "《黑暗血时代》第二版（末日预言）.txt",
    "旧版": "黑暗血时代旧版_030558.txt",
    "答疑": "性感飘火在线答疑.docx",
}
DB = ROOT / ".reading-cache" / "corpus.sqlite"
NOTES = ROOT / "reading" / "notes.json"
NUM = "一二三四五六七八九十百千零〇两0-9"
TITLE = re.compile(rf"^(?:第?[{NUM}]+章|第一千四百四十[三四五]卷)\s*\S")


def passages(source, path):
    if source == "答疑":
        with ZipFile(path) as archive:
            doc = ElementTree.fromstring(archive.read("word/document.xml"))
        paragraphs = []
        for line, p in enumerate(doc.findall(".//{*}p"), 1):
            body = "".join(n.text or "" for n in p.findall(".//{*}t")).strip()
            if body:
                paragraphs.append((line, body))
        if len(paragraphs) % 2:
            raise ValueError("答疑段落配对有变化，请核对文档")
        for i in range(0, len(paragraphs), 2):
            start, question = paragraphs[i]
            end, answer = paragraphs[i + 1]
            yield source, start, end, f"问答 {i // 2 + 1}", question + "\n答：" + answer
        return
    encoding = "utf-16" if source == "新版" else "utf-8-sig"
    title = "卷首"
    with path.open(encoding=encoding) as file:
        for line, raw in enumerate(file, 1):
            body = raw.strip()
            heading = body.lstrip("\u200b").strip()
            if TITLE.match(heading):
                title = heading
            if body:
                yield source, line, line, title, body


def open_index():
    signature = hashlib.sha256(Path(__file__).read_bytes())
    for name in SOURCES.values():
        with (ROOT / name).open("rb") as file:
            signature.update(hashlib.file_digest(file, "sha256").digest())
    version = signature.hexdigest()
    DB.parent.mkdir(exist_ok=True)
    if DB.exists():
        with closing(sqlite3.connect(DB)) as db:
            if db.execute("select signature from meta").fetchone() == (version,):
                return sqlite3.connect(DB)
    with tempfile.TemporaryDirectory(dir=DB.parent) as temp:
        snapshot = Path(temp) / "index"
        with closing(sqlite3.connect(snapshot)) as db:
            db.execute("create table meta(signature text)")
            db.execute("insert into meta values (?)", (version,))
            db.execute("create table passage(source text, line integer, last integer, title text, body text, primary key(source,line))")
            for source, name in SOURCES.items():
                db.executemany("insert into passage values (?,?,?,?,?)", passages(source, ROOT / name))
            db.commit()
        snapshot.replace(DB)
    return sqlite3.connect(DB)


def check(notes, db):
    graph = {}
    for key, card in notes.items():
        if card["状态"] == "有依据的推断" and not card.get("可靠度"):
            raise ValueError(f"{key} 推论缺少可靠度")
        if card.get("类别") == "命题" and not card.get("复查"):
            raise ValueError(f"{key} 命题缺少复查条件")
        deps = card["依据"]
        if missing := set(deps) - notes.keys():
            raise ValueError(f"{key} 引用不存在的条目 {missing}")
        graph[key] = deps
        if not card["出处"] and not deps:
            raise ValueError(f"{key} 缺少出处或依据")
        for source, line, anchor in card["出处"]:
            row = db.execute("select line, body from passage where source=? and line<=? and last>=?", (source,line,line)).fetchone()
            body = row[1] if row else ""
            if source == "答疑" and row:
                question, answer = body.split("\n答：", 1)
                body = question if line == row[0] else answer
            if not anchor or anchor not in body:
                raise ValueError(f"{key} 引文失配：{source} {line} {anchor}")
    return tuple(TopologicalSorter(graph).static_order())


def show(key, card):
    print(key, card["状态"], card["判断"])
    for field, value in card.items():
        if field not in ("状态", "判断") and value:
            print(" ", field, json.dumps(value, ensure_ascii=False))


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"笔记中出现重复键：{key}")
        result[key] = value
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    search = sub.add_parser("search", help="段内字面检索，多词取交集")
    search.add_argument("words", nargs="+")
    search.add_argument("--source", choices=SOURCES, default="新版")
    search.add_argument("--any", action="store_true", help="各检索词取并集，可用于别称、异写或相关动作")
    search.add_argument("--title", default="", help="原章名包含的文字")
    search.add_argument("--from-line", type=int, default=1)
    search.add_argument("--until", type=int, help="截至此版本的原文行号或答疑段号")
    search.add_argument("--limit", type=int, default=12)
    read = sub.add_parser("read", help="回读原文范围，答疑保持整对")
    read.add_argument("source", choices=SOURCES)
    read.add_argument("start", type=int)
    read.add_argument("end", type=int, nargs="?")
    find = sub.add_parser("notes", help="按标签、名字、问题、编号检索笔记")
    find.add_argument("word", nargs="?", default="")
    find.add_argument("--kind", choices=["体系","势力","世界观","推论","命题"])
    person = sub.add_parser("people", help="查询独立人物库，按名字、称谓、事件或条目编号检索")
    person.add_argument("word", nargs="?", default="")
    impact = sub.add_parser("impact", help="查一项判断的全部下游依赖")
    impact.add_argument("id")
    sub.add_parser("check", help="校验笔记引文和依赖，报告各文本索引范围")
    args = p.parse_args()
    with closing(open_index()) as db:
        if args.cmd in ("search", "read"):
            if args.cmd == "read":
                sql = "select * from passage where source=? and last>=? and line<=? order by line"
                params = (args.source, args.start, args.end if args.end is not None else args.start)
            else:
                if args.limit < 1:
                    p.error("--limit 应为正整数")
                joiner = " or " if args.any else " and "
                cond = joiner.join("instr(body,?)>0" for _ in args.words)
                sql = f"select * from passage where source=? and line>=? and last<=? and instr(title,?)>0 and ({cond}) order by line limit ?"
                params = (args.source, args.from_line, args.until if args.until is not None else 2**62, args.title, *args.words, args.limit + 1)
            for index, (src, start, end, title, body) in enumerate(db.execute(sql, params)):
                if args.cmd == "search" and index == args.limit:
                    print(f"还有结果。继续检索请加 --from-line {start}")
                    break
                print(f"{src} {start}–{end} {title} | {body}")
            return
        notes = json.loads(NOTES.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
        topics = json.loads(NOTES.with_name("专题.json").read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
        if notes.keys() & topics.keys():
            raise ValueError("专题与笔记编号重叠")
        notes.update(topics)
        order = check(notes, db)
        if args.cmd in ("check", "people"):
            with closing(people.people_index(db, notes)) as persons:
                people.validate(persons, db, notes)
                if args.cmd == "people":
                    people.display(persons, args.word)
                    return
                print("人物库", persons.execute("select count(*) from person").fetchone()[0], "人", persons.execute("select count(*) from event").fetchone()[0], "条记录")
        if args.cmd == "check":
            for src, count, last in db.execute("select source,count(*),max(last) from passage group by source"):
                print(src, count, "条；末条止于", last)
            print(len(notes), "项笔记的引文与依赖校验通过")
        elif args.cmd == "notes":
            for key, card in notes.items():
                if args.kind and card.get("类别") != args.kind:
                    continue
                if args.word in key or args.word in json.dumps(card, ensure_ascii=False):
                    show(key, card)
        else:
            if args.id not in notes:
                p.error("未知笔记编号")
            affected = {args.id}
            for key in order:
                if affected.intersection(notes[key]["依据"]):
                    affected.add(key)
                    show(key, notes[key])
            if len(affected) == 1:
                print("尚无下游条目")


if __name__ == "__main__":
    main()
