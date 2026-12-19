import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from read import Book, init, load, write


def source(_):
    yield from [('一1', '阿青进了门。'), ('一2', '他想说话。'), ('一3', '小五回来了。'),
                ('二7', '他点了点头。'), ('二8', '她喊他阿青。'), ('二9', '未开放的后文')]


class TestReading(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / 'C'
        p = patch('read.stream', source)
        p.start()
        self.addCleanup(p.stop)
        init(self.folder, '轻量', '复演')

    def page(self, n, **fields):
        b = Book(self.folder)
        b.start(n)
        doc = load(b.draft)
        b.draft.unlink()
        doc.update(接续='从这里继续', **fields)
        write(b.draft, doc)
        b.close()
        b = Book(self.folder)
        b.seal()
        return b

    def test_history(self):
        self.page(2, 事件=[dict(人物=['阿青'], 总结='进门')])
        self.page(1, 事件=[dict(人物=['小五'], 总结='归来')], 记录=[
            dict(类='称谓', 称谓=['小五','阿青'], 状态='猜测', 位置='一3', 记='可能')])
        b = self.page(2, 事件=[dict(人物=['阿青'], 总结='点头')], 记录=[
            dict(类='称谓', 称谓=['阿青','小五'], 状态='确认', 位置='二8', 记='当面称呼')])
        self.assertEqual(len(list(b.history('小五'))), 3)
        old = Book(self.folder, 2)
        self.assertEqual(len(list(old.history('小五'))), 1)
        self.assertNotIn('二8', old.index)
        with self.assertRaises(ValueError):
            old.start(1)
        b = self.page(0, 记录=[dict(类='称谓', 称谓=['小五','阿青'], 状态='撤销',
                                   位置='二8', 记='指代仍有歧义')])
        self.assertEqual(len(list(b.history('小五'))), 1)
        self.assertEqual(len(list(Book(self.folder, 3).history('小五'))), 3)

    def test_carry(self):
        self.page(2, 事件=[dict(人物=[], 总结='进门', 至='一1')], 未完=True)
        self.page(1, 事件=[], 未完=True)
        b = self.page(1, 事件=[dict(人物=['小五'], 总结='打断了他')])
        self.assertEqual(b.events['3E1'][:2], ('一2','二7'))
        self.assertEqual(b.pending, 4)

    def test_missing_summary(self):
        with self.assertRaises(ValueError):
            self.page(2, 事件=[])
        with self.assertRaises(ValueError):
            Book(self.folder).start(1)

    def test_future_quote(self):
        with self.assertRaises(ValueError):
            self.page(1, 事件=[], 未完=True, 记录=[dict(位置='二8', 记='提前')])

    def test_bad_quote(self):
        with self.assertRaises(ValueError):
            self.page(1, 事件=[], 未完=True, 记录=[dict(位置='一1', 短引='离开', 记='误引')])

    def test_impact(self):
        b = self.page(2, 事件=[dict(人物=['阿青'], 总结='未说话')], 记录=[
            dict(类='假说', 记='可能生气', 预期='摔门', 反例='笑', 依据=['1E1']),
            dict(记='另一种理解', 依据=['1N1']), dict(记='想法演变', 承接='1N1')])
        self.assertEqual(b.impact('1E1'), ['1E1','1N1','1N2'])
        with self.assertRaises(ValueError):
            self.page(0, 记录=[dict(类='检验', 对象='1N1', 机会='仅未写',
                                 结果='反驳', 记='没有写生气', 位置='一2')])

    def test_packet(self):
        b = self.page(2, 事件=[dict(人物=['阿青'], 总结='不可泄露的推断')])
        msg = b.packet('一1','一2','独立',None)
        self.assertNotIn('不可泄露', msg)
        self.assertIn('进了门', msg)
        with self.assertRaises(ValueError):
            b.packet('一1','一2','独立','剧透')
        with self.assertRaises(ValueError):
            b.packet('一1','一3','复读','新知识')

    def test_free(self):
        self.folder = self.folder.parent / 'B'
        init(self.folder, '自由','新读')
        self.page(2, 随笔='他为什么想说话？')
        self.assertEqual(Book(self.folder).pages[0]['随笔'], '他为什么想说话？')

    def test_changed_page(self):
        self.page(2, 事件=[], 未完=True)
        page = self.folder / '000001.json'
        doc = load(page)
        doc['接续'] = '事后改写'
        page.write_text(json.dumps(doc), encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'记录被改动'):
            Book(self.folder)

    def test_draft_isolation(self):
        Book(self.folder).start(2)
        self.assertEqual(Book(self.folder).index, {})
        self.assertEqual(Book(self.folder, 0).lines, [])


if __name__ == '__main__':
    unittest.main()
