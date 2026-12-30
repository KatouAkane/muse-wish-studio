"""Isolated project commit worker. The supervisor contains its lifetime."""

import json
import sys

from backend._project_transactions import execute
from backend.project_store import LockedSectionError, RevisionConflictError


def _response(data: bytes) -> bytes:
    try:
        result = {"result": execute(json.loads(data))}
    except LockedSectionError as exc:
        result = {"error": "locked", "message": str(exc), "current_revision": exc.current_revision}
    except RevisionConflictError as exc:
        result = {"error": "conflict", "message": str(exc), "current_revision": exc.current_revision}
    except FileExistsError as exc:
        result = {"error": "exists", "message": str(exc)}
    except FileNotFoundError as exc:
        result = {"error": "missing", "message": str(exc)}
    except TimeoutError as exc:
        result = {"error": "busy", "message": str(exc)}
    except ValueError as exc:
        result = {"error": "invalid", "message": str(exc)}
    except OSError as exc:
        result = {"error": "io", "message": str(exc)}
    return json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def main() -> None:
    if sys.argv[1:] == ["--stream"]:
        for line in sys.stdin.buffer:
            sys.stdout.buffer.write(_response(line) + b"\n")
            sys.stdout.buffer.flush()
    else:
        sys.stdout.buffer.write(_response(sys.stdin.buffer.read()))


if __name__ == "__main__":
    main()
