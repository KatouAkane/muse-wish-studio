"""Single-request project commit worker. The supervisor contains its lifetime."""

import json
import sys

from backend._project_transactions import execute
from backend.project_store import LockedSectionError, RevisionConflictError


def main() -> None:
    try:
        result = {"result": execute(json.load(sys.stdin))}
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
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
