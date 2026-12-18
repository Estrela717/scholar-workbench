# 国赛演示制作记录

成片使用真实工作台录屏。片头、模型说明、片尾由 film.html 排版。语音为获授权使用的 Microsoft 通用普通话合成音色，未模仿特定个人的声音。讲稿见 narration.json，数组中第一项用于读音，第二项用于字幕。演示经过裁切、等待过程剪辑和播放速度调整，实际耗时以技术报告为准。

视频文件、语音缓存、原始录屏、实验库与实际登录口令均不放入源码仓库。以下步骤用于复核制作过程，运行产品无需安装视频工具。

1. 准备含公开测试论文的个人库，构建并运行 8775 端口服务。先运行 tools/verify_reading.py、tools/verify_tables.py --transcribe，确保需要的公式、译文已生成。核对录制中所用论文及模型输出，模型版本或解析结果变化可能需要调整讲稿与录制断言。
2. 版本导入镜头使用独立空库，另在一个终端设置环境变量 SCHOLAR_DATA_DIR 指向新目录、SCHOLAR_RECOVER_JOBS 为 0，再启动 8797 端口的个人服务。切勿把评审库或日常使用的库用于反复模拟首次导入。
3. 使用带 libass 和 H.264 的 FFmpeg，命令不在 PATH 时设置 FFMPEG_EXE。安装 requirements-media.txt、Node 依赖、Edge 及 Playwright 的录屏组件。操作系统需有微软雅黑。默认程序只录本机地址。
4. 仅在对讲稿内容和语音服务授权均已确认的情况下运行 python tools/narrate_national.py。此命令把讲稿交给在线语音服务。也可以自行配音并按脚本格式提供音频、逐字时间和音频摘要。
5. 运行 node tools/record_national.mjs。原始界面底端的色块仅用于帧定位，在成片中裁掉。录屏与配音工具均接受指定章节名。录制断言依赖示例库和模型的实测结果，在另一台机器重新生成时先核查引用、页码和章节动作。
6. 运行 python tools/assemble_national.py --check 后检查各分镜。仅重新录制某个章节时，先对该章节单独编码，再用 --join 合成。
7. 运行 python tools/verify_film.py。它完整解码 MP4，对照章节起止、视频帧数和字幕，检查音量、长静音及各章配音与合成前音轨的一致性。结果写入 artifacts/national/film/verified.json。自动检查不能替代对读音、事实和画面的复核。
