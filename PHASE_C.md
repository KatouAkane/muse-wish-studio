# 音愿工坊 v4.0 · Phase C

## 2026-12-14 本机验收

- 155 项单元测试全部通过，其中 Phase C 新增 10 项。12 套曲风包、前端语法、Phase 2 安装锁、三套启动器、Colab 内嵌源码和两路 MCP 冒烟检查通过。
- 用同一条含便利店和末班车的许愿词测试 12 套曲风、5 种语言模式和 3 种拍号，180 个速写的 G3 与 G4 均通过，最低咬合度 100。结果仅覆盖本轮样例。
- 浏览器实测了两套主题、和弦应用、句尾替换、包络点增删拖动、采样列表和无 LoRA 状态。BYOK 使用模拟响应。GPU 环境用小型合成 safetensors 验证了线性层增量及异常后的还原，未使用实际曲风权重生成整曲。

9 轨、54.68 秒、6/8、44.1 kHz 的本机 HTTP 复测结果如下，时间单位为秒。两组均核验母带与九条分轨 SHA-256、便携版混音及 G1–G5。

| 改动 | 渲染低于 0.5 秒 | 中位 | P95 | 最慢 | 保存与渲染合计中位 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 单轨推子 | 24/24 | 0.3847 | 0.4077 | 0.4097 | 0.4807 |
| 单轨音量和声像包络 | 24/24 | 0.4079 | 0.4647 | 0.4908 | 0.5149 |

## 许愿、换词和改和弦

空白歌词草稿走本地编剧。许愿词、曲风和段落决定意象、韵脚与动机。同样输入可以复现。用「」圈住中文核心意象可减少提取歧义。日语使用假名，英语音节与重音沿用启发式分析。对陌生词、同音多义词和跨语种意象，定稿前请检查唱法和句意。N-gram 比较需要有足够音程的参考 StyleDNA。

在引擎面板配置 OpenAI 兼容接口后，才会显示 BYOK 编剧选项。勾选后会向所配置的服务发送许愿文本、曲式、语种和和弦。每个变体最多请求两次，A/B/C 可能共计六次，按服务商规则计费。超时、格式错误、套话或咬合不通过时回退本地。提供歌词草稿时直接使用草稿。

- Tab 01 点击和弦，选择色彩试听，确认应用后保存。推荐会考虑前后声部移动。属和弦可选三全音替代。
- Tab 02 点击字卡或句末韵脚按钮，候选按韵部、音节、声调与前后音高匹配。点击后写回，重新对齐歌词并更新领唱谱。词库有限，生僻尾韵或严格音高限制可能减少可选词。
- 导演可一次注入多个段落主题。以下命令会改动工作台当前工程，跳过已锁定的段落。Hook 数字表示半音音程，强拍优先考虑当前和弦。

```powershell
python studio_cli.py director --theme verse_1=旧书店 --theme verse_2=渡口 --rhyme ang --hook 2,2,-3,5
```

## 自动化

Tab 03 切换 VEL、VOL、FLT、PAN、REV。轨道选择器决定目标，勾选「总线」可编辑 Master。单击加点，按住移动，右键或双击删除。「重置本轨包络」清空所选目标的四类自动化。横轴为全曲四分音符拍，3/4 和 6/8 每小节都有三个单位。两端延伸最近节点值。音量为推子乘数，声像和混响发送量为绝对值。旧工程默认无曲线。

单轨音量和声像在湿声缓存后计算。滤波与混响按轨道加入效果缓存键。主总线动态处理在母带响度归一化和限峰之前。网页试听使用浏览器原生节点，离线渲染使用本地 DSP，两者的混响和滤波音色有差异。

Windows 机器上更改 C 内核后运行下列第一条命令重建可选 AVX2 加速库。无此库时回落至 NumPy 和 SciPy。基准的计时覆盖回环 HTTP 渲染响应，另列保存参数耗时。

```powershell
python scripts/build_mix_kernels.py
python scripts/benchmark_remix.py --runs 24
python scripts/benchmark_remix.py --runs 24 --automation
```

## 采样和权重

引擎面板的采样中心按需读取内置音源与 `.phase2_models/Samples/` 下的 SFZ。选择试听可播放 C4 或鼓点。外部包按乐器 ID 命名，例如 `erhu_lead.sfz` 和 `erhu_lead.license`，音频相对 SFZ 放置。用户包在离线渲染中生效。浏览器的实时合成走内置录音。

| 映射名 | 实际采样 | 来源 | 区域数 |
| --- | --- | --- | ---: |
| guzheng | 越南筝 Đàn tranh | [VCSL](https://github.com/sgossner/VCSL) | 5 |
| erhu_bowed | 独奏小提琴揉弦 | [VSCO 2 CE](https://github.com/sgossner/VSCO-2-CE) | 5 |
| flute_dizi | 长笛 | VSCO 2 CE | 6 |
| rhodes_ep | DX7 风格 FM 电钢 | [FreePats FM Piano 1](https://github.com/freepats/fm-piano1) | 7 |
| brass_sax | 次中音萨克斯 | VCSL | 4 |

乐器 ID 代表编曲角色。以上代理音色可用自有授权录音覆盖。录音及原始文件锁见 [manifest.json](packs/samples/manifest.json) 和 [cc0_sources.json](scripts/cc0_sources.json)。内置共 57 条 CC0 录音。运行 `python scripts/build_cc0_sample_bank.py --verify` 可断网核对。

ACE-Step 1.5 适配器放在 Worker 的 `.phase2_models/ACE-Step/loras/`。例如 `cafe.safetensors` 配 `cafe.license`，许可声明为 MIT、Apache-2.0 或 CC0-1.0。缺失声明记为 NOASSERTION，商用前需确认授权。选择器扫描工作台本地目录，远程节点需自行具备同名兼容文件，工作台不会传输权重。Notebook 不内嵌私人模型。

仅支持与 ACE 解码器线性层形状相符的常规 LoRA A/B 或 down/up 张量对，支持逐层 alpha，默认 alpha 等于秩。单文件上限 512 MiB，最高秩 512。不读取 Pickle 或第三方加载脚本。LoKr 和其他布局会被拒绝。实际载入内容的 SHA-256、文件名和许可进入商业溯源证书。许可字段是声明，摘要只校验字节一致性。
