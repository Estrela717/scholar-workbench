# 隔离评审环境

[赛道说明](https://www.boxuegu.com/matchTrack/detail/?id=10040)要求公网可访问、评审期间可用，有登录时要提供评审账号。以下为配置与验收说明。示例域名和本机地址仅用于解释，不应填入参赛表。

## 两个入口的区别

| 入口 | 使用的数据 | 操作范围 |
|---|---|---|
| 个人版 `start.cmd` | `data-national`，支持自行上传 PDF | 用于完整演示、批量导入、删除、全篇翻译和人工校对。保持在本机。 |
| 评审版 `start-review.cmd` | `data-review`，固定清单见 [review-catalog.json](review-catalog.json) | 登录后可体验阅读、对读、检索、图谱和写作。禁止改写共享 PDF、保存全局公式修订和启动全篇翻译。 |

评审库中 30 篇来自 ACL Anthology、4 份来自 arXiv，每项列出作者、出处、授权链接与文件指纹。采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 的原件保持不变，OCR、段落切分、译文和分析为派生内容。登录后可查看来源清单。个人库中的 541 页书、GPT 论文及自制扫描件没有复制到评审库。

## 在本机检查

先用 `setup.cmd -Models -Review -Math -Rerank` 准备样本。安装脚本生成本机随机口令。使用 `start-review.cmd` 启动。若想事先完成所有示例的段落处理，可先在后台服务关闭时运行如下命令，模型调用时间取决于电脑性能，已生成的内容会复用。

```powershell
.\.venv-national\Scripts\python.exe -X utf8 tools\translate_review.py
```

打开 [本机登录页](http://127.0.0.1:8776/review)，用 `reviewer` 与本地 `runtime/national-review.json` 中的口令登录。账号只供评审，口令不能放进源码、录屏、公开网盘和 PDF。若需更换，用 `tools/prepare_review.py --rotate` 重新生成，重启后才生效。

```powershell
.\.venv-national\Scripts\python.exe -X utf8 tools\verify_public.py
npm run test:review
```

首项检查未登录拦截、登录、退出、样本与来源数、向量数和禁用上传。第二项使用两个独立 Edge 会话，验证各自的研究记录及界面交互。浏览器内的研究空间用于减少不同体验者之间的数据干扰，共用账号仅适用于公开样本的短期演示。勿上传私人数据或机密内容。

## 配置固定 HTTPS 入口

1. 准备可保持联网、供电和模型可用的主机以及受控域名。将域名指向运行代理的地址。确认从外网能到达代理的 80 和 443 端口。公网入口只连接隔离评审服务，勿转发个人库、开发服务器或 Ollama 的端口。
2. 停止同一端口上先前启动的本地评审进程。将下例中的域名和 [Caddyfile 示例](../deploy/Caddyfile) 同时改为实际域名。`-ReviewHost` 只接收域名，不能包含协议、路径或端口。进程只信任来自本机代理的转发信息。示例假设 Caddy 与应用在同一台机器。

```powershell
.\start-online.ps1 -ReviewHost review.example.org
```

3. 在另一个终端启动已安装的 Caddy。按 [自动 HTTPS 文档](https://caddyserver.com/docs/automatic-https) 验证域名与证书要求。示例使用短的正刷新间隔来转发 NDJSON。不同代理也应保留 Host、HTTPS 协议与取消语义，参阅 [反向代理说明](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)。

```powershell
caddy validate --config deploy/Caddyfile --adapter caddyfile
caddy run --config deploy/Caddyfile --adapter caddyfile
```

4. 使用 `python tools/verify_public.py --host review.example.org` 检查 HTTPS 登录页和访问限制。该命令不会把本机口令发到远端。换一条外部网络，手动确认地址和证书再登录，验收原页加载、流式问答、引用回跳及退出后无法访问。确认应用、模型和代理重启后仍能使用同一网址。按实际情况设置主机的持久运行方式，评审期内检查日志与剩余磁盘空间。
5. 只有当实际公网入口在外网通过验收后，才能把以 `/review` 结尾的正式链接及评审专用口令填进官方指定的私密字段。若主机断网或休眠，访问会中断。

## 临时演示

`start-online.cmd` 默认不公开服务。仅在操作者明确需要临时公网展示、已安装 cloudflared 且已确认示例可公开时，才可选择 `start-online.ps1 -Temporary`。该命令另启一个只连示例库的进程。退出窗口后访问即中断。启动后用 `python tools/verify_public.py --temporary` 检查当前登录页。临时地址由服务分配，可能变化。[Cloudflare 的说明](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)未承诺持续可用性，正式评审应使用固定入口。
