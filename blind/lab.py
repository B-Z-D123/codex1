"""原文分段、研究记录与盲读边界。只用 Python 标准库。"""
import argparse
from collections import defaultdict
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
import re
import sys

HOME = Path(__file__).resolve().parent
ROOT = HOME.parent
BOOKS = {"一": ("黑暗血时代旧版_030558.txt", "utf-8-sig"),
         "二": ("《黑暗血时代》第二版（末日预言）.txt", "utf-16")}
# 行号是各自原件的物理行。第二段仅补第一版中间缺失的正文。
ORDER = [("一", 1, 25684), ("二", 25356, 25502),
         ("一", 25689, 228973), ("二", 221773, None)]
FIELDS = {
    "摘录": "位置 短引 层次 归属 同源",
    "问题": "提问 缘起 触发",
    "假说": "问题 解释 前提 依据 区分 机会 预期 反例",
    "检验": "对象 依据 可见性 结果 理由",
    "反馈": "类型 内容 涉及",
    "裁定": "问题 状态 依据 理由 重开条件",
    "画像": "人物 侧面 对象 处境 读法 改判 再看 触发 依据",
    "场景": "人物 人物体验 关系积累 文学表现 依据 触发",
}
KINDS = tuple(FIELDS)
FORM = {"接续": "", **{kind: [] for kind in KINDS}, "未完": [], "无人物": ""}
SCENE_GUIDE = "场景尚未回看。写下人物体验、关系积累和文学表现。跨页用「未完」留本段摘录编号，纯资料可写「无人物」的理由。"
LAYERS = {"叙述", "所见", "言语", "转述", "内心", "推测", "未定"}
VISIBLE = {"看到了", "明示未发生", "仅未写", "无观察机会", "条件不齐"}
RESULTS = {"支持一部分", "反驳", "不能区分", "撤回前提", "重开"}
FEEDBACK = {"指出错误", "提供证据", "提供方向", "公布答案"}
MAX_LINES = 300


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def distinct(pairs):
    out = {}
    for k, v in pairs:
        require(k not in out, "重复字段 " + k)
        out[k] = v
    return out


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=distinct)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":")).encode()).hexdigest()


def save(path, doc):
    with path.open("x", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
        f.write("\n")


def stream(root):
    for src, start, end in ORDER:
        name, encoding = BOOKS[src]
        with (root / name).open(encoding=encoding) as f:
            for n, line in enumerate(islice(f, start-1, end), start):
                yield f"{src}{n}", line.rstrip("\n")


def sequence(v):
    return isinstance(v, list) and all(isinstance(w, str) and w.strip() for w in v)


class Study:
    def __init__(self, root, folder, mode, at=None):
        self.folder = folder
        self.mode = mode
        self.at = at
        self.draft = folder / "草稿.json"
        self.src = stream(root)
        self.pages = []
        self.text = {}
        self.when = {}
        self.rows = {}
        self.parents = {}
        self.touched = defaultdict(set)
        self.states = {}
        self.profiles = {}
        self.pending = {}
        self.models = defaultdict(list)
        self.checks = defaultdict(list)
        self.head = "0" * 64
        if at is not None:
            require(at >= 0, "期号不能为负")
        i = 1
        while at is None or i <= at:
            p = folder / f"{i:06}.json"
            if not p.is_file():
                require(at is None, "这个封存点不存在")
                break
            doc = load(p)
            stamp = doc.pop("封印")
            require(stamp == digest(doc), f"第{i}期封印不符")
            self.accept(doc)
            i += 1
        if at is None:
            require(len(list(folder.glob("[0-9]*.json"))) == i-1, "封存编号有缺口")

    def close(self):
        self.src.close()

    def consume(self, count):
        require(type(count) is int and 0 <= count <= MAX_LINES, "期内行数越界")
        return list(islice(self.src, count))

    def open_page(self, count):
        require(self.at is None, "历史视图不可写")
        require(not self.draft.exists(), "先完成已有草稿。用 show 恢复")
        self.folder.mkdir(parents=True, exist_ok=True)
        lines = self.consume(count)
        require(not count or lines, "主读本已结束")
        doc = dict(方式=self.mode, 期=len(self.pages)+1, 前印=self.head, 行数=len(lines),
                   原文印=digest(lines), **FORM)
        save(self.draft, doc)
        return lines

    def read_page(self, doc):
        # 读取早期封存时兼容当时的字段，不回填新判断。
        optional = {"裁定", "画像", "场景", "未完", "无人物"}
        require(set(doc) | optional == set(FORM) | {"方式","期","前印","行数","原文印"}, "期记录字段有误")
        require(doc["方式"] == self.mode and doc["期"] == len(self.pages)+1 and
                doc["前印"] == self.head, "轨道、期号或前印不符")
        lines = self.consume(doc["行数"])
        require(len(lines) == doc["行数"] and digest(lines) == doc["原文印"], "原文或开放范围变化")
        return lines

    def accept(self, doc, *, sealing=False):
        lines = self.read_page(doc)
        current = doc["期"]
        require(isinstance(doc["接续"], str) and doc["接续"].strip(), "写下停处及未完动作")
        self.text.update(lines)
        self.when.update((pos, current) for pos, _ in lines)
        for kind in KINDS:
            require(isinstance(doc.get(kind, []), list), kind+"须为数组")
            for row in doc.get(kind, []):
                self.register(kind, row, current)
        if sealing or {"场景", "未完", "无人物"}.intersection(doc):
            self.check_scenes(doc, lines)
        # 下一期产生的改写继承此前实际得到的提示，但前一期的原始记录不被更改。
        for feedback in doc["反馈"]:
            for subject in feedback["涉及"]:
                self.touched[subject].add(feedback["编号"])
        self.pages.append(doc)
        self.head = digest(doc)

    def check_scenes(self, doc, lines):
        """只核对有没有回看和依据。场景是否读透仍须人工复核。"""
        unfinished = doc.get("未完", [])
        why = doc.get("无人物", "")
        require(sequence(unfinished) and len(set(unfinished)) == len(unfinished),
                "未完应为本段摘录编号数组，不重复")
        require(isinstance(why, str), "无人物须说明理由")
        present = {p for p, t in lines if t.strip()}
        cited = {key for r in doc.get("场景", []) for key in r["依据"]}
        covered = any(self.rows[k][2]["位置"] in present for k in cited)
        for key in unfinished:
            require(key in self.rows and self.rows[key][0] == "摘录" and
                    self.rows[key][2]["位置"] in present, "未完只能引用本段摘录 "+key)
            require(key not in cited, "同一摘录不能同时标为未完和已读 "+key)
        if why.strip():
            require(present and not covered and not unfinished, "无人物只用于本段没有人物场景时")
        elif present:
            require(covered or unfinished, SCENE_GUIDE)
        for key in cited:
            self.pending.pop(key, None)
        for key in unfinished:
            self.pending[key] = doc["期"]

    def show_pending(self):
        for key, num in self.pending.items():
            r = self.rows[key][2]
            print(f"未完 · {num}期", key, r["位置"], r["短引"])

    def seal(self):
        require(self.at is None, "历史视图不可写")
        doc = load(self.draft)
        self.accept(doc, sealing=True)
        doc["封印"] = self.head
        save(self.folder / f"{len(self.pages):06}.json", doc)
        self.draft.unlink()

    def register(self, kind, r, current):
        key = r["编号"]
        require(isinstance(key, str) and re.fullmatch(r"[\w-]+", key) and key not in self.rows,
                "编号缺失或重复 " + str(key))
        allowed = set(FIELDS[kind].split()) | {"编号", "标签", "受助"}
        if kind == "假说":
            allowed.update(("修订自", "改动"))
            require(("修订自" in r) == ("改动" in r), key+" 修订自和改动须一并记录")
        if kind == "画像":
            allowed.add("承接")
        require(not (set(r) - allowed), key+" 未知字段 "+str(sorted(set(r) - allowed)))
        for field in FIELDS[kind].split():
            value = r.get(field)
            if field in ("依据", "触发", "缘起", "涉及") or (kind == "场景" and field == "人物"):
                require(sequence(value) and (value or field == "涉及"), key+" 列表有误 "+field)
            else:
                require(isinstance(value, str) and value.strip(), key+" 缺 "+field)
        require(sequence(r.get("标签", [])), key+" 标签应为列表")
        refs = []
        if kind == "摘录":
            pos = r["位置"]
            require(r["层次"] in LAYERS and r["短引"] in self.text.get(pos, ""), key+" 引文、位置或层次不符")
        elif kind == "场景":
            refs = r["依据"][:]
            require(all(d in self.rows and self.rows[d][0] == "摘录" for d in refs),
                    key+" 场景只能引用原文摘录")
        elif kind == "反馈":
            require(r["类型"] in FEEDBACK, key+" 反馈类型无效")
            for target in r["涉及"]:
                require(target in self.rows, key+" 未知反馈对象")
        elif kind == "裁定":
            q = r["问题"]
            require(q in self.rows and self.rows[q][0] == "问题", key+" 未知问题")
            require(r["状态"] in ("暂结","搁置","重开","跟踪"), key+" 未知状态")
            refs = [q] + r["依据"]
            require(all(d in self.rows and self.rows[d][0] == "检验" and
                        self.rows[self.rows[d][2]["对象"]][2]["问题"] == q
                        for d in r["依据"]), key+" 只能引用本题的检验")
            if r["状态"] == "暂结":
                require(any(self.rows[d][2]["结果"] in ("支持一部分","反驳")
                            for d in r["依据"]), key+" 暂结须有可区分的结果")
            self.states[q] = key
        else:
            refs = r["缘起" if kind == "问题" else "依据"][:]
            for dep in refs:
                require(dep in self.rows and self.rows[dep][0] in ("摘录","假说"),
                        key+" 只能引用已登记的摘录或假说，不可循环 "+dep)
            if kind == "画像":
                face = (r["人物"], r["侧面"])
                prev = self.profiles.get(face)
                require(r.get("承接") == prev, key+" 同一侧面须承接上一条画像 "+str(prev))
                require(any(self.rows[d][0] == "摘录" for d in refs), key+" 至少引用一条原文")
                if prev:
                    self.touched[key].update(self.touched[prev])
                self.profiles[face] = key
            if kind == "假说":
                q = r["问题"]
                require(q in self.rows and self.rows[q][0] == "问题", key+" 需要已登记问题")
                refs.append(q)
                self.models[q].append(key)
                if "修订自" in r:
                    prior = r["修订自"]
                    require(prior in self.rows and self.rows[prior][0] == "假说" and
                            self.rows[prior][1] < current and r.get("改动"), key+" 无有效修订来源或改动说明")
                    # 旧说只作历史关联。不能把新假说自动记成旧说的推论。
                    self.touched[key].update(self.touched[prior])
            if kind == "检验":
                target = r["对象"]
                require(target in self.rows and self.rows[target][0] == "假说", key+" 未登记假说")
                v, outcome = r["可见性"], r["结果"]
                require(v in VISIBLE and outcome in RESULTS, key+" 观察或结果类型有误")
                require(v in ("看到了","明示未发生") or outcome in ("不能区分","重开"),
                        key+" 不能从未写或观察不足推出证实或证伪")
                require(all(self.rows[d][0] == "摘录" for d in refs), key+" 检验只能用原文摘录")
                self.checks[target].append(key)
                refs.append(target)
        hints = r.get("受助", [])
        require(sequence(hints), key+" 受助必须是反馈编号列表")
        for hint in hints:
            require(hint in self.rows and self.rows[hint][0] == "反馈", key+" 反馈编号无效")
        self.touched[key].update(hints)
        for dep in refs:
            self.touched[key].update(self.touched[dep])
        self.rows[key] = (kind, current, r)
        self.parents[key] = refs

    def affected(self, start):
        self.flags()
        require(start in self.rows, "编号不存在")
        seen = {start}
        if self.rows[start][0] == "反馈":
            seen.update(self.rows[start][2]["涉及"])
        for k, deps in self.parents.items():
            if seen.intersection(deps) or start in self.touched[k]:
                seen.add(k)
        return seen

    def flags(self):
        result = defaultdict(set)
        for key, checks in self.checks.items():
            for c in checks:
                if self.rows[c][2]["结果"] in ("反驳","撤回前提","重开"):
                    result[key].add(c)
        for k, deps in self.parents.items():
            if self.rows[k][0] == "假说" and "修订自" in self.rows[k][2]:
                self.touched[k].update(self.touched[self.rows[k][2]["修订自"]])
            if self.rows[k][0] == "画像" and "承接" in self.rows[k][2]:
                self.touched[k].update(self.touched[self.rows[k][2]["承接"]])
            for d in deps:
                self.touched[k].update(self.touched[d])
                result[k].update(result[d])
        return result

    def timing(self, check):
        r = self.rows[check][2]
        t = self.rows[r["对象"]][1]
        dates = [self.when[self.rows[d][2]["位置"]] for d in r["依据"]]
        if min(dates) > t:
            return "后期开卷" if self.mode == "新读" else "复演后段"
        return "同段或回查"

    def print_rows(self, keys, detail=False, flags=None):
        if flags is None:
            flags = self.flags()
        ordered = (k for k in self.rows if k in keys) if isinstance(keys, set) else keys
        for key in ordered:
            kind, num, r = self.rows[key]
            bits = [f"{num}期", kind, key]
            if kind == "问题" and key in self.states:
                decision = self.rows[self.states[key]][2]
                bits.extend([decision["状态"], "重开条件 " + decision["重开条件"]])
            if kind == "检验":
                bits.append(self.timing(key))
            if flags[key]:
                bits.append("需重审 "+"/".join(sorted(flags[key])))
            if self.touched[key]:
                bits.append("受助或被提示 "+"/".join(sorted(self.touched[key])))
            if kind == "摘录":
                bits += [r["位置"], r["归属"], r["层次"], r["短引"]]
            elif kind == "画像":
                bits += [r["人物"], r["侧面"], r["对象"], r["改判"]]
            elif kind == "场景":
                bits += ["、".join(r["人物"]), r["关系积累"]]
            else:
                bits.append(r[{"问题":"提问","假说":"解释","检验":"理由","反馈":"类型","裁定":"理由"}[kind]])
            print(" · ".join(bits))
            if detail:
                print(json.dumps(r, ensure_ascii=False))

    def review(self, lines):
        self.show_pending()
        words = "\n".join(t for _, t in lines)
        now = len(self.pages)
        flags = self.flags()
        selected = set()
        waiting = []
        scenes = []
        for key, (kind, num, r) in self.rows.items():
            if kind == "场景" and any(w in words for w in r["触发"]):
                scenes.append(key)
            if kind == "问题":
                models = self.models[key]
                latest = max([num] + [self.rows[c][1] for k in models for c in self.checks[k]])
                waiting.append((latest, key))
                if any(w in words for w in r["触发"]):
                    selected.add(key)
            if kind == "假说" and flags[key]:
                last = self.rows[self.states[r["问题"]]][1] if r["问题"] in self.states else 0
                if any(self.rows[c][1] > last for c in flags[key]):
                    selected.add(r["问题"])
        print("命中触发词或需重审的问题", "、".join(sorted(selected)) or "无")
        # 即使一个旧问题从未再次出现关键词，也定期抽回。
        if waiting:
            choice = sorted(waiting)[now % len(waiting)][1]
            print("轮换反查", choice)
            selected.add(choice)
        for k, (kind, _, r) in self.rows.items():
            if kind == "假说" and r["问题"] in selected:
                selected.add(k)
                print(k, "条件", r["机会"], "预期", r["预期"], "反例", r["反例"])
        self.print_rows(selected, flags=flags)
        for k in self.profiles.values():
            r = self.rows[k][2]
            if flags[k] or any(w in words for w in r["触发"]):
                self.print_rows([k], flags=flags)
                print("再看", r["再看"])
        # 让较早的日常细节重新出现。先给原话，避免旧判断替读者作答。
        if scenes:
            print("旧场景命中", len(scenes), "处，先看最早和最近的原话。用 scene 编号查全文。")
            for k in dict.fromkeys((scenes[0], scenes[-1])):
                r = self.rows[k][2]
                print("场景", k, "、".join(r["人物"]))
                self.print_rows(r["依据"], flags=flags)

    def scene(self, word):
        flags = self.flags()
        for k, (cat, num, r) in self.rows.items():
            if cat != "场景" or not (word == k or any(word in t for t in
                    r["人物"] + r["触发"] + r.get("标签", []))):
                continue
            self.print_rows([k], flags=flags)
            for d in r["依据"]:
                opened = self.when[self.rows[d][2]["位置"]]
                if opened < num:
                    print(f"回看第{opened}期开过的原文，摘录于第{self.rows[d][1]}期")
                self.print_rows([d], flags=flags)
            print("人物体验", r["人物体验"])
            print("文学表现", r["文学表现"])

    def portrait(self, word):
        flags = self.flags()
        for k, (cat, _, r) in self.rows.items():
            if cat != "画像" or not any(word in r[f] for f in ("人物", "侧面", "对象")):
                continue
            self.print_rows([k], flags=flags)
            for field in ("处境","读法","再看"):
                print(field, r[field])
            self.print_rows(r["依据"], flags=flags)

    def sources(self, key):
        """只给原文，不先提示倾向。包含同题各说和检验用过的材料。"""
        require(key in self.rows and self.rows[key][0] == "问题", "请选择问题编号")
        models = self.models[key]
        pending = {key, *models, *(c for h in models for c in self.checks[h])}
        positions = set()
        for k in reversed(self.rows):
            if k in pending:
                pending.update(self.parents[k])
                if self.rows[k][0] == "摘录":
                    positions.add(self.rows[k][2]["位置"])
        show((p, t) for p, t in self.text.items() if p in positions)

    def sample(self, turn):
        """按封存点固定抽一行没摘过的原文，附前后文。"""
        require(turn >= 0, "抽查序号须非负")
        used = {r["位置"] for cat, _, r in self.rows.values() if cat == "摘录"}
        lines = [(p, t) for p, t in self.text.items() if t.strip()]
        choices = [i for i, (p, _) in enumerate(lines) if p not in used]
        require(choices, "没有尚未摘录的已封存原文")
        center = choices[(int(self.head, 16) + turn) % len(choices)]
        print("重读", lines[center][0])
        show(lines[max(0, center-2):center+3])

    def challenge(self, key):
        require(key in self.rows and self.rows[key][0] == "假说", "请选择假说")
        models = self.models[self.rows[key][2]["问题"]]
        groups = []
        for k in models:
            r = self.rows[k][2]
            pending = set(r["依据"])
            for d in reversed(self.rows):
                if d in pending and self.rows[d][0] == "假说":
                    pending.update(self.rows[d][2]["依据"])
            origins = defaultdict(list)
            for d in sorted(pending):
                if self.rows[d][0] == "摘录":
                    origins[self.rows[d][2]["同源"]].append(d)
            groups.append(set(origins))
            print(k, "前提", r["前提"], "区分", r["区分"])
            print("按来源合并", dict(origins))
        if len(groups) > 1:
            print("各说共同借用的来源", sorted(set.intersection(*groups)))
        print("拿掉共同依赖。换当事人、改变观察尺度或倒换因果方向，说明哪种结果会迫使自己改判。")
        self.print_rows(set(models) | {c for k in models for c in self.checks[k]}, True)


def echo(previous, new, anchors, full=False):
    """跨场再现的原词。未登记的字串也参与，不把重复等同于机制相同。"""
    def pieces(txt):
        for word in re.findall(r"[\u3400-\u9fff]{4,}", txt):
            for i in range(len(word)-3):
                yield word[i:i+4]
    hits = {}
    for loc, t in new:
        for w in pieces(t):
            hits.setdefault(w, loc)
    old = defaultdict(list)
    for p, t in previous.items():
        for w in set(pieces(t)) & hits.keys():
            if len(old[w]) < 3:
                old[w].append(p)
    paired = {w for w, positions in old.items() if len(positions) <= 2}
    saved = {w for quote in anchors for w in pieces(quote)}
    for label, words in [("曾摘录", paired & saved), ("未摘录", paired - saved)]:
        print(label, len(words), "组，本段之前有一或两行匹配")
        for w in sorted(words, key=lambda w: (len(old[w]), w))[:None if full else 10]:
            print(w, "、".join(old[w]), "→", hits[w])
        if len(words) > 10 and not full:
            print("还有", len(words)-10, "组，可用 echo --all 展开")


def show(lines):
    for loc, t in lines:
        if t.strip():
            print(loc, t.strip())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--replay", action="store_true", help="只在复演轨道操作，含先前阅读影响")
    p.add_argument("--at", type=int, help="只恢复指定封存点，禁用写入与草稿")
    sub = p.add_subparsers(dest="cmd", required=True)
    for cmd in ("status","show","seal","review","note"):
        sub.add_parser(cmd)
    sub.add_parser("echo").add_argument("--all", action="store_true")
    sub.add_parser("next").add_argument("lines", type=int, nargs="?", default=60)
    sub.add_parser("context").add_argument("pos")
    sub.add_parser("sample").add_argument("turn", type=int, nargs="?", default=0)
    for cmd in ("impact","challenge","find","entries","sources","portrait","scene"):
        q = sub.add_parser(cmd)
        q.add_argument("word")
        if cmd == "find":
            q.add_argument("--context", type=int, default=0)
    args = p.parse_args()
    if args.at is not None and args.cmd not in ("status","impact","challenge","entries","find","echo","review","context","sample","sources","portrait","scene"):
        p.error("历史视图只读，不包括开放中的段落")
    folder = ROOT/"复演"/"记录" if args.replay else HOME/"记录"
    state = Study(ROOT, folder, "复演" if args.replay else "新读", args.at)
    try:
        cmd = args.cmd
        if cmd in ("next","note"):
            if cmd == "next":
                require(args.lines > 0, "行数须为正")
            lines = state.open_page(0 if cmd == "note" else args.lines)
            show(lines)
            print("待封存", state.draft.relative_to(ROOT))
            if lines:
                print("有没有一句话，删了仍能讲清情节，人却变得陌生了？")
        elif cmd == "seal":
            state.seal()
            print(state.mode, "封存", len(state.pages), state.head)
            state.show_pending()
        elif cmd == "status":
            print(state.mode, len(state.pages), "期", len(state.rows), "项", "校验通过", state.head)
            if state.pages:
                print("读至", next((p for p in reversed(state.text) if state.text[p].strip()), "开头"), "接续", state.pages[-1]["接续"])
            if args.at is None and state.draft.exists():
                print("有未封存草稿，可用 show 恢复")
            state.show_pending()
        elif cmd == "sample":
            state.sample(args.turn)
        elif cmd == "sources":
            state.sources(args.word)
        elif cmd == "portrait":
            state.portrait(args.word)
        elif cmd == "scene":
            state.scene(args.word)
        elif cmd in ("entries","challenge","impact"):
            if cmd == "entries":
                state.print_rows({k for k, (_, _, r) in state.rows.items()
                                  if args.word in json.dumps(r, ensure_ascii=False)}, True)
            elif cmd == "impact":
                state.print_rows(state.affected(args.word))
            else:
                state.challenge(args.word)
        else:
            lines = []
            if args.at is None and state.draft.exists():
                lines = state.read_page(load(state.draft))
            if cmd == "show":
                show(lines)
            if cmd in ("echo", "review") and not lines and state.pages:
                lines = [(p, t) for p, t in state.text.items() if state.when[p] == len(state.pages)]
            if cmd == "echo" and lines:
                cutoff = state.when.get(lines[0][0], len(state.pages)+1)
                anchors = (r["短引"] for cat, num, r in state.rows.values()
                           if num < cutoff and cat == "摘录")
                echo({p: t for p,t in state.text.items() if state.when[p] < cutoff}, lines, anchors, args.all)
            if cmd == "review":
                state.review(lines)
            if cmd == "context":
                page = list(state.text.items()) + lines
                i = next((i for i,(pos, _) in enumerate(page) if pos == args.pos), None)
                require(i is not None, "位置不在开放范围")
                show(page[max(0,i-6):i+7])
            if cmd == "find":
                require(0 <= args.context <= 20 and args.word.strip(), "需要检索词，上下文为0至20个非空行")
                alltext = [(n,t) for n,t in list(state.text.items())+lines if t.strip()]
                wanted = set()
                for i, (_, t) in enumerate(alltext):
                    if args.word in t:
                        wanted.update(range(max(0,i-args.context), min(len(alltext),i+args.context+1)))
                show(alltext[i] for i in sorted(wanted))
                print("只查已开放范围。无匹配不能证明未发生。")
    finally:
        state.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError) as e:
        sys.exit(f"未完成，检查记录或来源文件。{e}")
