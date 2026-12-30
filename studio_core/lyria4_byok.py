"""Single-turn instrumental references via Google's v1beta Interactions API."""
from __future__ import annotations

import base64
import hashlib
import http.client
import io
import json
import math
import os
import wave
from contextlib import closing, suppress
from decimal import Decimal

from .anime_audio_cli import _dump, _output_path
from .safe_fs import directory_session, write_session_file

_MAX_AUDIO = 64 << 20
_MAX_RESPONSE = 96 << 20

FLOW_MUSIC_POOL_INFO: dict[str, object] = {
    "credit_pool": "flow_music_independent",
    "distinct_from_flow_video_credits": True,
    "billing_channels": ("google_flow_music", "google_v1beta_interactions_byok"),
    "recommended_role": "instrumental_and_bgm",
    "empirical_routing": {
        "vocal_guitar_op_ed_master": "yue2_3b",
        "instrumental_and_bgm": "flow_music_lyria4",
        "local_or_fast_drafts": "ace_step_1_5",
    },
}


def flow_music_pool_info() -> dict[str, object]:
    """Return a detached copy of Flow Music (Lyria 4) independent credit-pool metadata."""
    return {
        "credit_pool": FLOW_MUSIC_POOL_INFO["credit_pool"],
        "distinct_from_flow_video_credits": FLOW_MUSIC_POOL_INFO["distinct_from_flow_video_credits"],
        "billing_channels": list(FLOW_MUSIC_POOL_INFO["billing_channels"]),
        "recommended_role": FLOW_MUSIC_POOL_INFO["recommended_role"],
        "empirical_routing": dict(FLOW_MUSIC_POOL_INFO["empirical_routing"]),
    }


def estimate_lyria4_cost(calls: int, unit_price_usd: float = 0.10) -> float:
    if (type(calls) is not int or calls < 1 or type(unit_price_usd) not in (int, float)
            or not 0 < unit_price_usd < math.inf):
        raise ValueError("Invalid Lyria quote")
    cost = float(calls * Decimal(str(unit_price_usd)))
    if not math.isfinite(cost):
        raise ValueError("Lyria quote overflow")
    return cost


def _google(payload: dict, api_key: str) -> bytes:
    # Fixed host, no redirects, URL credentials, HTTP debugging or paid retries.
    with closing(http.client.HTTPSConnection("generativelanguage.googleapis.com", timeout=300)) as client:
        client.set_debuglevel(0)
        client.request("POST", "/v1beta/interactions", json.dumps(payload).encode(),
                       {"Content-Type": "application/json", "Api-Revision": "2026-05-20",
                        "x-goog-api-key": api_key})
        with client.getresponse() as response:
            if response.status != 200:
                raise ValueError("Lyria request rejected")
            body = response.read(_MAX_RESPONSE + 1)
    if len(body) > _MAX_RESPONSE:
        raise ValueError("Oversized Lyria response")
    audio, = [part["data"] for step in json.loads(body)["steps"] if step["type"] == "model_output"
              for part in step["content"] if part["type"] == "audio"]
    return base64.b64decode(audio, validate=True)


def _audio_extension(data: bytes) -> str:
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        with wave.open(io.BytesIO(data), "rb") as wav:
            n = wav.getnframes()
            if (n and wav.getnchannels() in (1, 2) and 8000 <= wav.getframerate() <= 96000
                    and len(wav.readframes(n)) == n * wav.getsampwidth() * wav.getnchannels()):
                return "wav"
    # Skip a bounded ID3v2 tag and check the MPEG Layer III frame header.
    pos = 0
    if data.startswith(b"ID3") and len(data) >= 10 and max(data[6:10]) < 128:
        pos = 10
        for shift, value in zip((21, 14, 7, 0), data[6:10]):
            pos += value << shift
    if pos + 4 <= len(data) and data[pos] == 255 and data[pos + 1] & 0xE6 == 0xE2:
        version = (data[pos + 1] >> 3) & 3
        bitrate_index, rate_index = data[pos + 2] >> 4, (data[pos + 2] >> 2) & 3
        if version != 1 and 1 <= bitrate_index <= 14 and rate_index != 3:
            rates = (44100, 48000, 32000)
            kbps = ((32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
                    if version == 3 else (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160))
            rate = rates[rate_index] // {3: 1, 2: 2, 0: 4}[version]
            length = (144000 if version == 3 else 72000) * kbps[bitrate_index-1] // rate
            if pos + length + ((data[pos + 2] >> 1) & 1) <= len(data):
                return "mp3"
    raise ValueError("Invalid Lyria audio")


def _request(prompt, transport):
    keys = [os.environ[name] for name in ("GOOGLE_LYRIA_API_KEY", "GEMINI_API_KEY") if os.environ.get(name)]
    if not keys:
        raise ValueError("lyria4_key_required")
    payload = {"model": "lyria-4", "store": False,
               "input": f"{prompt}\nInstrumental only. No voices, vocals, singing or lyrics."}
    try:
        if not any(key in prompt for key in keys):
            data = transport(payload, keys[0])
            if (type(data) is bytes and 0 < len(data) <= _MAX_AUDIO
                    and not any(key.encode() in data for key in keys)):
                return data, _audio_extension(data)
    except Exception:
        # Discard untrusted exception text, traceback and implicit exception context.
        pass
    finally:
        keys.clear()
        data = None
    raise RuntimeError("lyria4_transport_failed")


def generate_lyria4_reference(prompt: str, *, vocal_mode: str, lyrics_lines, out_dir=None,
                              approved_budget_usd=None, transport=None) -> dict:
    """One explicit approval authorizes at most one call. Transport returns WAV/MP3 bytes."""
    if vocal_mode != "instrumental" or type(lyrics_lines) is not list or lyrics_lines:
        raise ValueError("lyria4_instrumental_only")
    if type(prompt) is not str or not prompt.strip() or len(prompt) > 4096:
        raise ValueError("Invalid Lyria prompt")
    quote = {"model": "lyria-4", "role": "instrumental_reference",
             "credit_pool": str(FLOW_MUSIC_POOL_INFO["credit_pool"]),
             "calls": 1, "estimated_usd": estimate_lyria4_cost(1)}
    if (type(approved_budget_usd) not in (int, float, Decimal)
            or not Decimal(str(approved_budget_usd)).is_finite()
            or Decimal(str(approved_budget_usd)) < Decimal(str(quote["estimated_usd"]))):
        return {**quote, "status": "approval_required"}
    if not out_dir:
        raise ValueError("Provide a new output directory before approving")
    out = _output_path(out_dir)
    # Reserve a fresh, pinned destination before incurring a charge.
    with directory_session(out.parent) as parent:
        identity = None
        try:
            with parent.new_directory(out.name) as dest:
                identity = dest.identity
                data, ext = _request(prompt, _google if transport is None else transport)
                name = "instrumental_reference." + ext
                receipt = {**quote, "status": "ok", "file": name,
                           "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
                write_session_file(dest, name, lambda fh: fh.write(data))
                write_session_file(dest, "receipt.json", lambda fh: fh.write(_dump(receipt)))
                return receipt
        except Exception:
            # Remove an empty reservation only. Preserve paid audio if receipt I/O failed.
            if identity is not None:
                with suppress(ValueError, OSError):
                    parent.remove(out.name, expected=identity)
            raise
