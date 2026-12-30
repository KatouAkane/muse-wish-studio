"""Multi-Model & Exact Effort-Tier Router with Asymmetric Pool Watermark Guard.

Calibrated to actual live subscriptions:
- Antigravity `Gemini Models` Pool (~$926/wk capacity):
    - Gemini 4 Carbon (max tier: High; literary lyric draft sweet spot: Medium)
    - Gemini 4 Neon (tiers: XHigh / High for UI & canvas; Medium for structured JSON re-wish)
    - Gemini 4 Hydrogen (sweet spot locked at High — avoids low-tier accuracy drop while costing ~37% of Carbon)
- Antigravity `Claude and GPT models` (`3p`) Scarce Pool (~$48/wk capacity, ~1/19 of Gemini):
    - Claude Opus 5.5 (max tier: High; locked at Medium for <2K-token final soul-lyric polish)
    - Claude Sonnet 5.5 (max tier: High; High/Medium for precision bilingual single-line re-wish)
    - Automatic Pool Guard: locks `3p` pool and seamlessly falls back to Gemini Carbon/Neon when remaining < 30%.
- External `ChatGPT Plus` Pool (Codex Desktop High/Medium + Web Plus Co-Producer Bridge).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .providers import UnconfiguredExternalSlot

MAX_GATE_RETRIES = 2
DEFAULT_3P_GUARD_THRESHOLD_PCT = 30.0


@dataclass(frozen=True)
class ModelRoleSpec:
    role_id: str
    title: str
    primary_model: str
    primary_effort: str
    quota_pool: str               # local_0_token | gemini | 3p | chatgpt_plus
    fallback_model: str
    fallback_effort: str
    fallback_pool: str
    rationale: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


CALIBRATED_ROLE_MATRIX: dict[str, ModelRoleSpec] = {
    "deterministic_guard": ModelRoleSpec(
        role_id="deterministic_guard",
        title="0-Token 确定性乐理/三语/门禁核",
        primary_model="Python Deterministic Engine",
        primary_effort="0-Token",
        quota_pool="local_0_token",
        fallback_model="Python Deterministic Engine",
        fallback_effort="0-Token",
        fallback_pool="local_0_token",
        rationale="四声防倒字、日语Mora切分、英语重音对齐、禁词扫描、SMF MIDI编码与DSP峰值/LUFS硬门禁零Token精确计算。",
    ),
    "musicologist_producer": ModelRoleSpec(
        role_id="musicologist_producer",
        title="总制作人 · 声部连接与听音拉片宗师",
        primary_model="Gemini 4 Carbon",
        primary_effort="High",
        quota_pool="gemini",
        fallback_model="Gemini 4 Neon",
        fallback_effort="High",
        fallback_pool="gemini",
        rationale="Carbon 最高档为 High，擅长全局曲式能量弧线、声部连接数理寻优、转调设计与 .wav 原生多模态混音诊断。",
    ),
    "lyricist_draft": ModelRoleSpec(
        role_id="lyricist_draft",
        title="三语松弛感歌词初稿主笔",
        primary_model="Gemini 4 Carbon",
        primary_effort="Medium",
        quota_pool="gemini",
        fallback_model="Gemini 4 Neon",
        fallback_effort="Medium",
        fallback_pool="gemini",
        rationale="锁 Medium 档避免过度逻辑推理造成的工整说教匠气，保留八分素句呼吸感并立省约 40% 思考开销。",
    ),
    "lyricist_soul_polish": ModelRoleSpec(
        role_id="lyricist_soul_polish",
        title="主打歌终稿灵魂润词点睛官",
        primary_model="Claude Opus 5.5",
        primary_effort="Medium",
        quota_pool="3p",
        fallback_model="Gemini 4 Carbon",
        fallback_effort="Medium",
        fallback_pool="gemini",
        rationale="仅在主打歌终稿单次调用 (<2K tokens) 注入具象生活留白灵气；3p 池低于 30% 时自动护池回落至 Carbon (Medium)。",
    ),
    "precision_rewisher": ModelRoleSpec(
        role_id="precision_rewisher",
        title="局部二次许愿微调执行官",
        primary_model="Gemini 4 Neon",
        primary_effort="Medium",
        quota_pool="gemini",
        fallback_model="Claude Sonnet 5.5",
        fallback_effort="High",
        fallback_pool="3p",
        rationale="常规和弦/鼓组/单句局部微调由海量池 Neon (Medium) 包揽；高难日英/中英混语严卡拍数时可按需点名 Sonnet 5.5 (High)。",
    ),
    "fast_tagger_and_e2e": ModelRoleSpec(
        role_id="fast_tagger_and_e2e",
        title="满血快反扩写与视觉轨验收官",
        primary_model="Gemini 4 Hydrogen",
        primary_effort="High",
        quota_pool="gemini",
        fallback_model="Gemini 4 Neon",
        fallback_effort="Medium",
        fallback_pool="gemini",
        rationale="Hydrogen 轻量底座单价仅为 Carbon 的 ~37%，锁定唯一甜点档 High 兼顾极速省额与满血准确率（不开低档防返工）。",
    ),
    "plus_heterogeneous_coproducer": ModelRoleSpec(
        role_id="plus_heterogeneous_coproducer",
        title="异构红队盲审 & 欧美母语/爵士协同智囊",
        primary_model="ChatGPT Plus (Codex / Web)",
        primary_effort="High (AUDIT) / Medium (Lyrics)",
        quota_pool="chatgpt_plus",
        fallback_model="Gemini 4 Carbon",
        fallback_effort="High",
        fallback_pool="gemini",
        rationale="研发期经 _handoff 工单跑全仓异构盲审 (High)；创作期经零 API 费协同桥定制地道英文俚语 (Medium) 与爵士三全音替代和声 (High)。",
    ),
}


def read_live_prism_pool_watermarks(custom_cycles_path: str | None = None) -> dict[str, Any]:
    """Reads Antigravity pool remaining % from Prism telemetry cache if present (read-only, non-invasive)."""
    default_path = (
        Path.home()
        / ".gemini"
        / "antigravity"
        / "plugin_data"
        / "prism-telemetry-bridge"
        / "weekly-cycles.json"
    )
    target = Path(custom_cycles_path) if custom_cycles_path else default_path
    result: dict[str, Any] = {
        "telemetry_detected": False,
        "gemini_weekly_remaining_pct": None,
        "3p_weekly_remaining_pct": None,
        "guard_threshold_pct": DEFAULT_3P_GUARD_THRESHOLD_PCT,
    }
    if not target.exists():
        return result
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        for cycle in raw.get("cycles", []):
            if cycle.get("status") != "active":
                continue
            pkey = str(cycle.get("poolKey", ""))
            rem = cycle.get("lastRemainingPct")
            if pkey == "gemini" and rem is not None:
                result["gemini_weekly_remaining_pct"] = float(rem)
                result["telemetry_detected"] = True
            elif pkey == "3p" and rem is not None:
                result["3p_weekly_remaining_pct"] = float(rem)
                result["telemetry_detected"] = True
    except Exception:
        pass
    return result


class MultiModelRouter:
    """Quota-pool-aware task router with commercial interface slots & provenance logging."""

    def __init__(
        self,
        guard_threshold_pct: float = DEFAULT_3P_GUARD_THRESHOLD_PCT,
        cycles_path: str | None = None,
    ) -> None:
        self.guard_threshold_pct = guard_threshold_pct
        self._cycles_path = cycles_path
        self.external_slots = {
            "cloud_llm_byok": UnconfiguredExternalSlot(
                "cloud_llm_byok",
                "Interface reserved for future Anthropic / Gemini / OpenAI-Compatible BYOK keys.",
            ),
            "cloud_music_api": UnconfiguredExternalSlot(
                "cloud_music_api",
                "Interface reserved for Google Lyria 3.5 / Lyria RealTime / MiniMax Music APIs.",
            ),
            "remote_gpu_cluster": UnconfiguredExternalSlot(
                "remote_gpu_cluster",
                "Interface reserved for future remote Colab / Serverless GPU workers.",
            ),
        }

    def get_pool_health(self) -> dict[str, Any]:
        wm = read_live_prism_pool_watermarks(self._cycles_path)
        rem_3p = wm.get("3p_weekly_remaining_pct")
        guard_locked = rem_3p is not None and float(rem_3p) < self.guard_threshold_pct
        return {
            **wm,
            "guard_threshold_pct": self.guard_threshold_pct,
            "3p_guard_locked": guard_locked,
            "max_gate_retries": MAX_GATE_RETRIES,
        }

    def resolve_role(self, role_id: str, force_protect_3p: bool = False) -> dict[str, Any]:
        spec = CALIBRATED_ROLE_MATRIX.get(role_id, CALIBRATED_ROLE_MATRIX["musicologist_producer"])
        health = self.get_pool_health()
        protect_3p = force_protect_3p or bool(health["3p_guard_locked"])

        if spec.quota_pool == "3p" and protect_3p:
            return {
                "role_id": spec.role_id,
                "title": spec.title,
                "selected_model": spec.fallback_model,
                "selected_effort": spec.fallback_effort,
                "selected_pool": spec.fallback_pool,
                "degraded_by_pool_guard": True,
                "reason": (
                    f"3p pool remaining ({health.get('3p_weekly_remaining_pct')}%) < "
                    f"{self.guard_threshold_pct}% threshold or guard forced; auto-routed to {spec.fallback_model} ({spec.fallback_effort})."
                ),
            }
        return {
            "role_id": spec.role_id,
            "title": spec.title,
            "selected_model": spec.primary_model,
            "selected_effort": spec.primary_effort,
            "selected_pool": spec.quota_pool,
            "degraded_by_pool_guard": False,
            "reason": spec.rationale,
        }

    def should_circuit_break_retries(
        self,
        attempt: int,
        prev_score: float,
        new_score: float,
        consecutive_low_gain_rounds: int | None = None,
    ) -> bool:
        """Enforces the 2-consecutive-low-gain-round & max_retries=2 hard circuit breaker (AGENTS.md).

        - First low-gain round (consecutive_low_gain_rounds == 1, attempt == 1) does NOT trip prematurely;
          it allows round 2.
        - Trips when `consecutive_low_gain_rounds >= 2` (2 consecutive rounds with delta < 0.5)
          OR when `attempt >= MAX_GATE_RETRIES` (2-round auto-repair budget exhausted).
        """
        delta = float(new_score) - float(prev_score)
        if consecutive_low_gain_rounds is not None:
            low_streak = int(consecutive_low_gain_rounds)
        else:
            # Without explicit history, a single attempt=1 low-gain round is streak=1 (not yet 2 consecutive)
            low_streak = 1 if (attempt >= 1 and delta < 0.5) else 0
        if low_streak >= 2:
            return True
        if attempt >= MAX_GATE_RETRIES:
            return True
        return False

    def record_repair_round(
        self,
        repair_state: dict[str, Any] | None,
        *,
        prev_score: float,
        new_score: float,
        source: str = "auto_repair",
        checkpoint_revision: int | None = None,
        checkpoint_blueprint_hash: str | None = None,
    ) -> dict[str, Any]:
        """Tracks per-round auto-repair scores, consecutive low-gain count, stop reason, and checkpoint."""
        state = dict(repair_state or {})
        history = list(state.get("history", []))
        if source == "manual_edit":
            return {
                "rounds_run": 0,
                "consecutive_low_gain_rounds": 0,
                "circuit_broken": False,
                "stop_reason": "",
                "max_retries": MAX_GATE_RETRIES,
                "last_source": "manual_edit",
                "checkpoint": state.get("checkpoint"),
                "history": history[-12:],
            }

        rounds_run = int(state.get("rounds_run", 0)) + 1
        delta = round(float(new_score) - float(prev_score), 3)
        is_low_gain = delta < 0.5
        low_streak = int(state.get("consecutive_low_gain_rounds", 0)) + 1 if is_low_gain else 0

        checkpoint = {
            "revision": checkpoint_revision,
            "blueprint_hash": checkpoint_blueprint_hash,
            "score": round(float(new_score), 2),
        }
        history.append(
            {
                "round": rounds_run,
                "source": source,
                "prev_score": round(float(prev_score), 2),
                "new_score": round(float(new_score), 2),
                "delta": delta,
                "low_gain": is_low_gain,
                "checkpoint_revision": checkpoint_revision,
                "checkpoint_blueprint_hash": checkpoint_blueprint_hash,
            }
        )

        circuit_broken = self.should_circuit_break_retries(
            attempt=rounds_run,
            prev_score=prev_score,
            new_score=new_score,
            consecutive_low_gain_rounds=low_streak,
        )
        stop_reason = ""
        if low_streak >= 2:
            stop_reason = "two_consecutive_low_gain_rounds"
        elif rounds_run >= MAX_GATE_RETRIES:
            stop_reason = "max_retries_reached"

        return {
            "rounds_run": rounds_run,
            "consecutive_low_gain_rounds": low_streak,
            "circuit_broken": circuit_broken,
            "stop_reason": stop_reason,
            "max_retries": MAX_GATE_RETRIES,
            "last_source": source,
            "checkpoint": checkpoint,
            "history": history[-12:],
        }

    @staticmethod
    def reset_repair_state_on_manual_edit(repair_state: dict[str, Any] | None) -> dict[str, Any]:
        state = dict(repair_state or {})
        return {
            "rounds_run": 0,
            "consecutive_low_gain_rounds": 0,
            "circuit_broken": False,
            "stop_reason": "",
            "max_retries": MAX_GATE_RETRIES,
            "last_source": "manual_edit",
            "checkpoint": state.get("checkpoint"),
            "history": list(state.get("history", []))[-12:],
        }

    def full_status_snapshot(self) -> dict[str, Any]:
        return {
            "pool_health": self.get_pool_health(),
            "roles": {k: self.resolve_role(k) for k in CALIBRATED_ROLE_MATRIX},
            "all_role_specs": {k: v.to_dict() for k, v in CALIBRATED_ROLE_MATRIX.items()},
            "external_interface_slots": {
                k: v.worker_status() for k, v in self.external_slots.items()
            },
            "local_gpu_env_hint": os.environ.get("MUSEWISH_LOCAL_GPU_URL", "http://127.0.0.1:8019"),
        }
