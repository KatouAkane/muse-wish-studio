"""Advance the elapsed time of real preparation leases in a temporary project store."""
from backend._project_transactions import read_json, write_json
from studio_core.safe_fs import directory_session, session_lock


def age_leases(store, project_id, seconds=31):
    key = project_id.casefold()
    with directory_session(store.control_dir) as control, session_lock(control, key + ".lock", create=False):
        state = read_json(control, key + ".json")
        if not state.get("leases"):
            raise AssertionError("No live preparation lease")
        for lease in state["leases"].values():
            lease["started"] -= seconds
            lease["expires"] -= seconds
        write_json(control, key + ".json", state)

