# codex1
黑暗血时代解读

连续精读已到第四十一章，每轮十章，每章先读原文，再单列分析。

[太阳消失](精读/0001-太阳消失.md) · [全球恐慌](精读/0002-全球恐慌.md) · [黑暗时代](精读/0003-黑暗时代.md) · [怪物降临](精读/0004-怪物降临.md) · [怪物退避](精读/0005-怪物退避.md) · [生死之刻](精读/0006-生死之刻.md)

[一箭之威](精读/0007-一箭之威.md) · [八楼的高手](精读/0008-八楼的高手.md) · [二元天的境界](精读/0009-二元天的境界.md) · [偷袭！](精读/0010-偷袭！.md) · [多管闲事](精读/0011-多管闲事.md)

[恩将仇报的下场！](精读/0012-恩将仇报的下场！.md) · [身陷绝境](精读/0013-身陷绝境.md) · [活着真好](精读/0014-活着真好.md) · [战甲](精读/0015-战甲.md) · [半锅牛肉引起的血案](精读/0016-半锅牛肉引起的血案.md)

[谁秩序谁](精读/0017-谁秩序谁.md) · [勇气与道路](精读/0018-勇气与道路.md) · [猪脑髓的新用途](精读/0019-猪脑髓的新用途.md) · [新的怪物](精读/0020-新的怪物.md) · [重创触手怪物](精读/0021-重创触手怪物.md)

[战甲出世！](精读/0022-战甲出世！.md) · [杀虫三剑式](精读/0023-杀虫三剑式.md) · [什么是绝招？](精读/0024-什么是绝招？.md) · [全城大撤退](精读/0025-全城大撤退.md) · [再遇暴徒](精读/0026-再遇暴徒.md) · [除了我还有谁](精读/0027-除了我还有谁.md) · [杀戮之始](精读/0028-杀戮之始.md) · [救错人了](精读/0029-救错人了.md) · [余小海的觉醒](精读/0030-余小海的觉醒.md) · [交换](精读/0031-交换.md)

[我会去拿回赌约](精读/0032-我会去拿回赌约.md) · [暗能量](精读/0033-暗能量.md) · [三支箭](精读/0034-三支箭.md) · [五幅地图](精读/0035-五幅地图.md) · [继续战斗](精读/0036-继续战斗.md) · [女孩是谁](精读/0037-女孩是谁.md) · [你是一个演员](精读/0038-你是一个演员.md) · [出城开始](精读/0039-出城开始.md) · [觉醒战士](精读/0040-觉醒战士.md) · [诱人的大巴一号](精读/0041-诱人的大巴一号.md)

正文、旧版和作者答疑均可用 Python 3.11 及以上版本在本地检索。以下命令在仓库根目录运行。首次运行会建立 SQLite 索引，原件或索引程序有变动时会自动重建。可长期保存的人工解读在 [reading/notes.json](reading/notes.json)，阅读方法和交接记录在[解读框架](解读框架.md)。

```sh
python3 reading/library.py search 天轨 --until 160
python3 reading/library.py search 追溯 --title 我好想她
python3 reading/library.py read 新版 86913 86925
python3 reading/library.py search --source 旧版 章节名出错
python3 reading/library.py search --source 答疑 封兽符
python3 reading/library.py search --any 离火元符 离火符 --limit 5
python3 reading/library.py notes 动机
python3 reading/library.py impact 天轨-01
python3 reading/library.py check
```

默认搜索第二版。多词默认须在同一段出现，`--any` 返回含任一词的段落。正文以原文件行号定位，答疑以 Word 段号定位并整组返回。限定阅读进度时使用当前版本的行号，答疑时间未定，单独查询。搜索结果按原文顺序排列，末尾出现续查提示时可按提示翻页。标题是邻近原始标题，章末附言和分卷文字也保留在原位。

### 查人物、势力和命题

```sh
python3 reading/library.py people 大俊
python3 reading/library.py people 神国-新
python3 reading/library.py notes 火虫 --kind 体系
python3 reading/library.py notes --kind 势力
python3 reading/library.py notes --kind 世界观
python3 reading/library.py notes --kind 推论
python3 reading/library.py notes --kind 命题
python3 reading/library.py impact 古战-02
```

独立的[人物库源文件](reading/人物.sql)含人物和事件两张表。检索或校验时会生成可单独用 SQLite 打开的 `.reading-cache/人物.sqlite`。按名字、称谓、事件用语或专题编号可以调出人物线。人物记录依原文出场顺序显示，并另记事件时期，因而能分辨古战发生与后来作证。事件末尾的编号可用 `notes 编号` 查论据，原文可用 `read 新版 起始行 结束行` 回读。[专题条目](reading/专题.json)与既有笔记共享编号和依赖关系。
