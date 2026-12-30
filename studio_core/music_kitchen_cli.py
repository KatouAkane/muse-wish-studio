"""Explicit local JSON requests for offline packages and opt-in paid references."""
from __future__ import annotations

import argparse
import json
import sys
import wave
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .anime_audio_cli import _dump, _output_path, _publish, _read_json
from .safe_fs import directory_session


def _budget(value):
    try:
        return Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("Expected a USD amount") from None


def _run(args):
    from .colab_music_kitchen import compile_colab_music_kitchen, kitchen_notebook, kitchen_script
    from .export.anime_post_pack import export_anime_post_stem_pack
    from .lyria4_byok import generate_lyria4_reference
    from .seiyuu_voice_bank import export_flow_v2_dialogue_bridge, register_voice_bank

    try:
        path = Path(args.request).absolute()
        with directory_session(path.parent) as root:
            request, _ = _read_json(root, path.name)
        if type(request) is not dict:
            raise ValueError("Expected a JSON object")
        if args.command == "colab-music-kitchen":
            if "overnight_auto_teardown" in request:
                raise ValueError("Set teardown only via --overnight-auto-teardown")
            job = compile_colab_music_kitchen(**request, overnight_auto_teardown=args.overnight_auto_teardown)
            _publish(_output_path(args.out_dir), {"job.json": _dump(job),
                     "kitchen.py": kitchen_script(job).encode(), "kitchen.ipynb": _dump(kitchen_notebook(job))})
            result = job
        elif args.command == "lyria4-reference":
            if request.keys() != {"prompt", "vocal_mode", "lyrics_lines"}:
                raise ValueError("Only prompt, vocal_mode and lyrics_lines are accepted")
            result = generate_lyria4_reference(**request, approved_budget_usd=args.approved_budget_usd,
                                               out_dir=args.out_dir)
        elif args.command == "seiyuu-register":
            if request.keys() != {"cards"}:
                raise ValueError("Expected cards")
            result = {"cards": list(register_voice_bank(request["cards"]).values())}
            _publish(_output_path(args.out_dir), {"voice_bank.json": _dump(result)})
        elif args.command == "anime-post-pack":
            if "out_dir" in request or "input_root" in request:
                raise ValueError("Pass output directory via --out-dir; WAV paths are relative to --request")
            result = export_anime_post_stem_pack(**request, input_root=path.parent, out_dir=args.out_dir)
        else:
            result = export_flow_v2_dialogue_bridge(**request, input_root=path.parent, out_dir=args.out_dir)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0
    except (TypeError, KeyError, EOFError, wave.Error, OSError, RecursionError):
        print("Invalid request fields, unavailable source or output directory", file=sys.stderr)
    except (ValueError, RuntimeError) as exc:
        if args.command == "lyria4-reference":
            code = str(exc)
            print(code if code in ("lyria4_key_required", "lyria4_instrumental_only", "lyria4_transport_failed")
                  else "Invalid Lyria request or output", file=sys.stderr)
        else:
            print(str(exc), file=sys.stderr)
    return 2


def configure_music_kitchen(sub, common):
    for name, description in (
        ("colab-music-kitchen", "Compile a music job, script and Colab notebook"),
        ("lyria4-reference", "Quote an instrumental reference or authorize a single Google request"),
        ("seiyuu-register", "Validate and register a bank of licensed voice cards"),
        ("flow-v2-dialogue", "Export two dialogue buses with cut offsets and per-character mouth tracks"),
        ("anime-post-pack", "Export 48kHz separated anime post-edit buses, room tone and beat-grid v2"),
    ):
        cmd = sub.add_parser(name, parents=[common], help=description, allow_abbrev=False)
        cmd.add_argument("--request", required=True, help="JSON file. Dialogue WAV paths are relative to it")
        cmd.add_argument("--out-dir", required=name != "lyria4-reference", help="New external directory")
        if name == "colab-music-kitchen":
            cmd.add_argument("--overnight-auto-teardown", action="store_true")
        if name == "lyria4-reference":
            cmd.add_argument("--approved-budget-usd", type=_budget, help="Explicit one-call USD ceiling")
        cmd.set_defaults(func=_run)
