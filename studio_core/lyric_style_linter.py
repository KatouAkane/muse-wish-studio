"""0-Token Trilingual Lyric Style Linter (De-AI Cliché & Breath-Length Scanner).

Enforces concrete imagery & natural phrasing across Chinese (zh), Japanese (ja), and English (en).
"""

from __future__ import annotations

import re
from typing import Any

BANNED_ZH_PHRASES: dict[str, str] = {
    "霓虹闪烁": "改用具体街景物件，如『便利店灯箱嗡鸣』『潮湿柏油路反光』",
    "命运的齿轮": "改用真实动作细节，如『检票机咔哒合上』『旧手表秒针跳格』",
    "心中的枷锁": "改用身体微动作，如『话到嘴边又咽回』『攥紧外套口袋』",
    "代码与远方": "避免程序员口号词，改写具体日常场景",
    "星辰大海": "改用眼前可见尺度，如『防波堤外的渔火』『凌晨四点的天际线』",
    "灵魂的共鸣": "用具体默契交互替代抽象总结，如『同时伸手去拿最后半罐汽水』",
    "编织着梦想": "删除空洞动词，直接写手头正在做的事",
    "撕裂黑暗": "改用克制光线描写，如『车灯扫过隧道白墙』",
    "五味杂陈": "直接写微表情或失语停顿，不为读者总结情绪",
}

BANNED_JA_PHRASES: dict[str, str] = {
    "運命の歯車": "具体的な風景や身の回りの物（改札の音、ぬるいサイダー等）に置き換えてください",
    "魂の共鳴": "抽象的な表現を避け、視線や仕草の描写に置き換えてください",
    "闇を切り裂く": "過度な中二病表現を避け、街灯や朝焼けなど自然な光を描写してください",
}

BANNED_EN_PHRASES: dict[str, str] = {
    "neon lights": "Use concrete setting details like 'sodium streetlights' or 'corner store sign'",
    "shadows in the night": "Use grounded sensory details instead of generic AI filler",
    "echoes of time": "Use tangible objects like 'faded ticket stub' or 'dashboard clock'",
    "chains of fate": "Replace abstract melodrama with small physical gestures",
    "digital dreams": "Avoid generic AI synthpop tropes",
    "symphony of souls": "Show quiet human connection through action, not cliché metaphors",
    "whispers in the dark": "Use specific acoustic details like 'static on the radio'",
}

MECHANICAL_CONNECTORS_ZH = ("与此同时", "紧接着", "不由得", "不禁让人")


def lint_lyrics_lines(lines: list[str]) -> dict[str, Any]:
    """Scans lyric lines with 0 LLM tokens, returning pass status, score, and actionable hints."""
    issues: list[dict[str, Any]] = []
    for idx, raw_line in enumerate(lines):
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower()

        for phrase, suggestion in BANNED_ZH_PHRASES.items():
            if phrase in line:
                issues.append(
                    {
                        "line_index": idx,
                        "severity": "P0",
                        "kind": "banned_cliche_zh",
                        "matched": phrase,
                        "line": line,
                        "suggestion": suggestion,
                    }
                )

        for phrase, suggestion in BANNED_JA_PHRASES.items():
            if phrase in line:
                issues.append(
                    {
                        "line_index": idx,
                        "severity": "P0",
                        "kind": "banned_cliche_ja",
                        "matched": phrase,
                        "line": line,
                        "suggestion": suggestion,
                    }
                )

        for phrase, suggestion in BANNED_EN_PHRASES.items():
            if phrase in low:
                issues.append(
                    {
                        "line_index": idx,
                        "severity": "P0",
                        "kind": "banned_cliche_en",
                        "matched": phrase,
                        "line": line,
                        "suggestion": suggestion,
                    }
                )

        for conn in MECHANICAL_CONNECTORS_ZH:
            if conn in line:
                issues.append(
                    {
                        "line_index": idx,
                        "severity": "P1",
                        "kind": "mechanical_connector",
                        "matched": conn,
                        "line": line,
                        "suggestion": f"删去机械连接词『{conn}』，直接用动作切镜。",
                    }
                )

        cjk_chars = re.findall(r"[\u4e00-\u9fff\u3040-\u30ff]", line)
        if len(cjk_chars) > 22:
            issues.append(
                {
                    "line_index": idx,
                    "severity": "P1",
                    "kind": "breath_overflow",
                    "matched": f"len={len(cjk_chars)}",
                    "line": line,
                    "suggestion": "单句字/假名超过 22 个，缺乏演唱换气口，建议拆分为两句短句。",
                }
            )

    p0_count = sum(1 for x in issues if x["severity"] == "P0")
    p1_count = sum(1 for x in issues if x["severity"] == "P1")
    score = max(0.0, round(100.0 - p0_count * 25.0 - p1_count * 8.0, 1))
    return {
        "passed": p0_count == 0 and score >= 80.0,
        "score": score,
        "p0_count": p0_count,
        "p1_count": p1_count,
        "issues": issues,
    }
