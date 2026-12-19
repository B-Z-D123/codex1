"""只在临时目录中复演，不在工作树中建立任何阅读轨道。"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from blind.lab import ROOT, BOOKS, stream


class Cli(unittest.TestCase):
    def test_opening(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / 'blind').mkdir()
            for name in ['read.py', 'blind/lab.py', *(f for f, _ in BOOKS.values())]:
                shutil.copyfile(ROOT / name, home / name)

            def run(*args, ok=True, track='C'):
                p = subprocess.run([sys.executable, 'read.py', track, *args],
                                   capture_output=True, cwd=home, encoding='utf-8')
                self.assertEqual(p.returncode == 0, ok, p.stderr)
                return p.stdout

            def seal(track='C', **fields):
                path = home / '读本' / track / '草稿.json'
                data = json.loads(path.read_text(encoding='utf-8'))
                data.update(接续='下一段', **fields)
                path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
                run('seal', track=track)

            run('init', '轻量', '复演')
            self.assertIn('一15', run('next', '16'))
            run('next', '1', ok=False)
            seal(事件=[], 未完=True)
            run('next', '14')
            self.assertIn('一15', run('show'))
            seal(事件=[dict(人物=['主持人'], 至='一19', 总结='转播纽约报道。'),
                     dict(人物=['主持人','孙菲','苏任'], 总结='巴黎连线后尝试接通东京。')],
                 记录=[dict(类='精读', 记='从问候到反复呼叫。', 位置='一29', 短引='喂，喂',
                          依据=['2E2'])])
            self.assertIn('纽约', run('story'))
            self.assertIn('一29', run('text', '2E2'))
            self.assertIn('2N1', run('impact', '2E2'))
            self.assertIn('巴黎', run('person', '苏任'))
            self.assertNotIn('巴黎', run('--at','1','story'))
            run('--at','1','text','一17',ok=False)
            self.assertNotIn('反复呼叫', run('packet','独立','一21','一29'))
            self.assertIn('事件 2', run('stats'))
            self.assertIn('下一段', run('handoff'))
            run('note')
            seal(记录=[dict(记='待核实。')])
            self.assertIn('一29', run('find','苏任'))
            run('init', '自由', '复演', track='B')
            run('next','16', track='B')
            seal('B', 随笔='刚听到开场白。')
            self.assertNotIn('巴黎', run('story', track='B'))
            self.assertNotIn('开场白', run('story'))
            run('pause', '她的停顿让我想起别的事。')
            self.assertIn('停顿', run('handoff'))
            self.assertNotIn('停顿', run('--at','3','handoff'))
            self.assertIn('连续停读', run('pause', '先把刚才的疑问放一放。'))
            self.assertIn('一31', run('next', '1'))

    def test_edition_seams(self):
        last = None
        jumps = []
        last_text = None
        for pos, line in stream(ROOT):
            if line.strip():
                last_text = pos
            if last and last[0] != pos[0]:
                jumps.append((last, pos))
            last = pos
        self.assertEqual(jumps, [('一25684','二25356'), ('二25502','一25689'),
                                 ('一228973','二221773')])
        self.assertEqual(last_text, '二256487')
        self.assertEqual(last, '二256491')
