"""App-bound private browser audition; never lists user banks or paths."""
import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from studio_core.audio.user_sample_registry import INSTRUMENT_ID, MAX_ROUND, UserRegionBusy

_PRIVATE = {
    "Cache-Control": "private, no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}
_UINT = re.compile(r"(?:0|[1-9][0-9]{0,4})")


def register_user_region_route(router: APIRouter, registry, local_settings) -> None:
    @router.get("/api/samples/user-region", dependencies=[Depends(local_settings)])
    def sample_user_region(request: Request):
        if (request.headers.get("x-musewish-user-sample") != "1"
                or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"):
            raise HTTPException(403, "Private audition is local only", headers=_PRIVATE)
        # Request values are never reflected by a validation exception.
        if len(request.scope.get("query_string", b"")) > 160:
            raise HTTPException(422, "Invalid audition selector", headers=_PRIVATE)
        pairs = request.query_params.multi_items()
        args = dict(pairs)
        keys = {"instrument", "key", "velocity", "rr"}
        if (len(pairs) != 4 or args.keys() != keys or not INSTRUMENT_ID.fullmatch(args["instrument"])
                or not all(_UINT.fullmatch(args[k]) for k in ("key", "velocity", "rr"))):
            raise HTTPException(422, "Invalid audition selector", headers=_PRIVATE)
        key, velocity, seq = (int(args[k]) for k in ("key", "velocity", "rr"))
        if not (0 <= key <= 127 and 1 <= velocity <= 127 and 0 <= seq <= MAX_ROUND):
            raise HTTPException(422, "Invalid audition selector", headers=_PRIVATE)
        try:
            period, audio = registry.select(args["instrument"], key, velocity, seq)
        except UserRegionBusy:
            raise HTTPException(429, "Private audition is busy", headers=_PRIVATE) from None
        except (OSError, RuntimeError, ValueError, KeyError, OverflowError):
            raise HTTPException(404, "No matching audition sample", headers={
                **_PRIVATE, "X-MuseWish-Period": "1",
            }) from None
        headers = {**_PRIVATE, "X-MuseWish-Period": str(period)}
        if audio is None:
            raise HTTPException(404, "No matching audition sample", headers=headers)
        headers.update({
            "X-MuseWish-Center": str(audio.center),
            "X-MuseWish-Rate": str(audio.rate),
            "X-MuseWish-Frames": str(audio.frames),
            "X-MuseWish-Loop-Start": str(audio.loop_start),
            "X-MuseWish-Loop-End": str(audio.loop_end),
        })
        return Response(audio.wav, media_type="audio/wav", headers=headers)
