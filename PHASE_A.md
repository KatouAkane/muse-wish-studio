# 音愿工坊 v3.0 · Phase A

## 使用方法

1. 在段落卡上选择伴奏织体。自动模式读取曲风、乐器和拍号。歌词页点字可改注音、唱法、呼吸、转音、滑音和颤音。卷帘底部的 56 px 力度车道支持连续涂抹。
2. 在混音台点通道的 FX 键设置压缩、去齿音、板式混响预延迟和伴奏中频避让。Master 可选温暖唱片、清透流媒体、现场乐队、磁带松弛。
3. 首次完整渲染会保存干声和校验摘要。后续单独保存混音或母带参数时，工作台随同已保存的工程修订号申请重混。服务端拒绝过期修订或编曲不匹配的请求。修改乐谱、音色或编制后需要完整渲染。
4. 走带栏 A/B 的 A 播放上一版母带，首次 GPU 精修后使用白盒参考。B 播放当前版本。两个音频元素同时走带，切换时在 WebAudio 增益上做短淡变。浏览器解码和设备缓冲可能影响同步。
5. 导演支持指定段落 ID，也可通过文字选段。下列命令会编辑当前打开的工程，锁定段落会跳过。

```powershell
python studio_cli.py director --instruction "副歌扫弦 假音"
python studio_cli.py director --section verse_1 --comping-style guitar_fingerpick --technique airy
```

## 音源与复现

自研代码沿用 MIT。内置 30 条 CC0 录音，共 8,387,877 字节，含 SFZ 和清单。钢琴使用 Kawai 三角钢琴，弦乐群采用大提琴组延音。原声鼓组包含八件鼓镲和第二个闭镲轮换样本。各文件的来源、许可、采样率、长度、峰值、RMS、映射和完整 SHA-256 见 [manifest.json](packs/samples/manifest.json)。

- [VCSL](https://github.com/sgossner/VCSL) 提供钢琴和鼓件。
- [VSCO 2 Community Edition](https://github.com/sgossner/VSCO-2-CE) 提供大提琴组。
- [FreePats Spanish Classical Guitar](https://github.com/freepats/spanish-classical-guitar) 和 [Electric Bass YR](https://github.com/freepats/electric-bass-YR) 提供尼龙弦吉他和指弹电贝斯。

`python scripts/build_cc0_sample_bank.py --verify` 完全离线。去掉 `--verify` 会重新生成内置资源，优先使用本地 `.cache/cc0`，未命中时按 [源文件锁](scripts/cc0_sources.json) 读取 Git blob。对参与构建的原始字节范围校验 SHA-256，随后转成单声道 44.1 kHz PCM。部分长录音只取前段。

用户扩展放入 `.phase2_models/Samples/`，以乐器 ID 或内置音源别名命名 SFZ，音频路径相对 SFZ 所在目录。支持键域、力度层、轮换、循环、止音组和 WAV/FLAC。禁止绝对路径、向上遍历和重解析点。浏览器只按需加载内置清单中的录音，扩展音源在离线渲染时生效。

## 干声与质检

OpenVoice V2 和 CosyVoice 2 返回 44.1 kHz 双声道人声。主站按乐谱塑形，写入工程采样率的浮点干声。叠唱与和声按独立音符重建，留白中的即兴应答使用离线元音合成。热重混的 `dry_generation` 直接引用原始干声世代。每次复核索引、全部干声及湿声 SHA-256，并校验新母带和湿声的落盘读回结果。

ACE-Step 请求默认启用 `auto_split_stems`。拆轨时，Demucs 的 vocals、drums、bass、other 分别映射到 vocal、drums、bass、chords，其余通道清零。分离属于模型估计，可能串音。关闭拆轨、权重缺失或分轨包超过本地传输上限时，保留原母带并标记 `stems_split=false`。此时白盒参考分轨不能代表 ACE 成曲，不能用于神经干声重混。

G5 在有干声和旋律目标时抽取音符中段基频，稳定段中位误差超过 80 音分会报警。对人声与当前可听伴奏计算 1–3.5 kHz 能量比，低于 −24 dB 或主唱静音会报警。刻意独奏伴奏时也可能触发此项。无可用干声时仍检查母带差分尖峰与高频能量。G5 是确定性筛查，不能代替主观听审。

## 2026-12-13 验收记录

### 本机性能与检查点

`python scripts/benchmark_remix.py --runs 24` 使用 9 轨、54.68 秒、6/8 拍、44.1 kHz 白盒工程，连续调整和弦推子。测试通过本机 HTTP 服务测量完整渲染响应，包含读回校验、门禁和提交。PATCH 保存时间单列。Windows x64 测试使用 `python scripts/build_mix_kernels.py` 编译的可选 AVX2 内核。未编译时自动使用 NumPy 和 SciPy。

| 测试轮次 | 低于 500 ms | 中位数 | P95 | 最慢 | 保存加渲染中位数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 首次完整测量 | 24/24 | 366.8 ms | 410.0 ms | 465.8 ms | 467.7 ms |
| 调整压缩检测和混响并行后 | 0/24 | 700.7 ms | 736.2 ms | 801.0 ms | 881.5 ms |
| 将人声分析与母带处理并行后 | 0/24 | 691.6 ms | 729.7 ms | 751.5 ms | 890.3 ms |
| 同一版本，其他验收进程退出后 | 23/24 | 445.4 ms | 482.3 ms | 571.3 ms | 588.8 ms |

四次均通过独立 SHA-256 读回、便携实现 G1–G5 和 PCM 一致性校验。最终版本未稳定达到延迟指标。四次的系统负载没有固定，不能据此把差异归因于某一项代码。检查点保留相同测试工程定义、全部哈希校验和门禁。工作区 `.cache/bench-final.log`、`.cache/bench-opt.log`、`.cache/bench-release.log`、`.cache/bench-isolated.log` 分别记录上述四轮结果。

### GPU 实测

使用独立临时工程与 4 小节人声段落，本地 RTX 5070 Laptop GPU 首次推理后测量。下表为将人声分析与母带处理并行前的实测。三次修改均保留原干声摘要。

| 引擎 | 增益 | 声像 | 去齿音 | 稳定段音准误差中位数 |
| --- | ---: | ---: | ---: | ---: |
| OpenVoice V2 | 307 ms | 318 ms | 477 ms | 7.0 音分 |
| CosyVoice 2 | 277 ms | 272 ms | 479 ms | 6.7 音分 |

ACE-Step 1.5 与 Demucs v4 在真机成功回填四轨。增益、声像重混均约 276 ms。两次生成中初始人声中频裕度分别为 −51.0 dB 和 −51.5 dB，G5 均未放行。这个测试只验证了拆轨和重混链路。上述短段延迟不代表长曲、24 轨、冷缓存、循环折叠或同时重算多轨效果的延迟。

### 回归与操作验证

- 全量单元测试 134 项通过，含 8 项 Phase A 用例。保留现有假 DOM 测试和日语负向样本。结果见工作区 `.cache/suite-release.log`。
- 采样校验、两份前端脚本的语法、12 个曲风包、Phase 2 依赖锁和两个启动器自检通过。侧栏插件已重建，冒烟结果见工作区 `.cache/plugin-release.log`。
- 浏览器检查了两套主题、窄屏、单字编辑、FX 面板和力度拖拽。独立的 11 轨 16 kHz 临时工程将主唱由 1.2 dB 调至 1.1 dB 后，母带自动更新，G1–G5 通过。切换 A 到 B 时走带从 10.446 秒前进至 11.048 秒。此项验证播放状态与时间连续性，未测量设备端是否出现采样级中断。
