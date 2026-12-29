# 半米之间 · One Sentence House

给 AI 一句中文需求，让 Pascal MCP 画出两居室，计算隔墙需要移动的距离，再用 Blender 和 FFmpeg 做成 44 秒的短片。

> 设计一套东西宽10米、南北深8米的两居室，客餐厅朝南，次卧至少14平方米。

[看演示视频](https://github.com/zzgtylor/one-sentence-house/raw/refs/heads/main/example/house.mp4)  ·  [读搭建手记](ARTICLE.md)  ·  [下载 Blender 场景](example/house.blend)  ·  [下载 Pascal 场景](example/export.json)

![俯瞰整套两居室，主卧、卫生间与次卧在北侧，客餐厨在南侧](example/hero.png)

演示使用 Pascal Max 云端 MCP。仓库提供去除账户信息的场景副本，复跑时默认使用本地 MCP。

初稿的次卧只有 12 ㎡。程序读回房间边界，把卫生间和次卧共用的 4 米长隔墙向西移 0.5 米。次卧变为 14 ㎡，卫生间从 10 ㎡减到 8 ㎡。墙体中线围成的总面积仍是 80 ㎡。

![同一个户型的两次读数](example/change.png)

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

## 换一句话试试

启动本地 Ollama，准备一个支持[结构化输出](https://docs.ollama.com/capabilities/structured-outputs)的模型。以下命令把次卧目标改成 13 ㎡。

```bash
ollama pull qwen3:0.6b
python house.py --model qwen3:0.6b --out out/second-13 \
  '设计一套东西宽10米、南北深8米的两居室，客餐厅朝南，次卧至少13平方米。'
```

查看 `brief.json` 核对模型提取的数字。再看 `receipt.json`，这次隔墙应移动 0.25 米。演示机使用 Qwen3 0.6B 的本地 Q8 版本，模型别名为 `desk-qwen:latest`。其他模型提取的数值可能不同。

当前示例支持一套宽 10 米、深 8 米、客餐厅朝南的两居室。次卧下限可取 12 到 15 ㎡，步长 0.5 ㎡。模板、家具和镜头围绕这套户型设计。其他要求不会自动变成新户型，语言模型也可能漏读条件。面积按墙中线计算，不能当作净使用面积。成果用于概念演示，未做结构、消防和施工审查。

## 连接 Pascal 云端

默认运行只写本地。若需新建私有云端项目，请先阅读 [Pascal 的接入说明](https://editor.pascal.app/docs/developers/mcp)。云端调用可能计入套餐用量。程序从环境变量读取密钥，每次使用新的输出目录都会新建一个项目。请勿把密钥写进仓库。

```bash
python -c 'import getpass, os, sys; os.environ["PASCAL_API_KEY"] = getpass.getpass("Pascal API key: "); os.execv(sys.executable, [sys.executable, "house.py", "--hosted", "--out", "out/cloud"])'
```

打开输出目录中 `project.json` 的 `editorUrl`。如果建模中途失败，先检查已有的私有项目。保留 `project.json` 和 `.pascal` 数据库供自己排查。公开示例时请排除私有项目链接和账户信息。

## 核对每个阶段

| 文件 | 可以核对的内容 |
| --- | --- |
| [brief.json](example/brief.json) | 模型提取的尺寸、卧室数量、朝向和次卧下限 |
| [before.json](example/before.json) 和 [after.json](example/after.json) | 初稿和改稿的房间、墙体、门窗及面积 |
| [initial.json](example/initial.json) 和 [scene.json](example/scene.json) | Pascal 两次返回的场景节点 |
| [checks.json](example/checks.json) 和 [receipt.json](example/receipt.json) | Pascal 检查结果、工具调用顺序、保存版本和回读结果 |
| [house.blend](example/house.blend) | Blender 依据核对后的几何搭建的展示模型。启用集合 03 可恢复墙体上部 |
| [film.py](film.py) 和 [score.m4a](score.m4a) | 根据两份户型计算动画帧，并在最后合入配乐 |

程序在重载后用次卧多边形计算面积，独立核对 `brief.minSecond` 下限。`receipt.after` 记录实测值。长度和面积的绝对容差分别为 0.000001 米和 0.00001 平方米。程序还会核对矩形每段边界、墙及门窗，拒绝缺失或重复的房间，以及和动画不符的开门方向。公开的云端示例保留了当时人工续跑的 `recovery` 说明，正常运行不会自动写入这条备注。

Blender 在保存和出图前检查卫生间、次卧的主要家具与墙面、门扇及其他家具之间的空间。按朝房间内侧的墙面起算，门扇宽度取门洞的标称宽度，预留覆盖 90° 开门轨迹的方形区域及 5 厘米间距。家具用各部件的轴对齐包围盒近似，可能保守地报出冲突。检查不覆盖全部装饰物、同一组件内部或五金安装细节。`--plan-only` 跳过 Blender，因此也跳过家具检查。

在 Mac 以外的系统上，用 `BLENDER` 指定 Blender 可执行文件，用 `FILM_FONT` 指向支持简体中文的字体文件，并确保 Pillow 能找到 DejaVu Sans。可用 `HOUSE_SIZE=50 HOUSE_SAMPLES=2` 降低试渲染成本。

## 验证

```bash
python -m pip install pytest pytest-cov
PASCAL_TEST=1 python -m pytest -xvs --cov=house --cov=film
blender -b -t 2 --python-exit-code 1 -P tests/blender_check.py -- example
ffmpeg -v error -xerror -i example/house.mp4 -f null -
```

如需覆盖七档次卧面积，运行下面的集成测试。它跳过语言模型，依次启动本地 Pascal MCP，保存并读回每套方案，再用 Blender 在内存中建模。每套方案还要分别移动九个部件，确认程序能拒绝故意制造的碰撞。单独检查一份现有户型时，可使用第二条命令。

```bash
HOUSE_MATRIX=1 python -m pytest -xvs tests/test_matrix.py
blender -b -t 2 --python-exit-code 1 -P render.py -- example --check-only
```

在 macOS 上，若找不到 `blender`，可使用 `/Applications/Blender.app/Contents/MacOS/Blender`。集成测试在临时目录建模，不读取云端凭据。

代码与文档采用 [MIT](LICENSE) 许可。展示模型由本仓库脚本生成，配乐使用 OpenAI Sound 生成。Pascal、Blender、Ollama、字体和各项依赖遵循各自的许可。
