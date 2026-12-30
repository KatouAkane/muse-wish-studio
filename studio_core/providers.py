"""Provider-agnostic BYOK interfaces & Zero-API-Fee ChatGPT Plus Co-Producer Bridge.

Note on Scope (per Commercial Architecture Contract):
- Local zero-cost execution + subscription co-producer bridge are fully active out of the box.
- OpenAI-compatible and remote GPU endpoints require explicit, isolated configuration.
"""

from __future__ import annotations

import asyncio
import hashlib
import time
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

from .models import SectionSpec, WishBlueprint


class TokenMeterHook(Protocol):
    """Optional billing / credit-pack deduction hook for future SaaS or Cloudflare Workers integration."""

    def before_invoke(self, user_token: str, role: str, estimated_units: int) -> bool:
        ...

    def after_invoke(self, user_token: str, role: str, actual_units: int, metadata: dict[str, Any]) -> None:
        ...


@dataclass
class ProviderEndpointConfig:
    provider_id: str = "local_zero_cost"   # local_zero_cost | anthropic_byok | gemini_byok | openai_compat | remote_gpu
    enabled: bool = False
    base_url: str = ""
    api_key_env: str = ""                  # Never store raw secrets in project JSON; reference env or vault
    model_id: str = ""
    effort_tier: str = "medium"
    notes: str = "Interface slot reserved for future BYOK / commercial expansion."

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CloudLLMInterface(ABC):
    """Clean interface slot for external BYOK LLM providers (Gemini API / Anthropic API / OpenAI-Compatible)."""

    @abstractmethod
    def provider_name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def is_configured(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def complete_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        effort_tier: str = "medium",
        max_tokens: int = 1800,
    ) -> dict[str, Any]:
        raise NotImplementedError


class CloudMusicAPIInterface(ABC):
    """Clean interface slot for cloud music generation APIs (e.g., Google Lyria 3.5 / RealTime, MiniMax Music)."""

    @abstractmethod
    def engine_id(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def is_configured(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def generate_audio(self, blueprint: WishBlueprint, output_wav_path: str) -> dict[str, Any]:
        raise NotImplementedError


class RemoteGPUWorkerInterface(ABC):
    """Clean interface slot for remote GPU render nodes (future Colab / Serverless A100 workers)."""

    @abstractmethod
    def worker_status(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    async def submit_render_job(self, payload: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError


_lock = threading.RLock()
_KEYS = {"gpu_url":"MUSEWISH_REMOTE_GPU_URL", "gpu_token":"MUSEWISH_WORKER_TOKEN",
         "llm_url":"OPENAI_BASE_URL", "llm_key":"OPENAI_API_KEY", "llm_model":"OPENAI_MODEL"}


def _path():
    return Path.home()/".musewish"/"providers.json"


def _file_config():
    try:
        p = _path()
        if p.is_symlink() or p.parent.is_symlink() or getattr(p.parent,"is_junction",lambda:False)():
            raise ValueError
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data,dict):
            return data
    except FileNotFoundError:
        return {}
    except (OSError,ValueError):
        pass
    raise ValueError("Provider settings unavailable")


def config():
    data = _file_config()
    # Never send an environment secret to a URL supplied through the UI or vice versa.
    for prefix in ("gpu_", "llm_"):
        group = {k:os.environ.get(v,"") for k,v in _KEYS.items() if k.startswith(prefix)}
        # A standalone worker token can be server-side only. Don't bind it to a saved endpoint.
        if (group.get("gpu_url") if prefix=="gpu_" else any(group.values())):
            data.update(group)
    if data.get("llm_key") and not data.get("llm_url"):
        data["llm_url"] = "https://api.openai.com/v1"
    return data


def endpoint(url):
    try:
        parsed = urlsplit(url)
        if (not re.fullmatch(r"[A-Za-z0-9.:/_-]{1,512}",url) or not parsed.hostname
                or parsed.port == 0 or ".." in url or parsed.netloc.endswith(":")
                or not (parsed.scheme=="https" or parsed.scheme=="http" and parsed.hostname in ("localhost","127.0.0.1"))):
            raise ValueError
    except (ValueError,TypeError):
        raise ValueError("Expected HTTPS or HTTP loopback") from None
    return url.rstrip("/")


def save_config(changes):
    with _lock:
        data = _file_config()
        for key,value in changes.items():
            if key=="tier" and type(value) is int and value in (-1,0,1,2):
                data[key] = value
                continue
            if key not in _KEYS or not isinstance(value,str) or not re.fullmatch(r"[!-~]{0,4096}",value):
                raise ValueError("Invalid provider field")
            if key.endswith("_url"):
                value = endpoint(value) if value else ""
                secret = "gpu_token" if key=="gpu_url" else "llm_key"
                if value!=data.get(key) and not changes.get(secret):
                    data[secret]=""
            data[key]=value
        _write_config(data)
    return provider_status()


def _write_config(data):
    path = _path()
    path.parent.mkdir(mode=0o700,exist_ok=True)
    if os.name=="nt":
        sid = subprocess.check_output(["whoami.exe","/user","/fo","csv","/nh"])
        user = re.search(rb"S-1-[0-9-]+",sid).group().decode()
        subprocess.run(["icacls.exe",str(path.parent),"/inheritance:r","/grant:r",f"*{user}:(OI)(CI)F"],
                       check=True,capture_output=True)
    else:
        path.parent.chmod(0o700)
    with tempfile.NamedTemporaryFile(dir=path.parent,mode="w",encoding="utf8",delete=False) as f:
        json.dump(data,f)
    try:
        os.replace(f.name,path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def local_ffmpeg_config():
    return _file_config().get("ffmpeg")


def save_local_ffmpeg(record):
    with _lock:
        data = _file_config()
        if record is None:
            data.pop("ffmpeg", None)
        else:
            data["ffmpeg"] = record
        _write_config(data)


def provider_status():
    d = config()
    def status(url,key):
        ok = bool(d.get(url) and d.get(key))
        return {"configured":ok,"mask":"sk-****" if ok else ""}
    record = d.get("ffmpeg")
    codecs = record.get("codecs", []) if isinstance(record, dict) else []
    return {"gpu":status("gpu_url","gpu_token"),"llm":status("llm_url","llm_key"),"tier":d.get("tier",-1),
            "ffmpeg": {"source": "local" if record is not None else "path",
                       "codecs": [codec for codec in ("h264_nvenc", "libx264")
                                  if isinstance(codecs, list) and codec in codecs]}}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise RuntimeError("Provider redirect rejected")


class _Transport:
    def __init__(self,url,token):
        if not token or not re.fullmatch(r"[!-~]{1,4096}",token):
            raise ValueError("Provider not configured")
        if not url:
            raise ValueError("Provider not configured")
        self.url = endpoint(url)
        self._token = token
        self.client = urllib.request.build_opener(urllib.request.ProxyHandler({}),_NoRedirect())

    def open(self,req,timeout):
        if not req.full_url.startswith(self.url+"/"):
            raise ValueError("Invalid endpoint")
        req.add_unredirected_header("Authorization","Bearer "+self._token)
        try:
            return self.client.open(req,timeout=timeout)
        except Exception:
            raise RuntimeError("Provider request failed") from None

    def request(self,path,body=None,timeout=8,limit=2<<20):
        req = urllib.request.Request(self.url+path, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type":"application/json"})
        with self.open(req,timeout) as stream:
            data = stream.read(limit+1)
        if len(data)>limit:
            raise ValueError("Provider response too large")
        result = json.loads(data)
        if not isinstance(result,dict):
            raise ValueError("Invalid provider response")
        return result


class OpenAICompatLLMProvider(CloudLLMInterface):
    def provider_name(self):
        return "openai_compat"

    def is_configured(self):
        return provider_status()["llm"]["configured"]

    def _client(self):
        d=config()
        return _Transport(d.get("llm_url",""),d.get("llm_key","")), d.get("llm_model") or "gpt-4o-mini"

    def probe(self):
        client,_ = self._client()
        return isinstance(client.request("/models").get("data"),list)

    async def complete_structured(self,system_prompt,user_prompt,effort_tier="medium",max_tokens=1800):
        client,model = self._client()
        payload = {"model":model,"max_tokens":max_tokens,"response_format":{"type":"json_object"},
                   "messages":[{"role":"system","content":system_prompt},{"role":"user","content":user_prompt}]}
        try:
            response = await asyncio.to_thread(client.request,"/chat/completions",payload,90)
            result = json.loads(response["choices"][0]["message"]["content"])
            if isinstance(result,dict) and client._token not in json.dumps(result):
                return result
        except Exception:
            pass
        raise RuntimeError("Invalid completion")


def read_worker_stream(opener, url, engine, payload, timeout, limit):
    request = urllib.request.Request(url+"/v1/stream/"+engine,
        data=json.dumps(payload,ensure_ascii=False).encode(), headers={"Content-Type":"application/json"})
    deadline = time.monotonic()+timeout
    with opener.open(request,timeout=timeout) as response:
        while time.monotonic()<deadline:
            line = response.readline(65537)
            if line != b"\n":
                if not line or len(line)>65536:
                    raise ValueError("Invalid render header")
                header = json.loads(line)
                break
        else:
            raise TimeoutError
        tracks = {}
        digests = {}
        for spec in header["tracks"]:
            name,size = spec["name"],spec["bytes"]
            if (name not in ("master","vocals","other","drums","bass") or name in tracks
                    or type(size) is not int or not 44<=size<=limit):
                raise ValueError("Invalid track descriptor")
            data = response.read(size)
            if len(data)!=size or hashlib.sha256(data).hexdigest()!=spec["sha256"]:
                raise ValueError("Remote track checksum mismatch")
            tracks[name] = data
            digests[name] = spec["sha256"]
        if response.read(1) or "master" not in tracks:
            raise ValueError("Incomplete render stream")
    return tracks.pop("master"), {"separated_audio":tracks,"audio_sha256":digests.pop("master"),
            "stem_sha256":digests,"dry_vocal":header.get("dry_vocal"),"target_speaker":header.get("target_speaker"),
            "neural_model_checkpoints":header.get("neural_model_checkpoints",[])}


class RemoteGPUWorkerAdapter(RemoteGPUWorkerInterface):
    def __init__(self):
        d = config()
        self.transport = _Transport(d.get("gpu_url",""),d.get("gpu_token",""))

    def worker_status(self):
        h=self.transport.request("/health")
        return {"online":h.get("status")=="ok","vram_total_gb":float(h.get("vram_total_gb") or 0)}

    def shutdown(self):
        return self.transport.request("/v1/shutdown",{}).get("shutdown") is True


    def submit(self,payload):
        from .audio.engine_router import GREEN_ENGINE_CATALOG,MAX_GPU_AUDIO_BYTES
        spec = GREEN_ENGINE_CATALOG[payload["engine"]]
        body = {k:v for k,v in payload.items() if k not in ("engine","guide_wav_path")}
        try:
            result = self.transport.request(spec.endpoint_path,body,600,MAX_GPU_AUDIO_BYTES)
            return {k:result[k] for k in ("audio_base64","audio_sha256","separated_audio","stem_sha256",
                    "dry_vocal","target_speaker","neural_model_checkpoints") if k in result}
        except Exception:
            raise RuntimeError("Remote render failed") from None

    async def submit_render_job(self,payload):
        return await asyncio.to_thread(self.submit,payload)


class UnconfiguredExternalSlot(CloudLLMInterface, CloudMusicAPIInterface, RemoteGPUWorkerInterface):
    """Default lightweight placeholder confirming external paid APIs/Colab are interface-only until configured."""

    def __init__(self, slot_name: str, protocol_hint: str) -> None:
        self._slot_name = slot_name
        self._protocol_hint = protocol_hint

    def provider_name(self) -> str:
        return self._slot_name

    def engine_id(self) -> str:
        return self._slot_name

    def is_configured(self) -> bool:
        return False

    def worker_status(self) -> dict[str, Any]:
        return {
            "slot": self._slot_name,
            "configured": False,
            "mode": "interface_only",
            "hint": self._protocol_hint,
        }

    async def complete_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        effort_tier: str = "medium",
        max_tokens: int = 1800,
    ) -> dict[str, Any]:
        raise RuntimeError(f"External LLM slot '{self._slot_name}' is interface-only (not enabled).")

    async def generate_audio(self, blueprint: WishBlueprint, output_wav_path: str) -> dict[str, Any]:
        raise RuntimeError(f"Cloud music API slot '{self._slot_name}' is interface-only (not enabled).")

    async def submit_render_job(self, payload: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError(f"Remote GPU slot '{self._slot_name}' is interface-only (not enabled).")


@dataclass
class PlusCoProducerBridge:
    """Zero-API-Fee compliant bridge for ChatGPT Plus / external web subscriptions.

    Exports a beat-accurate, stress/rhyme-constrained JSON prompt pack that the user can paste
    into ChatGPT Plus (Medium for idiomatic English lyrics, High for Jazz Tritone reharmonization),
    and validates/imports the returned JSON directly onto the DAW timeline without any API key or cookie scraping.
    """

    @staticmethod
    def export_work_order(
        blueprint: WishBlueprint,
        target_section_id: str | None = None,
        task_mode: str = "english_idiomatic_lyrics_and_jazz_voicing",
    ) -> dict[str, Any]:
        sections = [
            s for s in blueprint.sections if (target_section_id is None or s.id == target_section_id)
        ]
        section_constraints = []
        for sec in sections:
            note_counts_per_bar: dict[int, int] = {}
            for n in sec.melody_notes:
                bar_idx = int(float(n.get("beat", 0.0)) // blueprint.beats_per_bar())
                note_counts_per_bar[bar_idx] = note_counts_per_bar.get(bar_idx, 0) + 1
            section_constraints.append(
                {
                    "section_id": sec.id,
                    "kind": sec.kind,
                    "bars": sec.bars,
                    "energy": sec.energy,
                    "current_chords": [c.get("symbol", "C") for c in sec.chords],
                    "melody_note_count": len(sec.melody_notes),
                    "notes_per_bar": note_counts_per_bar,
                    "current_lyrics": sec.lyrics_lines,
                }
            )

        recommended_effort = (
            "Medium (natural idiomatic phrasing, avoid over-symmetric AI clichés)"
            if "lyrics" in task_mode
            else "High (strict voice-leading & tritone/extended chord math)"
        )
        prompt_text = (
            "You are co-producing a song in MuseWish Studio.\n"
            f"Recommended ChatGPT Plus Effort Slider: {recommended_effort}\n"
            f"Song Wish: {blueprint.wish_text}\n"
            f"Key & Tempo: {blueprint.key_root} {blueprint.scale_mode}, {blueprint.bpm} BPM, lang={blueprint.language_mode}\n"
            "Rules:\n"
            "1. Keep concrete everyday imagery; NEVER use banned AI clichés (neon lights, shadows in the night, echoes of time, 命运的齿轮, 霓虹闪烁).\n"
            "2. Match syllable/Mora counts to the melody capacity of each section and place stressed English syllables on strong beats (Beats 1 & 3).\n"
            "3. Return ONLY valid JSON matching `patch_schema` below so MuseWish Studio can import it directly.\n\n"
            + json.dumps(
                {
                    "task_mode": task_mode,
                    "section_constraints": section_constraints,
                    "patch_schema": {
                        "sections": [
                            {
                                "section_id": "string (must match section_constraints)",
                                "chord_symbols": ["optional list of updated chord symbols e.g. Fmaj9, E7alt, Am9"],
                                "lyrics_lines": ["updated lyric lines matching bar phrasing"],
                            }
                        ]
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return {
            "recommended_model": "ChatGPT Plus Web",
            "recommended_effort": recommended_effort,
            "task_mode": task_mode,
            "prompt_to_copy": prompt_text,
            "section_ids": [s.id for s in sections],
        }

    @staticmethod
    def apply_imported_patch(blueprint: WishBlueprint, patch_payload: dict[str, Any]) -> list[str]:
        """Safely applies an imported JSON patch onto unlocked sections, returning modified section IDs."""
        updated_ids: list[str] = []
        sec_map: dict[str, SectionSpec] = {s.id: s for s in blueprint.sections}
        for item in patch_payload.get("sections", []):
            sid = str(item.get("section_id", ""))
            sec = sec_map.get(sid)
            if not sec or sec.locked:
                continue
            if isinstance(item.get("lyrics_lines"), list) and item["lyrics_lines"]:
                sec.lyrics_lines = [str(line).strip() for line in item["lyrics_lines"] if str(line).strip()]
            if isinstance(item.get("chord_symbols"), list) and item["chord_symbols"]:
                syms = [str(cs).strip() for cs in item["chord_symbols"] if str(cs).strip()]
                for idx, chord_obj in enumerate(sec.chords):
                    chord_obj["symbol"] = syms[idx % len(syms)]
            updated_ids.append(sid)
        return updated_ids
