"""MuseWish Studio Core SDK — MIT Clean-Room AI Music & White-Box Arrangement Engine."""

from .models import (
    LyricToken,
    QAReport,
    SectionSpec,
    SongProject,
    StyleDNA,
    TrackMixSpec,
    WishBlueprint,
)

__version__ = "4.0.0"
__license__ = "MIT"


def __getattr__(name):
    if name == "run_audio_qa_gate":
        from .audio_qa_gate import run_audio_qa_gate

        return run_audio_qa_gate
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "LyricToken",
    "SectionSpec",
    "TrackMixSpec",
    "StyleDNA",
    "WishBlueprint",
    "QAReport",
    "SongProject",
    "run_audio_qa_gate",
]
