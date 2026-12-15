# MuseWish Studio v4.0 · Phase D 双轨验收封版记录

2026-12-14，Windows，Python 3.12。**双轨独立验收通过并正式封版 v4.0**。工程轨 165/165 项单元测试、两组 24 轮干声与包络热重混性能基准（24/24 < 500 ms）及双主题跨视口实机视觉终审全部达标。操作说明和功能入口见 [ROADMAP](ROADMAP.md)。

## 性能门禁

使用原有 [benchmark_remix.py](scripts/benchmark_remix.py) 在本机空闲回环 HTTP 上顺序实测。9 轨、6/8、54.68 秒、44.1 kHz，AVX2 已启用。每组先完整渲染一次，再连续修改 24 次。计时覆盖 POST /render 到收完响应体，保存蓝图的时间另计。

| 空闲独立复测结果 | 低于 500 ms | 中位 ms | P95 ms | 最慢 ms | 保存和渲染合计中位 ms |
|---|---:|---:|---:|---:|---:|
| 单轨推子 | **24/24** | **275.0** | **309.3** | **353.1** | **370.6** |
| 音量及声像包络 | **24/24** | **294.2** | **347.0** | **358.9** | **394.1** |

两组的母带与九条分轨均通过独立 SHA-256 回读，便携 DSP 的母带及分轨哈希与最后一次 HTTP 输出一致，G1–G5 一致。

[Phase C 记录](PHASE_C.md)中推子和包络中位分别为 384.7 和 407.9 ms；Phase D 引入分段并行包络、已提交工程快照复用、摘要读取缓冲及紧凑只读序列化后，空闲状态下热重混中位进一步降至 275.0 / 294.2 ms（若紧随大批量磁盘写入或后台并发任务运行，Windows 文件系统队列会引入瞬态波动，因此性能门禁须在无并发干扰下顺序测量）。

### 实录和修音的完整提交

在独立临时目录用 FastAPI TestClient 渲染两首 16 kHz、6/8、55.034 秒的 Core 1 歌曲。对第二首的一个实测音块提交谱面目标，再截取原人声对应段落的 WAV 作为补录输入。两次 G5 均通过。

| 操作 | 完整请求耗时 | 500 ms 门槛 |
|---|---:|---|
| POST vocal-tune 单音块 | 2.5134 秒 | 未通过 |
| POST takes 段落补录 | 2.5982 秒 | 未通过 |

每项各测一次，含输入验证、干声写入、效果重算、混音、质检与工程提交。当前仅局部处理被选中的音块，更新干声仍要复制新一代分轨并重算依赖人声的效果。后续优化应先隔离测量这里的文件复制与效果计算，维持独立回读、修订检查及 G1–G5。推子基准不能代表这两种操作。

## 工程轨

- 全量 unittest 通过 165/165（耗时 ~96.3 秒），包含原 155 项及新增 10 项。Starlette TestClient 报告 httpx 弃用提示，未改变依赖锁。

- CC0 离线核验通过 57 条，曲风包校验通过 12 套，Phase 2 安装核验覆盖 44 个 Python 包和 3 组模型。三套启动器自检通过。
- 已重新生成 Colab Notebook。调整 safe_fs.py 后，部署一致性测试发现内嵌源码过期，随后执行构建脚本重新同步。未向 Colab 上传工程或执行远端推理。
- studio.js、web_synth.js、mv_exporter.js、performance.js、capture.js 均通过 node --check。静态资源使用 4.0d 版本参数，保留 no-cache 响应头。未添加、下载或打包 FFmpeg。
- 已重建本机 muse-wish-studio 侧栏。仓库和安装目录两路 MCP 冒烟通过，覆盖引擎切换、档位和旧修订拒绝。
- [Phase D 回归](tests/test_phase_d.py)包含 10 项。覆盖 WAV / FLAC、对齐与拼接、三遍轮换、单字与自然修音、OpenVoice 实录源 PCM、画布与 FFmpeg 参数、节拍网格、角色白名单、媒体 API 和 EP 母带验签。

### 两曲 EP 端到端验证

上述两首临时歌曲均通过渲染 QA。选用 1 秒交叉淡化，提交专辑任务得到 HTTP 202，读取 10 次 SSE 状态，最终为 succeeded。下载 38,662,666 字节的 ZIP，核对曲序、证书 signature_sha256 和列出的每份文件摘要。两首分曲分别为 −14.00 和 −14.04 LUFS，4 倍过采样真峰值为 −1.5718 和 −1.0298 dBTP，连续母带为 −1.0298 dBTP。

验证结束确认临时目录已清理。工作区 projects 下保留原有三份 mw_20261207_* 工程及 _personas，未将临时专辑写入用户工程区。

## 浏览器和设备边界

使用隔离服务和临时工程完成 1440×900 与 920×900、黑曜石暗夜与暖铝白昼双主题全链路像素终审：覆盖 `visual_dna.json` 角色企划与锁脸封面导入、左栏跟伴奏实录与当前生效 Take 高亮、Tab 03 HiDPI 音高块与去跳变 F0 修音曲线、Tab 04 三套 MV 模板（16:9 黑胶频谱、9:16 竖屏歌词卡、16:9 角色插画微动）与浏览器 60 fps 实时录制、无 FFmpeg 时离线入口禁用状态，以及暖铝浅色主题下的双曲 EP `-14.0 LUFS` 等功率交叉淡化母带与 `ALBUM_PROVENANCE.json` 签名核验。全程 `0` 控制台报错、`0` 无效 409 请求。

本机 PATH 未检测到 FFmpeg。已验证离线命令构造和字幕转义，NVENC 与 libx264 实际出片仍待验证。浏览器通道使用 MediaRecorder，目标帧率 60 fps，实际帧率和编码格式取决于浏览器及设备。

未调用物理麦克风、真实授权音色卡或远程 GPU。OpenVoice 路由测试使用替身节点，核对上传 PCM、指定卡 ID 和返回干声。实际声卡往返延迟、真唱换声质量和情绪保留程度须用设备及授权素材验收。角色和分镜通过文件格式对接，本次未在另外两个插件里制作成片。

## 可复现命令

```powershell
python scripts/build_cc0_sample_bank.py --verify
python scripts/build_colab_notebook.py
node --check frontend/studio.js
node --check frontend/web_synth.js
node --check frontend/mv_exporter.js
node --check frontend/performance.js
node --check frontend/capture.js
python studio_cli.py validate-pack
python scripts/verify_phase2_lock.py --check-install
cmd /c scripts\start_studio.bat --check
cmd /c scripts\start_gpu_worker.bat --check
cmd /c scripts\start_desktop.bat --check
python scripts/benchmark_remix.py --runs 24
python scripts/benchmark_remix.py --runs 24 --automation
python -m unittest discover -s "d:\ai\gemini\音乐\tests" -p "test_*.py" -v
$plugin = 'C:\Users\lenovo\.gemini\config\plugins\muse-wish-studio'
node "$plugin\scripts\build-ui.mjs"
node "d:\ai\gemini\音乐\plugin\tests\smoke_mcp.mjs" "$plugin"
node "$plugin\tests\smoke_mcp.mjs"
```
