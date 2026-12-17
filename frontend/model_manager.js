/* Explicit local model controls. This script never contacts a model provider. */
(() => {
  "use strict";

  const endpoint = "/api/engines/models";
  const id = "ace-step-vae";
  const labels = Object.freeze({
    idle: "未校验本机文件。",
    running: "正在下载或校验，只发布 SHA-256 与官方清单一致的文件。",
    cancelling: "正在暂停。",
    paused: "已暂停，符合校验要求的部分可继续。",
    verified: "文件大小与官方 SHA-256 一致。尚未验证模型推理。",
    failed: "未发布文件。",
  });
  const reasons = Object.freeze({
    cancelled: "你已暂停。",
    stalled: "连接停滞。",
    unreachable: "连接不可用。",
    redirect_rejected: "未识别的下载地址已拦截。",
    source_unavailable: "来源不可用。",
    response_rejected: "来源响应不符合固定文件契约。",
    digest_mismatch: "文件的 SHA-256 不匹配。",
    existing_file_conflict: "目标存在未通过校验的文件，没有覆盖。",
    ace_step_not_initialized: "请先初始化本机 ACE-Step 目录；没有启动下载。",
    external_data_root_required: "请将 MUSEWISH_DATA_ROOT 指向源码仓库之外的创作数据目录。",
    local_storage_error: "请检查数据目录权限与磁盘空间。",
    unsafe_stage_permissions: "现有模型暂存目录不属于当前用户或可被其他用户访问，没有修改目录。",
    model_storage_busy: "另一个流程正在使用模型目录。",
    total_timeout: "已到本次下载时限。",
  });

  document.addEventListener("DOMContentLoaded", () => {
    const panel = document.getElementById("modal-engine");
    const start = document.getElementById("mw-model-start");
    const cancel = document.getElementById("mw-model-cancel");
    const status = document.getElementById("mw-model-status");
    const progress = document.getElementById("mw-model-progress");
    const bytes = document.getElementById("mw-model-bytes");
    if (!panel || !start || !cancel || !status || !progress || !bytes) return;

    let timer = null, version = 0, owned = false, pending = false, running = false;
    const show = (value) => {
      const state = value?.state;
      const source = value?.source === "modelscope" ? "魔搭" : value?.source === "huggingface" ? "Hugging Face" : "";
      const amount = Number.isSafeInteger(value?.bytes) ? value.bytes : 0;
      const size = Number.isSafeInteger(value?.size) && value.size > 0 ? value.size : 337431388;
      running = state === "running" || state === "cancelling";
      if (!running) owned = false;
      progress.max = size;
      progress.value = Math.max(0, Math.min(size, amount));
      bytes.textContent = (amount / 1e6).toFixed(1) + " / " + (size / 1e6).toFixed(1) + " MB";
      const message = (source ? source + " · " : "") + (labels[state] || labels.idle)
        + (value?.resumed ? " 已从断点续传。" : "")
        + (reasons[value?.reason] ? " " + reasons[value.reason] : "");
      if (status.textContent !== message) status.textContent = message;
      start.disabled = pending || running;
      cancel.disabled = pending || !running || state === "cancelling";
    };

    const request = async (action, keepalive = false) => {
      const options = action ? {method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({confirmed:true}),keepalive} : {};
      const response = await fetch(endpoint + (action ? "/" + id + "/" + action : ""),
        {...options,credentials:"same-origin",cache:"no-store"});
      if (!response.ok) throw new Error("model action rejected");
      return response.json();
    };

    const stopTimer = () => {
      if (timer !== null) clearTimeout(timer);
      timer = null;
    };
    const refresh = async () => {
      const stamp = version;
      if (!panel.open || pending) return;
      try {
        const value = await request();
        if (stamp !== version || !panel.open) return;
        show(value);
        if (running) timer = setTimeout(refresh, 900);
      } catch {
        if (stamp === version && panel.open) status.textContent = "无法读取本机模型状态。";
      }
    };

    const act = async (action) => {
      if (pending) return;
      stopTimer();
      pending = true;
      const stamp = ++version;
      if (action === "start") owned = true;
      start.disabled = cancel.disabled = true;
      try {
        const value = await request(action);
        if (stamp === version && panel.open) show(value);
        else if (action === "start") void request("cancel", true).catch(() => {});
      } catch {
        if (action === "start") owned = false;
        if (stamp === version && panel.open) status.textContent = "模型操作未提交，或已有流程在运行。";
      } finally {
        pending = false;
        start.disabled = running;
        cancel.disabled = !running;
        if (panel.open) timer = setTimeout(refresh, 900);
      }
    };

    panel.addEventListener("toggle", () => {
      stopTimer();
      version++;
      if (panel.open) void refresh();
      else if (owned) void request("cancel", true).catch(() => {});
    });
    window.addEventListener("pagehide", () => {
      if (owned) void request("cancel", true).catch(() => {});
    });
    start.addEventListener("click", () => act("start"));
    cancel.addEventListener("click", () => act("cancel"));
  });
})();
