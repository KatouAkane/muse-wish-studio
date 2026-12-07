# 音愿工坊 M7B R3 修复复验与 P1-09 终态核销归档

**FINAL STATUS: APPROVED (0 Open P0 · 0 Residual P1 · 0 Open P2)** · 2026-12-07

---

## 一、Astra R3 独立复验结论摘录

- **Astra 复验判定**：`APPROVE WITH RESIDUAL P1`（上轮阻断发行的 `P0-02` 已关闭，`R3-01`、`P1-01` 已关闭；唯一剩余项为 `P1-09`）。
- **核心核销项**：
  - **`P0-02`**：当前发行代复验时注入真实 31 秒延迟后让 QA 读错，导出返回 `500`，详情撤下 ZIP，旧链接 `GET 409`。已有继任代（后继为 140 BPM 或同为 96 BPM）时，旧任务失败后新 ZIP 均持续 `GET 200` 且字节一致。
  - **`R3-01`**：调整准备租约失效时机。无竞争任务在真实 QA 通过后延迟 31 秒交回结果，仍能成功发布并下载正确的 96 BPM 包；过期任务已被继任者取代时，旧令牌仍被拒绝。
  - **`P1-01`**：两个上传入口均在 multipart 解析前取得任务槽，按实际接收字节计入预算。满槽请求返回 `503`（解析器调用次数为 `0`）；分块上传超额和暂存写盘失败后占用均归零。
- **门禁实测**：全量 `unittest` `84/84 OK`；已安装插件 MCP smoke `6/6` 通过；真实 Edge 四页签、30/30 推子无障碍属性、合并 PUT、ZIP 下载 CRC 及 409 冲突解决均通过；历史工单、R2 报告、指定用户工程和安装插件 SHA-256 前后一致。

---

## 二、`P1-09` 闭环处置与本机 RTX 5070 完整实装验收

1. **处置措施**：
   - 将默认推理入口依赖非商用 `OpenMuQ/MuQ-MuLan-large` 的 `DiffRhythm 2` 从 `scripts/phase2_lock.json` 的 `pinned_repositories` 移入 `excluded_repositories`（加装重入 Fail-Closed 拦截），并从 `engine_router.py`、`frontend/`、`setup_phase2_gpu.bat`、`AGENTS.md`、`WORKBOOK.md` 全仓绿牌目录同步移除。
   - 保留 100% 商用合规的三组模型（`ACE-Step 1.5` MIT、`OpenVoice V2` MIT、`CosyVoice 2` Apache-2.0）共 **29 个 LFS 权重 SHA-256**，升级 PyTorch `2.8.0+cu128` 适配本机 RTX 5070（`sm_120`），并以精确锁定纯净依赖 + `--no-deps` 方式完成 `Demucs 4.0.1`（零 `lameenc`）与 `BasicPitch 0.4.0`（绑定 `nmp.onnx`）实装。
2. **本机完整实装与回归结果**：
   - `scripts/setup_phase2_gpu.bat` 真实跑通，**退出码 `0`**；29 个固定 Python 包版本、三组模型 Git `HEAD`、`LICENSE` 关键字及 **29 个本地权重文件（约 15.1 GB）离线 SHA-256** 全部核验通过。
   - `.venv-gpu` 内 RTX 5070 CUDA 矩阵乘法算子、`BasicPitch (nmp.onnx)` 与 `Demucs` 探针全部就绪（`available: true, runtime: gpu_venv`）。
   - 全量回归测试 `python -m unittest discover -s "d:\ai\gemini\音乐\tests" -p "test_*.py" -v`：**`84/84 OK`（退出码 `0`）**。
   - 历史保护文件（`CURRENT_TASK.md`、`REVIEW.md`、`FINAL_REVIEW.md`、`FINAL_REVIEW_M7B_R2.md`）与用户工程 `mw_20261207_043448_7c34fa` 的 SHA-256 保持 100% 不变。
