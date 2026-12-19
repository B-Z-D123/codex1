"""轻量精读。复用严格盲读的原文顺序与坐标，不读取其研究记录。"""
import argparse
import json
import re
import sys
from collections import Counter
from itertools import islice
from pathlib import Path

from blind.lab import ROOT, digest, distinct, require, stream


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def strings(values):
    return isinstance(values, list) and all(nonempty(x) for x in values)


def load(path):
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=distinct)


def write(path, data):
    with path.open('x', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')


def numbered(lines):
    return '\n'.join(f'{pos} {s.strip()}' for pos, s in lines if s.strip())


def init(folder, mode, source):
    folder.mkdir(parents=True, exist_ok=False)
    write(folder / '起点.json', {'版': 1, '读法': mode, '起点': source})


# 每条认识默认只需一句话。额外字段仅在发生对应的认识变化时填写。
NOTE_FIELDS = {
    '类', '记', '位置', '短引', '依据', '承接', '触发', '称谓', '状态',
    '预期', '反例', '对象', '机会', '结果', '同源', '题',
}
KINDS = '精读 灵感 问题 假说 检验 称谓 提示 重读 修正 观察 随想'.split()
RESULTS = '支持部分 反驳 撤回 重开 无法区分'.split()


class Book:
    """权威材料只存原件和各期记录。派生关系只在给定的历史截面内重建。"""

    def __init__(self, folder, at=None, root=ROOT):
        self.folder = folder
        self.at = at
        self.config = load(folder / '起点.json')
        require(self.config.get('版') == 1 and self.config.get('读法') in ('轻量','自由')
                and self.config.get('起点') in ('新读','复演'), '起点配置无效')
        self.head = digest(self.config)
        self.draft = folder / '草稿.json'
        self.source = stream(root)
        self.opened = None
        self.lines = []
        self.index = {}
        self.pages = []
        self.items = {}
        self.events = {}
        self.aliases = {}
        self.dependencies = {}
        self.pending = 0  # 尚未写入总结的第一行下标
        if at is None:
            at = sum(1 for _ in folder.glob('[0-9]*.json'))
        require(at >= 0, '期号须非负')
        for num in range(1, at + 1):
            doc = load(folder / f'{num:06}.json')
            stamp = doc.pop('封印')
            require(digest(doc) == stamp, f'第{num}期记录被改动')
            self.accept(doc)

    def close(self):
        self.source.close()

    @property
    def light(self):
        return self.config['读法'] == '轻量'

    def start(self, n, reflection=None):
        require(self.at is None, '历史只读')
        require(not self.draft.exists(), '已有草稿，请用 show 恢复')
        require(0 <= n <= 1000, '每次最多开放1000个物理行')
        lines = list(islice(self.source, n))
        require(not n or lines, '已到读本末尾')
        doc = {'期': len(self.pages)+1, '前印': self.head, '行数': len(lines),
               '原文印': digest(lines), '接续': '', '记录': []}
        if self.light:
            doc.update(事件=[], 未完=False)
            if lines and numbered(self.lines[self.pending:] + lines):
                doc['事件'].append({'人物': [], '总结': ''})
            elif self.pending < len(self.lines):
                doc['未完'] = True
        else:
            doc['随笔'] = ''
        if reflection is not None:
            require(n == 0 and nonempty(reflection), '驻读时留一句想法即可')
            if self.light:
                doc['未完'] = self.pending < len(self.lines)
                doc['记录'] = [{'类': '随想', '记': reflection}]
            else:
                doc['随笔'] = reflection
            doc['接续'] = self.pages[-1]['接续'] if self.pages else '从开头读起'
        write(self.draft, doc)
        self.opened = lines
        return lines

    def read_lines(self, doc):
        require(doc['期'] == len(self.pages)+1 and doc['前印'] == self.head, '期号或前印不符')
        n = doc['行数']
        require(type(n) is int and 0 <= n <= 1000, '行数无效')
        lines = self.opened if self.opened is not None else list(islice(self.source, n))
        require(len(lines) == n and digest(lines) == doc['原文印'], '开放范围或原文有变动')
        return lines

    def pos(self, key):
        require(key in self.index, f'{key} 不在开放范围内')
        return self.index[key]

    def span(self, start, end):
        i, j = self.pos(start), self.pos(end)
        require(i <= j, '原文范围颠倒')
        return self.lines[i:j+1]

    def register(self, key, row):
        deps = row.get('依据', [])
        require(strings(deps) and all(d in self.items for d in deps), key+' 依据须为已登记编号数组')
        self.dependencies[key] = set(deps)
        self.items[key] = row

    def summaries(self, doc):
        require(isinstance(doc['事件'], list) and type(doc['未完']) is bool, '检查事件、未完')
        for i, event in enumerate(doc['事件'], 1):
            key = f"{doc['期']}E{i}"
            require(set(event) <= {'人物','总结','至','依据'}, key+' 未知字段')
            require(strings(event['人物']) and nonempty(event['总结']), key+' 需要人物数组和总结')
            end = self.pos(event['至']) if '至' in event else len(self.lines)-1
            block = self.lines[self.pending:end+1]
            require(numbered(block), key+' 范围为空，请检查事件顺序和「至」')
            self.register(key, event)
            self.events[key] = (block[0][0], block[-1][0], event)
            self.pending = end+1
        rest = self.lines[self.pending:]
        if not numbered(rest):
            self.pending = len(self.lines)
        require(doc['未完'] == (self.pending < len(self.lines)),
                '尚有原文未总结时，请留出范围并设未完为 true。已总结至末尾则设为 false')

    def note(self, key, row):
        kind = row.get('类', '灵感')
        require(set(row) <= NOTE_FIELDS and kind in KINDS and nonempty(row['记']), key+' 检查类别、字段及记')
        require(strings(row.get('触发', [])), key+' 触发应为词语数组')
        for field in set(row) - {'触发','依据','称谓'}:
            require(nonempty(row[field]), key+' 需要文本 '+field)
        if '位置' in row:
            self.pos(row['位置'])
        if '短引' in row:
            require(row['短引'] in self.lines[self.pos(row['位置'])][1], key+' 引文不符')
        if '承接' in row:
            require(row['承接'] in self.items, key+' 承接应指向旧记录')
        if kind == '称谓':
            names = row['称谓']
            require(strings(names) and len(set(names)) == len(names) == 2, key+' 需要两个不同称谓')
            require(row['状态'] in ('猜测','确认','撤销'), key+' 未知称谓状态')
            require('位置' in row or row.get('依据'), key+' 请标明原文位置或依据')
            self.aliases[tuple(sorted(names))] = key
        else:
            require(not {'称谓','状态'}.intersection(row), key+' 称谓和状态只用于称谓记录')
        if kind == '假说':
            require('预期' in row and '反例' in row, key+' 缺预期或反例，可先记为灵感')
        if kind == '检验':
            target = row['对象']
            require(self.items.get(target, {}).get('类') == '假说', key+' 对象须为此前假说')
            require(row['结果'] in RESULTS and '位置' in row, key+' 检查结果及原文位置')
            require(row['机会'] in ('看到了','明示未发生','仅未写','条件不齐','无观察机会'),
                    key+' 无效观察机会')
            if row['机会'] not in ('看到了','明示未发生'):
                require(row['结果'] in ('无法区分','重开'), key+' 观察不足，不能据此判定')
        else:
            require(not {'对象','机会','结果'}.intersection(row), key+' 检验字段误用')
        self.register(key, row)
        if kind == '检验':
            self.dependencies[key].add(row['对象'])

    def accept(self, doc):
        expected = {'期','前印','行数','原文印','接续','记录'}
        expected.update({'事件','未完'} if self.light else {'随笔'})
        require(set(doc) == expected and nonempty(doc['接续']), '检查草稿字段，填一句接续')
        lines = self.read_lines(doc)
        for p, text in lines:
            self.index[p] = len(self.lines)
            self.lines.append((p, text))
        if self.light:
            self.summaries(doc)
        else:
            require(nonempty(doc['随笔']), '请写随笔')
        require(isinstance(doc['记录'], list), '记录应为数组')
        for i, row in enumerate(doc['记录'], 1):
            self.note(f"{doc['期']}N{i}", row)
        self.pages.append(doc)
        self.head = digest(doc)

    def seal(self):
        require(self.at is None, '历史只读')
        doc = load(self.draft)
        self.accept(doc)
        write(self.folder / f"{doc['期']:06}.json", {**doc, '封印': self.head})
        self.draft.unlink()
        self.opened = None

    def names(self, name):
        names = {name}
        while True:
            count = len(names)
            for pair, key in self.aliases.items():
                if names.intersection(pair) and self.items[key]['状态'] == '确认':
                    names.update(pair)
            if count == len(names):
                return names

    def history(self, name=None):
        names = self.names(name) if name else None
        for key, (start, end, row) in self.events.items():
            if names is None or names.intersection(row['人物']):
                yield f"**{key} · {start}—{end}** {'、'.join(row['人物'])}\n\n{row['总结']}"

    def impact(self, key):
        require(key in self.items, '找不到这条记录')
        found = {key}
        for k, parents in self.dependencies.items():
            if found.intersection(parents):
                found.add(k)
        return [k for k in self.items if k in found]

    def review(self, lines):
        text = numbered(lines)
        done = {r.get('承接') for r in self.items.values()}
        for key, row in self.items.items():
            if any(t in text for t in row.get('触发', [])):
                print('触发', key, row['记'])
            if row.get('结果') in ('反驳','撤回','重开'):
                print('请核对', row['对象'], '及其依赖项', *self.impact(row['对象'])[1:])
            if row.get('类') == '重读' and key not in done:
                print('重读建议', key, row['记'])

    def packet(self, start, end, role, prompt):
        require((role == '独立' and not prompt) or (role != '独立' and nonempty(prompt)),
                '独立包不接受提示。其余包须明确附上现象、新认识或待反驳的假说')
        task = {
            '独立': '只读原文，自行选出值得保留的人物、事件、原话和疑问。先冻结回答。',
            '竞争': '现象由协调者提供。独立提出解释，写下能区分解释的观察。',
            '复读': '带着给定的新认识重读。找依据和不合之处，区分新读法与原文描述。',
            '反证': '寻找假说最弱的前提、反例和竞争解释。允许保留原说。',
        }[role]
        return (f'# {role}阅读 · {start}—{end}\n\n{task} 请附行号，注明哪些来自提示。'
                f'\n\n{prompt or ""}\n\n{numbered(self.span(start,end))}')


def display(book, args):
    cmd = args.cmd
    if cmd == 'pause':
        book.start(0, args.thought)
        book.seal()
        print('已封存随想，正文进度未变。第', len(book.pages), '期')
        if len(book.pages) >= 2 and not book.pages[-2]['行数']:
            print('已经连续停读两期，可以把未决想法留下，回到原文。')
    elif cmd in ('next', 'note'):
        if cmd == 'next':
            require(args.n > 0, '行数须为正')
        lines = book.start(args.n if cmd == 'next' else 0)
        print(numbered(lines))
        print('填写', book.draft.relative_to(ROOT))
    elif cmd in ('show','review'):
        lines = []
        if book.at is None and book.draft.exists():
            lines = book.read_lines(load(book.draft))
        elif cmd == 'show':
            raise ValueError('没有草稿')
        if cmd == 'show':
            if book.light:
                print(numbered(book.lines[book.pending:]))
            print(numbered(lines))
        else:
            if not lines:
                n = next((d['行数'] for d in reversed(book.pages) if d['行数']), 0)
                lines = book.lines[-n:] if n else []
            book.review(lines)
    elif cmd in ('seal','status','handoff'):
        if cmd == 'seal':
            book.seal()
        print(book.config['读法'], book.config['起点'], len(book.pages), '期',
              len(book.events), '事件', len(book.items)-len(book.events), '条记录')
        print('校验通过', book.head)
        if book.pages:
            print('读至', book.lines[-1][0] if book.lines else '起点', book.pages[-1]['接续'])
        if book.light and book.pending < len(book.lines):
            print('待总结自', book.lines[book.pending][0])
        if book.at is None and book.draft.exists():
            print('有草稿，先用 show 恢复')
        if cmd == 'handoff':
            print(*list(book.history())[-3:], sep='\n\n')
            if book.light:
                for d in book.pages[-2:]:
                    for r in d['记录']:
                        if r.get('类') == '随想':
                            print('随想', r['记'])
            if not book.light:
                for page in book.pages[-2:]:
                    print(page['随笔'])
            for key, row in book.items.items():
                if row.get('类') == '提示':
                    print('已受提示', key, row['记'])
            book.review([])
    elif cmd in ('story','person'):
        if not book.light:
            require(cmd == 'story', '自由组请用 entries 搜随笔')
            for page in book.pages:
                print(f"## 第{page['期']}期\n\n{page['随笔']}\n")
        else:
            name = getattr(args, 'word', None)
            if name:
                names = book.names(name)
                print('检索称谓', '、'.join(sorted(names)))
                for pair, key in book.aliases.items():
                    if names.intersection(pair):
                        print(key, *pair, book.items[key]['状态'], book.items[key]['记'])
            print(*book.history(name), sep='\n\n')
    elif cmd in ('entries','impact'):
        hits = book.impact(args.word) if cmd == 'impact' else book.items
        for k in hits:
            data = json.dumps(book.items[k], ensure_ascii=False)
            if cmd == 'impact' or args.word == k or args.word in data:
                print(k, data)
        if cmd == 'entries' and not book.light:
            for d in book.pages:
                if args.word in d['随笔']:
                    print(d['期'], d['随笔'])
    elif cmd == 'stats':
        notes = [r for page in book.pages for r in page['记录']]
        people = Counter(name for _, _, e in book.events.values() for name in set(e['人物']))
        hypotheses = [r for r in notes if r.get('类') == '假说']
        topics = Counter(r['题'] for r in hypotheses if '题' in r)
        print('期数', len(book.pages), '零推进', sum(d['行数'] == 0 for d in book.pages), '物理行', len(book.lines), '原文字符（除换行）',
              sum(len(t) for _, t in book.lines))
        print('封存 JSON 字符（含格式）', sum(
            len((book.folder / f'{n:06}.json').read_text(encoding='utf-8'))
            for n in range(1, len(book.pages)+1)))
        print('事件', len(book.events), '称谓数（未合并）', len(people), '出现最多的称谓', people.most_common(5))
        print('记录分类', dict(Counter(r.get('类', '灵感') for r in notes)))
        print('明确同题且有多个假说的题数', sum(n > 1 for n in topics.values()))
        print('检验结果', dict(Counter(r['结果'] for r in notes if '结果' in r)))
        print('显式依赖假说的假说数', sum(
            any(book.items[d].get('类') == '假说' for d in r.get('依据', [])) for r in hypotheses))
    elif cmd == 'sample':
        used = {r.get('位置') for r in book.items.values()}
        choices = [i for i, (p, t) in enumerate(book.lines) if t.strip() and p not in used]
        require(choices, '没有未单独定位的行')
        i = choices[(int(book.head, 16) + args.n) % len(choices)]
        print('中心行', book.lines[i][0], '可能已经写入总结')
        print(numbered(book.lines[max(0,i-6):i+7]))
    elif cmd == 'find':
        print(numbered([(p, t) for p, t in book.lines if args.word in t]))
    elif cmd == 'text':
        if args.start in book.events:
            a, b, _ = book.events[args.start]
            require(not args.end, '事件编号无需终点')
        else:
            a, b = args.start, args.end or args.start
        print(numbered(book.span(a, b)))
    elif cmd == 'packet':
        print(book.packet(args.start, args.end, args.role, args.prompt))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('track', help='独立读本名称')
    parser.add_argument('--at', type=int, help='只读历史封存点')
    sub = parser.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('init')
    p.add_argument('mode', choices=['轻量','自由'])
    p.add_argument('source', choices=['新读','复演'])
    sub.add_parser('pause', help='随想，不推进原文').add_argument('thought')
    for name in ('status','show','note','seal','story','handoff','review','stats'):
        sub.add_parser(name)
    for name in ('find','person','impact','entries'):
        sub.add_parser(name).add_argument('word')
    for name, n in [('next', 120), ('sample', 0)]:
        sub.add_parser(name).add_argument('n', nargs='?', type=int, default=n)
    p = sub.add_parser('text')
    p.add_argument('start')
    p.add_argument('end', nargs='?')
    p = sub.add_parser('packet')
    p.add_argument('role', choices=['独立','竞争','复读','反证'])
    p.add_argument('start')
    p.add_argument('end')
    p.add_argument('prompt', nargs='?')
    args = parser.parse_args()
    require(re.fullmatch(r'[\w-]+', args.track), '名称请用中文、字母、数字、下划线或短横线')
    folder = ROOT / '读本' / args.track
    if args.at is not None:
        require(args.cmd not in ('init','next','note','seal','show','pause'), '历史只读且不可看草稿')
    if args.cmd == 'init':
        init(folder, args.mode, args.source)
        print('已创建', args.track, args.mode, args.source)
        return
    book = Book(folder, args.at)
    try:
        display(book, args)
    finally:
        book.close()


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        sys.exit(f'未完成，请检查读本、记录或路径。{exc}')
