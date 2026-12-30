# 一句话生成房子 · One Sentence House

输入总面积、卧室数量和卧室面积下限，生成一居室、两居室或三居室。端侧 0.6B 小模型只负责接住口语化需求，确定性几何求解器、Pascal MCP 回读复测与 Blender 碰撞校核负责守住空间物理约束，最后由 Pillow 和 FFmpeg 合成 44 秒移墙对比短片。

**深度技术博客**：[**《一句话生成房子，AI 把隔墙往西挪了半米》 (ARTICLE.md)**](ARTICLE.md) · [**网页阅读版**](https://zzgtylor.github.io/one-sentence-house/ARTICLE.html) · [**在线播放 44 秒原片**](https://zzgtylor.github.io/one-sentence-house/example/house.mp4)

![80 ㎡ 两居室经 Pascal MCP 校核后由 Blender 生成的三维剖视模型](example/hero.png)

![隔墙向西挪动 0.5 米前后的次卧与卫生间面积零和博弈](example/change.png)

> 设计一套总面积52平方米的一居室，客餐厅朝南，主卧至少18平方米。

| [52 ㎡ · 一居](examples/52m2-1br/) | [88 ㎡ · 两居](examples/88m2-2br/) | [112 ㎡ · 三居](examples/112m2-3br/) |
| :---: | :---: | :---: |
| ![一居室，左侧卫生间，右侧主卧](examples/52m2-1br/overview.jpg) | ![两居室，卫生间在两卧室之间](examples/88m2-2br/overview.jpg) | ![三居室，西侧增加一间卧室](examples/112m2-3br/overview.jpg) |
| 主卧 16 → 18 ㎡ | 次卧 12 → 14 ㎡ | 次卧 12 → 14 ㎡ |
| [看视频](https://zzgtylor.github.io/one-sentence-house/examples/52m2-1br/house.mp4) · [模型](examples/52m2-1br/house.blend) · [核对面积](examples/52m2-1br/after.json) | [看视频](https://zzgtylor.github.io/one-sentence-house/examples/88m2-2br/house.mp4) · [模型](examples/88m2-2br/house.blend) · [核对面积](examples/88m2-2br/after.json) | [看视频](https://zzgtylor.github.io/one-sentence-house/examples/112m2-3br/house.mp4) · [模型](examples/112m2-3br/house.blend) · [核对面积](examples/112m2-3br/after.json) |

三个新样例用本地 Ollama 和本地 Pascal MCP 运行，Blender 使用 `HOUSE_SIZE=75 HOUSE_SAMPLES=3`。原版 [80 ㎡ 两居室](example/) 使用 Pascal Max 云端 MCP，保留了去除账户信息的场景、[原片](https://zzgtylor.github.io/one-sentence-house/example/house.mp4)以及完整工程拆解博客 [**《一句话生成房子，AI 把隔墙往西挪了半米》**](ARTICLE.md)。

## 能生成什么

| 户型 | 总面积，取整数 | 可调整的房间 | 房间面积下限，步长 0.5 ㎡ |
| --- | ---: | --- | --- |
| 一居 | 44–64 ㎡ | 主卧 | 12 ㎡ 至总面积的一半减 7 ㎡ |
| 两居 | 68–96 ㎡ | 次卧 | 12–15 ㎡ |
| 三居 | 90–128 ㎡ | 次卧 | 12–15 ㎡ |

三类共 89 种面积与户型组合。采用单层矩形平面，南向客餐厨、单卫，进深固定为 8 米，东西面宽等于总面积除以 8。90–96 ㎡ 可以选择两居或三居。面积按墙体中线计算，净面积会更小。项目用于概念演示，未审查结构、采光、消防和施工条件。

北侧房间进深 4 米。卫生间初始 10 ㎡，最小保留 7 ㎡。初稿已达到下限时不移墙，否则将差额除以 4，得到隔墙向西移动的米数。没有指定下限时，默认给目标卧室增加 2 ㎡。一居的主卧初始面积为总面积的一半减 10 ㎡，两居和三居的次卧初始均为 12 ㎡。

## 先跑通一个样例

测试环境为 macOS、Python 3.12、Node.js 26.15、Blender 5.3 和带 libx264 的 FFmpeg。安装依赖时，npm 会下载锁定的 Pascal 官方 CLI。脚本通过标准输入输出连接其中的 MCP 服务。

```bash
git clone https://github.com/zzgtylor/one-sentence-house.git
cd one-sentence-house
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm ci --ignore-scripts
python house.py --fixture --out out/sample
```

打开 `out/sample/house.mp4` 查看成片。只要户型和回读结果时，在命令末尾加 `--plan-only`。这个选项跳过 Blender 和 FFmpeg。`--fixture` 使用示例参数，仍会启动真实的本地 Pascal MCP。每次运行使用新的输出目录，遇到已有目录时程序会停止。

## 换一个面积或户型

准备好依赖后，下列命令可直接运行。参数模式跳过语言模型，仍使用本地 Pascal MCP 完成建模和回读。

```bash
python house.py --bedrooms 1 --area 52 --minimum 18 --out out/one
python house.py --bedrooms 2 --area 88 --minimum 14 --out out/two
python house.py --bedrooms 3 --area 112 --minimum 14 --out out/three
```

`--minimum` 可省略。只验证户型可加 `--plan-only`。例如，比较同样 92 ㎡ 分成两居或三居的区别。

```bash
python house.py --bedrooms 2 --area 92 --out out/92-two --plan-only
python house.py --bedrooms 3 --area 92 --out out/92-three --plan-only
```

## 用一句中文描述需求

在本机启动 Ollama 并准备支持结构化输出的模型。自然语言、参数模式和 `--fixture` 三选一。

```bash
ollama pull qwen3:0.6b
python house.py --model qwen3:0.6b --out out/studio '设计一套总面积52平方米的一居室，客餐厅朝南，主卧至少18平方米。'
python house.py --model qwen3:0.6b --out out/family '设计一套总面积112平方米的三居室，客餐厅朝南，次卧至少14平方米。'
```

[中文解析](prompts.py)对模型输出与原文中的面积、居室数量及常见尺寸表达进行交叉检查。原来的“东西宽10米、南北深8米的两居室”写法仍可用。模型有可能漏读需求或与原文不一致，建议核对输出的 `brief.json`。示例机使用 Qwen3 0.6B 本地 Q8 版本，别名为 `desk-qwen:latest`。未列出的自由布局、多卫、多层和其他朝向不在支持范围内。

[户型生成器](layouts.py)复用 [80 ㎡ 示例](layout.json)的墙和门窗规格。程序在新地块上先居中放置建筑，再按楼层局部坐标建墙。改变面积时，门窗和固定隔墙的位置会随面宽计算。自动调整时只移动目标卧室与卫生间之间的隔墙。

## 连接 Pascal 云端

默认运行只写本地。若需新建私有云端项目，请先阅读 [Pascal 的接入说明](https://editor.pascal.app/docs/developers/mcp)。云端调用可能计入套餐用量。程序从环境变量读取密钥，每次使用新的输出目录都会新建一个项目。请勿把密钥写进仓库。

```bash
python -c 'import getpass, os, sys; os.environ["PASCAL_API_KEY"] = getpass.getpass("Pascal API key: "); os.execv(sys.executable, [sys.executable, "house.py", "--hosted", "--out", "out/cloud"])'
```

打开输出目录中 `project.json` 的 `editorUrl`。如果建模中途失败，先检查已有的私有项目。保留 `project.json` 供自己排查。本地模式另有 `.pascal` 数据库。公开示例时请排除私有项目链接和账户信息。

## 核对每个阶段

| 文件 | 可以核对的内容 |
| --- | --- |
| [brief.json](example/brief.json) | 模型提取的尺寸、卧室数量、朝向和次卧下限 |
| [before.json](example/before.json) 和 [after.json](example/after.json) | 初稿和改稿的房间、墙体、门窗及面积 |
| [initial.json](example/initial.json) 和 [scene.json](example/scene.json) | Pascal 两次返回的场景节点 |
| [checks.json](example/checks.json) 和 [receipt.json](example/receipt.json) | Pascal 检查结果、工具调用顺序、保存版本和回读结果 |
| [house.blend](example/house.blend) | Blender 依据核对后的几何搭建的展示模型。启用集合 03 可恢复墙体上部 |
| [film.py](film.py) 和 [score.m4a](score.m4a) | 根据两份户型计算动画帧，并在最后合入配乐 |

程序在重载后用目标房间的多边形计算面积，独立核对一居的 `minMain` 或其他户型的 `minSecond` 下限。新回执的 `focus` 指明房间，`after` 记录实测值，`totalArea` 记录各空间面积总和。长度和面积的绝对容差分别为 0.000001 米和 0.00001 平方米。程序还会核对矩形每段边界、墙及门窗，拒绝缺失或重复的房间，以及和动画不符的开门方向。公开的云端示例保留了当时人工续跑的 `recovery` 说明，正常运行不会自动写入这条备注。

Blender 在保存和出图前检查卧室、卫生间、客餐厨的主要家具与墙面、门扇及其他家具之间的空间，并检查室内门前 70 厘米的通道。按朝房间内侧的墙面起算，门扇宽度取门洞的标称宽度，预留覆盖 90° 开门轨迹的方形区域及 5 厘米间距。家具用各部件的轴对齐包围盒近似，可能保守地报出冲突。检查不覆盖全部装饰物、同一组件内部或五金安装细节。`--plan-only` 跳过 Blender，因此也跳过家具检查。

在 Mac 以外的系统上，用 `BLENDER` 指定 Blender 可执行文件，用 `FILM_FONT` 指向支持简体中文的字体文件，并确保 Pillow 能找到 DejaVu Sans。可用 `HOUSE_SIZE=50 HOUSE_SAMPLES=2` 降低试渲染成本。

## 验证

```bash
python -m pip install pytest pytest-cov
PASCAL_TEST=1 python -m pytest -xvs --cov=house --cov=layouts --cov=prompts --cov=film
blender -b -t 2 --python-exit-code 1 -P tests/blender_check.py -- example examples/*br
ffmpeg -v error -xerror -i example/house.mp4 -f null -
```

下面的测试可分别开启。第一项从原始 80 ㎡ 模板出发，跑七档真实 MCP 和 Blender。第二项把 89 种组合按默认目标全部送入 Blender，验证家具和取景，并对每套模型故意制造碰撞。第三项通过本机 Ollama 测试真实中文输入。最后一条只在内存中搭建一份已有户型，跳过渲染。

```bash
HOUSE_MATRIX=1 python -m pytest -xvs tests/test_matrix.py -k original
HOUSE_SWEEP=1 python -m pytest -xvs tests/test_matrix.py -k every_size
HOUSE_OLLAMA=qwen3:0.6b python -m pytest -xvs tests/test_prompts.py
blender -b -t 2 --python-exit-code 1 -P render.py -- example --check-only
```

在 macOS 上，若找不到 `blender`，可使用 `/Applications/Blender.app/Contents/MacOS/Blender`。集成测试在临时目录建模，不读取云端凭据。

代码与文档采用 [MIT](LICENSE) 许可。展示模型由本仓库脚本生成，配乐使用 OpenAI Sound 生成。Pascal、Blender、Ollama、字体和各项依赖遵循各自的许可。

## 作者与联系

- **作者**：Zeng Zigao ([github.com/zzgtylor](https://github.com/zzgtylor))
- **X**：[@ZzgTylor](https://x.com/ZzgTylor)
- **邮箱**：[fiee973939@gmail.com](mailto:fiee973939@gmail.com)
- **电话 / WhatsApp**：[+1 (448) 442-6128](https://wa.me/14484426128)
