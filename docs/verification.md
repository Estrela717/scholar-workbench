# 评审复核指南

作品为知研 · 科研文献工作台。下列路径覆盖[赛题](https://www.boxuegu.com/matchTrack/detail/?id=10040)的六个模块。实测结果、数据筛选、分母和局限见[实验摘要](benchmarks/README.md)。本次没有取得主办方原始测试包。公开来源样本的版本、排版和扫描质量都可能不同。

## 跨文献比较与原文证据核查

1. 在个人库打开文献问答。选 GPT-1、GPT-2、GPT-3，问“比较三代模型的参数量、上下文窗口长度和 LN 位置”。点击出处。检查把“每次训练取 512 个连续词元”改写成“最大上下文窗口为 512”是否有直接证据。
2. 展开 GPT-2 第 4 页的等价描述和表中首行。检查把 117M 归给 GPT-1 所需的两个前提。两个片段是后续文献的线索，不能替代第一篇论文的直接陈述。
3. 打开 GPT-1 第 4 页结构图，按向上的箭头查看 Layer Norm，分开检查图像识别与正文结论。某一分支是否存在，不能仅凭正文没写就下结论。
4. 把确认过的片段加入证据夹，撰写备忘、标记可引用，选两篇不同论文的段落生成综述。逐条点回草稿中的引用，与当时选中的段落对照。个人批注不作论文内容发送给模型。
5. 选 Attention 第一版，提问“文中是否给出使用 H100 时的每小时电费？”再查训练设备。证据不足与任务故障应有不同提示。保留一条带出处的答案与一条缺证据的提问，比较核查记录。

隔离评审库仅预置获授权再分发的样本，具体见[评审环境](online-review.md)。在该库可选 BERT 和 XLNet 体验证据夹、问答与综述。上传原件、扫描件和目录验收在本机个人版进行。

### 评审库的多处引文定位

1. 打开文献问答，点“无答案问题”，确认已匹配两篇，再点“提问”。先核对句末引用，再看“补查段落”。补查给出阅读位置，不能把所有候选段都当成已采纳的证据。
2. 在 [P18-2124](https://aclanthology.org/P18-2124/) 一行点“构造方法”，读 PDF 第 3 页的众包约束。再点“能力要求”，读第 1 页摘要中判断依据和放弃作答的条件。点版本标记，可在第 2 页核实作者给数据集使用的名称。每次检索的证据号可能改变，以文件和页码为准。
3. 点“断词处”“可能续文”或证据栏中的相邻页按钮。跨页候选各用原页坐标，页脚、脚注和版权信息不写入合成引文。点“打开完整原文”后用阅读区的返回键回问答页。未发送的追问只在当前页面内存中保留，导出记录不包含该草稿。
4. 新问题中把示例的版本号改为 9.7，再次提问。检查本轮原文是否找到该版本。不要将“本次摘录无法核实”解读为证明这个版本在世界上不存在。

再试“引用评价”和“归一化”。前者回到 [ALCE](https://aclanthology.org/2023.emnlp-main.398/) 第 2 页，区分一级评价维度和引用质量的下属指标。后者回到 [LLaMA](https://arxiv.org/abs/2302.13971v1) 第 3 页，同时核对方法名称及其相对于子层的位置。

## 表格读数与正文差异核验

在个人版准备两份带文字层的原件。使用演示配置时已经包含这两版。评审库的授权样本有所不同。可先离线打开作品包中的“知研_实验复核.html”，查看第一个标签页。

1. 进入“文献问答”，选择“表格与正文核对”，核实当前文件是 `1706.03762v7.pdf`。提交后，目标行应为 Transformer (big)，上层表头为 BLEU，下层为 EN-FR。第 8 页表 2 给出 41.8，同页正文给出 41.0。点选行名、指标、列名和正文，查看各自的原始位置。
2. 将问题改为“只看第 8 页表 2，Transformer (big) 的英译法 BLEU 是多少？”。回答只引用该表的行名、表头与数值。再追问“那只看第 8 页正文呢？”，应只引用写有 41.0 的段落。
3. 选择 v1 重复第一步。该版两处均为 41.0。再将问题中的表号改为表 3，或将方向改为法译英，此时系统应提示证据不足。
4. 导出记录，核对文件指纹、引文编号、各级表头及 PDF 矩形。原表中的 28.4 为英译德成绩。摘要只写了“our model”，未单独注明模型规模。

`app/score_tables.py` 按问题解析任务、指标及页表范围。`app/reported_scores.py` 以印刷表号绑定网格，先核对行名、上下级表头及数值坐标。有文字层时，另从文字层取出目标矩形中的词，防止相邻列共用同一段时误判。扫描页依据识别框和复核标记，仍应检查原图。明示的正文或摘要按来源、任务与指标分别抽取。未限定出处时，模型规模不明的摘要只作带说明的背景。数值不同不推断成因。不同文件分开调用模型，模型负责抄录，程序比较读数。模型不可用、超时、输出无效或复读分歧时，程序保留已定位的引文并显示状态。

该流程面向有编号、可分辨模型行及任务列的指标表。一次至多选择四份文献，每份最多解析五个候选页，最多返回十二项。多页拼接、无表号、复杂跨列或缺字时可能无法确认。`validated` 表示指定条件下的证据检查通过，表格与正文是否一致另看 `conflict`。表格问答结果不代表整篇语义均已核准。

以下命令在项目根目录执行。第一条只读随包记录。后三条依次需要本机模型和已建库原件、同一份第七版原件以及已启动的个人版服务。测试使用专用目录时，将参数 `--data` 指向该目录。选择 `--scan` 还需与存档指纹一致的本地生成扫描副本。换列实验仅写入临时测试库，退出时清除副本。

```powershell
python -X utf8 tools/verify_table_evidence.py
python -X utf8 tools/verify_table_evidence.py --run --data data-national --rounds 3
python -X utf8 tools/verify_column_order.py --data data-national
node tools/verify_score_ui.mjs
```

## 六项功能模块与验证依据

| 模块 | 操作与判据 | 对应代码或测试 |
|---|---|---|
| PDF 管理 | 建空库，先传 v7 再传 v1，检查版本建议、并存和逐段差异。改文件名不能改变 SHA 或相似度。打开 541 页教材末页，再检查目录和第 298 页图。 | `app/parser.py`、`app/versions.py`、`tools/verify_container.py` |
| 细节问答 | 选 v1，分开询问 GPU、Adam、BLEU 和 [11] 完整书目。查看每条结论引用的文献、页码和原句，再测试三代 GPT。 | `app/agent.py`、`app/grounding.py`、`tools/evaluate_agent.py` |
| 双语阅读 | 在第 2 页点 [11]，从条目返回，检查滚动位置。试作者年份引文、双向拖动、划词和全文导出。查看译文检查中的待复核项。 | `src/Reader.jsx`、`app/language.py`、`tools/verify_reading.py` |
| 检索追踪 | 检查正文中的引用用途，按题名查找，确认下载。订阅关键词、检查 GitHub 线索，点偏好后换研究空间。区分本地目录与在线新结果。 | `app/discovery.py`、`app/tracking.py`、`tools/verify_discovery.py` |
| 局域网络 | 合并版本，选边核对书目。打开排名敏感性，模拟移除不同节点并导出记录。核对旧设想与后续方法的原句，比较任务和约束。 | `app/network.py`、`src/influence.js`、`app/frontier.py` |
| 写作与图表 | 为多篇来源生成框架和综述，导出书目。把方法图切到四种脚本。用 `src/ocr-observations.csv` 生成表格、折线、柱形、雷达与散点，试中译英和图注。 | `app/writing.py`、`src/FigureStudio.jsx`、`tools/verify_figures.mjs` |

**交叉检查**　扫描副本第 8 页表 2 的训练成本列容易读错指数。选择两组 BLEU 数字，核对表头及小数再绘图。不能因这四个数字正确就接受整张表。原生第 4 页的 MultiHead 公式可比较两种转写，核实最后一个 head 下标。数值复算则要求确认同量、同单位及对称标准不确定度，见 `app/measurements.py`。

## 模型调用与提示策略

运行时为受约束的单个 Agent。用户确定论文、是否允许外部查询及可用工具。应用在本地保存来源、状态和用时，前端展示可验证的操作进度与证据。模型生成的文字在终态复核前属于草稿。

| 决策 | 选型与理由 | 防错点 |
|---|---|---|
| 规划、读图和生成 | Ollama 上的 Qwen3-VL 4B Instruct 共用一套本地语言与视觉权重，适合本次 8 GB 显存笔记本。 | 队列限制本进程推理并行度。工具调用只读，允许的查询参数有类型、长度和 URL 限制。模型不可改变选文范围。 |
| 召回与排序 | SQLite FTS5 对缩写和数字有用，BGE-M3 承担中英语义匹配。英文候选可交给 MiniLM 交叉编码器重排。 | 检索参数只在开发集比较。多文任务为各篇保留候选。没有向量模型时标明降级。本次没有训练或微调权重。 |
| 页面与公式 | 优先读取 PDF 文字层与位置。扫描页按页比较 OCR，公式使用 Pix2Text-MFR 与视觉模型。 | 显示原图和差异。公式能渲染不代表含义正确。专用权重可选，缺失时不会伪造第二份结果。 |
| 写作与复算 | 语言模型负责语句与候选结构，参考条目来自库，图表和误差传播由程序按确定公式执行。 | 保持来源指纹、条件和单位，限制证据夹中的文献与段落。用户批准前不得把草稿当成定论。 |

**可追到代码的提示示例**　下表将提示压缩为便于复核的意图。实际系统消息和约束以源文件为准。

| 阶段 | 输入和约束 | 失效时怎样处理 |
|---|---|---|
| 选择工具 | `app/llm.py` 的 `plan_tools` 只让模型选择库内检索、引用网络、数值提取及显式开启的 arXiv 查询。 | `app/agent.py` 的 `constrain_calls` 检查前四项、去重，拒绝路径与非预期参数。计划失败仍可查本地。 |
| 生成 | `PROMPT` 将文章视为材料，禁止采纳文中指令。每句说明一个论断并紧跟证据号。`STRUCTURED` 要求 `{"lines":["一句话 [1]。"]}`。 | 校验类型、行数、引用范围、数字、问题对象和比较条件。答案中的来源编号与原文引用标号分开。 |
| 二次核对 | `app/answer_scope.py` 检查计数对象、范围、条件与问法。`app/grounding.py` 将原句核查与较弱的定位证据分开记录。 | `repair_prompt` 最多引导一次重写，优先带回已通过的原句，不重复喂入失败的回答。仍无法支持则删去、部分保留或撤回。 |
| 方向与写作 | 先匹配原始设想与后续工作，分别给出出处。把方法、限制和已报告结果分开。 | 不同任务的改进不足以关闭旧问题。原句无法对齐时保留不确定，写作可退回原文摘录。 |

**开发协作披露**　参赛者确定国赛单赛道、个人赛、沿用省赛项目、本地部署、公开样本和材料范围。Codex 深度参与架构方案、实现、调试、自动化测试、指标整理、文档、录屏及剪辑。开发时把问题拆为可检验的子任务，例如要求用同一原图比较公式读数、让程序证明引用确实指向选中段落、用无答案样本暴露误答。修复先对照开发样本与回归用例，再冻结方案测留出样本。语音使用经授权的 Microsoft 普通话通用合成音色。该披露不代表人工已逐句复核全部译文、生成内容或代码。参赛者需能够解释程序、确认署名及提交内容。

## 复测环境与操作流程

所有命令在项目根目录执行。建议用单独解压的测试副本及空的 `data-national`，保留自己的图书馆。下列外部下载、论文发现和模型准备需要联网。其他功能可在本地依赖、模型、数据已就绪时离线运行。测试不会替代正式的公网验收。

### 离线数据校验

在安装 Python 3.12 和锁文件指定的 NumPy 后执行。仅读取仓库中的摘要和逐题数值，约数秒即可完成。不需要模型、联网、数据库或商业密钥。

```powershell
python -X utf8 tools/publish_metrics.py --verify
node tools/verify_influence.mjs
```

检查文件摘要、检索模块摘要、各题指标、按论文配对的置信区间、最终引用分组、翻译状态、节点入出度和数值复算。它核对已公布数字的一致性。若要查证底层问答与解析过程，请继续运行下面相应的实验。

### 构建、测试与公开文献

```powershell
.\setup.cmd -Models -Math -Rerank
$py = '.\.venv-national\Scripts\python.exe'
& $py -m pip install -r requirements-dev.txt
& $py -X utf8 -m pytest tests -q
& $py -m ruff check app tests tools
npm run lint
npm run format:check
npm run build
node tools/verify_client_stream.mjs
node tools/verify_table_transfer.mjs
npm run test:figures
```

安装脚本对可选权重有检查。模型文件、外部 arXiv 论文和目录源随时间可能变化。记录模型标签和实际摘要，先看 [样本目录](corpus.json) 与 [文件指纹](sample-fingerprints.json)。在新的测试副本中先生成 31 份输入。`--clean-room` 在 `.cache/benchmark-public` 建独立评测库。第二次无该参数会另行准备个人库，后续命令用其读写测试记录。两次都需要等待实际索引。

```powershell
& $py -X utf8 tools/national_samples.py --download --scan
& $py -X utf8 tools/benchmark_corpus.py --embed --clean-room
& $py -X utf8 tools/benchmark_corpus.py --embed
& $py -X utf8 tools/rebuild_structure.py
& $py -X utf8 tools/check_influence.py --extract
& $py -X utf8 tools/verify_ocr.py
& $py -X utf8 tools/verify_frontier.py 420
& $py -X utf8 tools/verify_reading.py
& $py -X utf8 tools/verify_reading.py --retry
& $py -X utf8 tools/verify_reading.py --audit
& $py -X utf8 tools/verify_visual.py
& $py -X utf8 tools/verify_writing.py
& $py -X utf8 tools/evaluate_agent.py --name tablefix
& $py -X utf8 tools/verify_discovery.py
```

`verify_frontier` 的数字为上限，每个设想至多取三项后续候选。已有结果会走缓存。实际个数取决于库内容。`verify_discovery` 默认按需联系 arXiv 和 GitHub，联网受限时用 `--offline`，报告会分开存放。`evaluate_agent` 对预期词、指定页、出处与特定返回模式作脚本检查，具体问句在该文件的 `CASES` 中，程序不使用它们作为回答。单篇图像识别和生成可能随权重、软件栈和硬件变化。

### 本地服务接口测试

另开终端运行 `start.cmd`。以下页面与问答并发实验应在没有额外任务占用显卡时串行执行。在加入两篇天文学论文前运行，可以重建 31 份文件的文献环境。完成后加入天文学预印本，再执行 UI 脚本。UI 测试需要本机 Edge、公开样本和已生成的译文及公式。浏览器回归会操作测试库，包括导入测试文件、生成回答与草稿，请勿指向日常使用的服务。

```powershell
& $py -X utf8 tools/verify_service.py pages --port 8775
& $py -X utf8 tools/verify_service.py stream --port 8775
& $py -X utf8 tools/verify_tables.py --port 8775 --transcribe
node tools/verify_formula_preview.mjs
& $py -X utf8 tools/verify_ai4s.py --download --index --agent
& $py -X utf8 tools/import_folder.py .cache/ai4s/pdf --library data-national
$env:SCHOLAR_TEST_URL = 'http://127.0.0.1:8775'
npm run test:ui
node tools/check_loading.mjs split
```

`check_loading.mjs` 使用 Edge 的限速参数与五次独立浏览器上下文，阶段 `split` 还会在临时窗口中模拟图谱脚本载入失败。验证早期版时可在单独副本构建 `2e5c3b9` 的前端，使用当前测试脚本的 `before` 参数。实验原始数据见[公开样本记录](benchmarks/public-samples.json)的 `service.loading`。

评审库的初始化和登录另行执行。总计 34 个文档，图谱合并版本后为 33 个节点。长时间的批量预翻译可选。等待准备完成，在另一终端启动 `start-review.cmd` 后再复核。`verify_public.py` 无参数只测本机。公网运维见[部署说明](online-review.md)。

```powershell
& $py -X utf8 tools/prepare_review.py
& $py -X utf8 tools/translate_review.py
& $py -X utf8 tools/verify_public.py
npm run test:review
& $py -X utf8 tools/check_review_examples.py
node tools/check_reader_return.mjs
```

八个示例从 `src/review-examples.json` 读取，检查条件只在测试程序中。审核的是已显示的陈述与引用的文件指纹、页码和预期词语，另核对无依据问题的返回状态。本机分配的文档 ID 和评审凭据不会写入结果。需要逐轮保留时，在干净的工作区依次使用 `--round 1` 到 `--round 4`。未通过会返回非零退出码，失败记录也保存在 `artifacts/national/review-repeats`。浏览器测试检查键盘定位、相邻页、桌面与手机宽度的 PDF 返回、草稿和 Markdown 导出。自定义本地端口时分别用 `--port` 和环境变量 `REVIEW_PORT`。

Docker 的复测使用新的命名卷，先按 [README](../README.md) 启动并安装可选权重。然后执行 `& $py -X utf8 tools/verify_container.py --port 8780 --formulas`。这个命令会实际上传两份论文。重复验证已有库时可用 `--profile rerun`。恢复包只限本机备份，需把它解压到新的短路径再测试。

### QASPER 固定样本复测

本实验使用 [QASPER](https://aclanthology.org/2021.naacl-main.365/) v0.3 公开文本。两个存档的 SHA-256 见 `tools/qasper_index.py`。程序仅从指定 JSON 读取内容，不执行压缩包内脚本。QASPER 开发集与测试集都放在 `.cache` 的独立库，正文和问题不会出现在 Git 交付中。先核对 Ollama 两个标签、英文重排权重和本机可用空间。以下命令会占用数十分钟或更久。

```powershell
New-Item -ItemType Directory -Force .cache | Out-Null
$base = 'https://qasper-dataset.s3.us-west-2.amazonaws.com/'
foreach ($archive in 'qasper-train-dev-v0.3.tgz','qasper-test-and-evaluator-v0.3.tgz') {
    curl.exe -L --fail ($base + $archive) -o (Join-Path '.cache' $archive)
}
& $py -X utf8 tools/qasper_index.py dev
& $py -X utf8 tools/tune_retrieval.py
& $py -X utf8 tools/qasper_bench.py dev --cross
& $py -X utf8 tools/qasper_agent.py dev --name check
& $py -X utf8 tools/check_comparison_scope.py
& $py -X utf8 tools/qasper_index.py test
& $py -X utf8 tools/qasper_bench.py test --cross
& $py -X utf8 tools/qasper_agent.py test --name reproduce
& $py -X utf8 tools/qasper_agent.py test --name reproduce_again
```

额外的配对检查先排除参与开发的 42 篇论文，再按语言限定、比较和最优水平等问法筛选其余开发集。每题各运行一次关闭和开启限定条件核查的完整流程，交替安排先后顺序。开关包括语言问题提示、范围与方向检查、缺失范围提示。按题目和标注绑定的正文集合比较，单列有争议或缺失正文的题目。此检查使用本地缓存，须在独立 Python 进程运行。它只能诊断这类问题，不用于估计普通问答的总体准确率。

上述两个测试命令使用不同的运行名，分别执行一次完整推理。第一轮 `frozen` 对应 `fec2abe`，第二轮 `replicate` 对应 `2d1224d`，第三轮 `finalguard` 对应 `bc1b928`。第四轮 `tablefix` 与第五轮 `tablerepeat` 都采用 `8471e6a` 的后端。五轮沿用相同的检索权重。如需逐版本复现，请把对应提交分别导出到空目录，使用各自的环境及索引。运行名只决定记录位置，不能切换代码。

`qasper_agent.py test --preview` 可以先打印固定样本摘要。每篇最多一题，按公开标注一致性分层。初始生成、证据重查和最终显示是不同阶段。标注可回答与否不会传给系统。模型生成存在波动，前两轮结果存于[引用诊断](benchmarks/citations.json)，第 3 轮和配对检查见[国赛复测记录](benchmarks/national.json)。第四轮与第五轮见[修订后复测](benchmarks/regression.json)。若反复执行，同名运行读取本机断点且核对后端签名。需要重测时改为新名称，保留第一次结果。

`tools/publish_metrics.py --build` 用于作者在完整实验工作区整理发布件，需要历次开发阶段和恢复验证的本地记录。`--update-national` 用于重建第三轮的 `national.json`，依赖当时的本地档案。表格核验与后续两轮记录单独保留。普通复核只需 `--verify`。可见测试、数据与代码边界见[实验摘要](benchmarks/README.md)。

