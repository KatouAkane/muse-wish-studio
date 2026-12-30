const lessons = {
  tone: "检查字调和旋律是否冲突。\n提高音高可能改变字的听感。\nProsody · 先试听再修正",
  pan: "声像决定左右位置，均衡调整各频段。\n向右推会右移声音或增强该频段。\nPan / EQ · 从居中和 0 dB 开始",
  master: "母带统一整首歌的响度。\n提高响度可能压缩强弱变化。\nLUFS · 流媒体可从 −14 开始",
  qa: "五项检查帮你定位交付风险。\n提高峰值可能导致失真。\nTrue Peak · 建议不超过 −1 dBTP",
};

export function bindGuide(doc: Document) {
  const info = doc.getElementById("info");
  const toggle = doc.querySelector<HTMLInputElement>("#explain");
  if (!info || !toggle) return;
  const initial = info.textContent;
  let pinned: HTMLElement | null = null;
  function pin(button: HTMLElement | null) {
    pinned?.setAttribute("aria-pressed", "false");
    pinned = button;
    pinned?.setAttribute("aria-pressed", "true");
    info.textContent = button ? lessons[button.dataset.help] : initial;
  }
  toggle.onchange = () => {
    pin(null);
    doc.body.classList.toggle("quiet", !toggle.checked);
  };
  for (const help of doc.querySelectorAll<HTMLElement>(".help")) {
    help.setAttribute("aria-label", lessons[help.dataset.help]);
    help.setAttribute("aria-controls", "info");
    help.setAttribute("aria-pressed", "false");
  }
  function explain(e: Event) {
    if (pinned || !toggle.checked) return;
    const control = (e.target as Element).closest<HTMLElement>("button,input,textarea,select");
    if (!control) return;
    const key = control.dataset.param;
    const hints = {
      "global-bpm": "每分钟的拍数。加快几拍试听，输入原值恢复。",
      "transport-seek": "拖动波形跳到要听的位置，拖回最左从头听。",
      "wish-input": "写下场景、情绪和想听的乐器，再点许愿成曲。",
      "roll-zoom": "放大时间轴看清短音符，回到 1 恢复原比例。",
      "btn-ab-compare": "切换母带与当前混音，再点一次返回。",
      "btn-loop": "反复听同一段，再点一次关闭循环。",
    };
    if (control.matches(".tab-btn")) {
      info.textContent = "切换工作区不会停止播放，点原页签即可返回。";
      return;
    }
    const name = control.title || control.getAttribute("aria-label") || control.textContent.trim();
    info.textContent = lessons[control.dataset.help] || hints[control.id] ||
      (key ? (key === "pan" ? "向左或右移动这条音轨" : key.startsWith("eq") ? "调节这个频段的强弱" : "微调这条音轨") + "，双击恢复默认值。" :
      control.closest("#overview") ? "点音轨打开卷帘或鼓机，回到编曲继续调整段落。" :
      control.matches(".chord-block") ? "点按试听这个和弦，不会改写乐谱。" : name || initial);
  }
  for (const type of ["pointerover","focusin","pointerdown"]) doc.addEventListener(type, explain);
  for (const type of ["pointerout", "focusout"]) doc.addEventListener(type, e => {
    if (!pinned && (e.target as Element).matches(".help")) info.textContent = initial;
  });
  doc.addEventListener("click", e => {
    const help = (e.target as Element).closest<HTMLElement>(".help");
    if (help || pinned) pin(help === pinned ? null : help);
  });
  doc.addEventListener("keydown", e => { if (e.key === "Escape") pin(null); });
}
