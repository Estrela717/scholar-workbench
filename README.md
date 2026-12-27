# 知研 · 科研文献工作台

**2026 全国总决赛 · [AI 大模型创新应用挑战赛（个人赛）](https://www.boxuegu.com/matchTrack/detail/?id=10040) · A 组**

在《Attention Is All You Need》第七版中，表 2 给出的英译法 BLEU 是 41.8，同一页正文却写着 41.0。知研按论文版本、表头和模型行定位数值，保留两条独立引文。读者可以点击查看原页，选取核准的材料写综述或绘图。工作台还提供双语对读、跨篇问答、论文发现、引用图谱和测量差异复算。

**参赛者**　曲珈莹，云南大学人工智能专业，2025 级。个人作品。省赛版本获本届同赛道三等奖，源码曾在 GitHub 公开。国赛分支为 `national/2026-research-agent`。迭代范围见[版本说明](docs/publication-status.json)，参赛信息见[项目资料](docs/participant.json)。

[功能与复测](docs/verification.md) · [评审环境](docs/online-review.md) · [实验摘要](docs/benchmarks/README.md) · [表格核验记录](docs/benchmarks/table-evidence.json) · [修订后复测](docs/benchmarks/regression.json) · [视频制作记录](media/README.md)

**检索与引文评测**　在 QASPER 的 1,309 道英文题中，1,137 道在前八段检索结果中命中标注证据。另取固定的 120 题检查回答。修订后的两轮测试均有 51/80 道可回答题的最终引文命中标注，30/40 道无答案题明确拒答。两组指标均比第三轮少 1 题。两项实验使用的公开样本有重叠，引文命中仅反映证据重合。各轮复核口径见[引文命中与拒答实验](docs/benchmarks/README.md#国赛复测)。

## 运行环境与启动方式

已配置完成的 Windows 工作区直接运行 `start.cmd`，访问 [本机工作台](http://127.0.0.1:8775/)。默认无需商业 API 密钥。浏览器表格、原文、草稿及模型文件都在本机。关闭服务窗口会停止应用。在此仓库的其他分支或旧目录中运行可能打开不同版本。

### 从源码安装

在仓库根目录执行。Windows x64 使用 Python 3.12、Node.js 24 和 npm。安装 [Ollama](https://ollama.com/download) 后可使用本地模型。没有 Python 3.12 时，安装脚本会下载并核对固定版本的 Astral Python 存档，在项目内建立 `.venv-national`。推荐使用较短的解压路径。

```powershell
.\setup.cmd -Demo -Math -Rerank
.\start.cmd
```

默认脚本使用 npm 锁文件和 Python 确切版本安装依赖，构建网页，并尝试安装经过校验的英语 OCR 文件。首次准备需要网络、模型存储空间和索引时间。可按需组合以下开关。

| 选项 | 作用 |
|---|---|
| 不加参数 | 仅准备应用。可自行导入 PDF。 |
| `-Models` | 通过本机 Ollama 下载或复用 `qwen3-vl:4b-instruct` 和 `bge-m3:latest`。 |
| `-Demo` | 含模型和八份公开论文，覆盖 Attention 两版、BERT、GPT 三代和两篇天文学论文。 |
| `-Samples` | 30 份公开原件、一份自制扫描副本和两份天文学预印本。需要已启动的模型，首次建议同时使用 `-Models`。 |
| `-Math -Rerank` | 安装可选的公式识别和英文段落重排模型。默认从 Hugging Face 获取。访问受限时可追加 `-Mirror`，校验值相同。 |
| `-Review` | 独立准备 34 份 CC BY 4.0 样本及评审口令，需要本地嵌入模型。启动用 `start-review.cmd`。 |
| `-Full` | 一次准备以上完整功能、个人样本和隔离评审库。整篇翻译仍按需进行。 |
| `-SkipBuild` | 在已经有匹配前端构建时跳过 npm。 |
| `-Offline` | 限单独准备的 Windows 本机恢复包，源码仓库不含二进制安装文件。 |

有 PDF 目录时，可从界面选择文件夹，或用下列命令在独立的评测库中导入。文件顺序按名称和版本号整理，输入原件保持不变。仅做文本索引时加 `--text-only`。单个 PDF 当前上限为 256 MiB。

```powershell
.\.venv-national\Scripts\python.exe -X utf8 tools\import_folder.py .\pdf --library data-evaluation
$env:SCHOLAR_DATA_DIR = 'data-evaluation'
.\start.ps1 -Port 8782 -NoBrowser
```

该环境变量只影响当前终端。通过 [8782 端口](http://127.0.0.1:8782/) 核查新库。回到默认库时另开终端运行 `start.cmd`。勿将未知来源的测试材料放入评审示例库。未取得组委会原始测试包，本项目所报结果使用公开来源和本地生成的扫描副本。

### Docker 与开发模式

```sh
docker compose up --build -d --wait
docker compose exec -T scholar python tools/install_ocr.py
docker compose exec -T scholar python tools/install_math_ocr.py
docker compose exec -T scholar python tools/install_reranker.py
```

服务仅发布到 [127.0.0.1 的 8780 端口](http://127.0.0.1:8780/)。后三行按需执行，权重保存在运行卷中。文献卷初始为空，请上传自有 PDF。容器内通过 `host.docker.internal:11434` 连接宿主机模型，Linux 需确保容器网络可访问模型。不要将 Ollama 或个人库端口转发到公网。若基础镜像站点不可用，可通过 `NODE_IMAGE` 与 `PYTHON_IMAGE` 两个构建参数指定对应的官方镜像源。用 `docker compose stop` 保留数据停机。

本地前端开发时运行 `npm run dev`，Vite 将 `/api` 转发到 8775，可用 `SCHOLAR_DEV_API` 更改。后端也可运行 `python -m uvicorn app.main:app --host 127.0.0.1 --port 8775`。使用虚拟环境中的 Python，避免加载到其他项目的包。

## 评审操作与验证步骤

**表格与正文核对**　在已安装演示样本的个人版中打开“文献问答”，选择同名示例，确认只选中了 1706.03762v7.pdf。点击 41.8 核对表 2 的 BLEU、EN-FR 列与 Transformer (big) 行，再点击 41.0 核对同页正文。改选第一版并重复提问，两处均应为 41.0。范围切换、拒答与换列实验见[表格读数与正文差异核验](docs/verification.md#表格读数与正文差异核验)。


| 环节 | 可以实际检查什么 |
|---|---|
| 文献库 | 在新库先导入 Attention v7，再导入 v1。查看新版提示、正文差异和并存选择。扫描件与 541 页教材使用 `-Samples` 样本。 |
| 文献问答 | 选择 v1，询问“base 和 big 各用多少块 GPU、什么型号、训练多久？”点开第 7 页。再问 H100 每小时电费，检查证据不足时的处理。 |
| 跨文对读 | 选 GPT-1/2/3，比较训练序列、上下文窗口和参数量。注意区分直接报告和由后续论文推得的间接结论。 |
| 阅读与校对 | 在 v1 第 2 页点 [11] 后返回。全篇翻译后双向拖动，在译文检查里核对保留原文和待校订段落。第 4 页可比对两种公式转写，第 8 页可核对表 2 并绘图。 |
| 发现论文 | 从参考文献看正文用途，按题名查询、下载选定预印本，查看 GitHub 复现线索并给出反馈。离线可浏览样本目录。 |
| 引用图谱 | 检查合并版本后的图、入度与 PageRank。点边查看出处。用“排名敏感性”模拟移除其他文献，核查旧设想和后续证据。 |
| 证据夹与写作 | 在阅读或问答时收藏原句，复核后标为可引用。用选中的段落写综述，逐条点开草稿出处。还可从文献生成框架，将 CSV 转成图表和图注，导出脚本和参考文献。 |
| AI4S | 文献问答 → 数值复算 → 试算两篇论文中的哈勃常数。核对量、单位及误差含义后，改变相关系数，导出计算记录。 |

**本机评审库**使用 [独立登录入口](http://127.0.0.1:8776/review)。该库精选了可再分发的论文，可用 BERT、XLNet 两版和检索增强论文体验。只读示例库限制上传、删除和全局校对。评审账号为 `reviewer`，随机口令只写入本机 `runtime/national-review.json`。公网评审需要额外的固定 HTTPS 入口与持续运行的主机，见[部署说明](docs/online-review.md)。回环地址仅限本机。

## 技术架构

```text
React + Vite
├─ 文献库、版本对照、原页与段落双栏、KaTeX 校对
├─ 流式问答与证据卡、测量复算、局域引用图
└─ 写作工坊、Plotly、Mermaid、Graphviz WASM
                  │ HTTP / NDJSON
FastAPI ── app/run_api.py ── app/agent.py
├─ 受限工具规划 → 分篇检索 → 缺失补查 → 生成 → 证据复核与撤回
├─ PDF 解析进程、按需页面渲染、Tesseract / RapidOCR、公式专用 ONNX
├─ SQLite WAL / FTS5、BGE-M3、可选英文 Cross-Encoder
├─ 引用网络、前沿原句配对、可重算数值、参考条目组装
└─ Ollama 本地推理，按需连接 arXiv 和 GitHub 公共接口
```

- `app/agent.py`、`app/llm.py`、`app/run_api.py` 负责工具选择、作用范围、流式进度和取消。程序限制可调用工具，模型无法自行指定文件路径或执行脚本。
- `app/retrieval.py`、`app/rerank.py`、`app/grounding.py`、`app/crossread.py` 区分文献身份、原句和推论。中文及中英混合问题保留多语检索，英文段落可进行本机重排。
- `app/parser.py`、`app/reading.py`、`app/pdfworker.py`、`app/equations.py`、`app/math_ocr.py` 处理原始页面、位置与结构。机器转写与人工校对分开保存。
- `app/network.py`、`app/frontier.py`、`app/discovery.py`、`app/tracking.py` 负责引用拓扑、后续证据、推荐与追踪。追踪仅在服务运行并启用订阅时刷新。
- `app/writing.py`、`app/measurements.py` 与 `src/FigureStudio.jsx` 处理写作、数值比较和绘图。公式脚本和图片导出需要使用者核对。
- `tests/` 保存自动化测试，`tools/` 保存安装、采样与复核脚本，`docs/` 记录版本、来源和可发布的测试摘要。

## 配置、隐私与局限

[环境模板](.env.example)可以复制为 `.env`，进程环境变量优先。`OLLAMA_URL`、`LLM_MODEL`、`VISION_MODEL`、`EMBEDDING_MODEL` 控制推理端。`SCHOLAR_RENDER_WORKERS` 默认为 2，资源紧张时可以降低。更换向量模型后须重建索引。`requirements.lock.txt`、`requirements-rerank.txt`、`requirements-dev.txt`、`requirements-media.txt` 和 `package-lock.json` 分别记录运行、可选模型、开发、视频与前端依赖。

默认本地推理将文献保存在 `data-national`。按题名联网、订阅、仓库检查和主动启用外部搜索会发送相应的查询或标识符。配置 `LLM_BASE_URL` 后，启用的兼容服务可能收到用户问题和选定文本，请仅在数据授权范围内使用。模型、个人库、缓存、访问口令、日志及原论文均排除在版本库外。

向量检索可能漏掉关键证据。OCR 读错上标、模型误解否定关系、同名作者及不同实验口径均需人工核对。局域图谱只反映已导入的文献。发现代码仓库不等于成功复现实验，找到后续相关工作也不等于研究问题已经解决。

国赛版使用 Codex 深度辅助代码实现、回归测试、数据整理和报告撰写。应用运行时的推理模型、证据验证机制和制作视频用的合成配音分别记录。有关 AI 协作和提示策略的实例见[技术复核说明](docs/verification.md)。
