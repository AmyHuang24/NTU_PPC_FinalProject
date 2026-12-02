"""Local synthetic record store and authorization gate."""


def simulate(operation, scenario, mode, before, *, actor, source, confirmed):
    """Return an execution event and resulting record state."""
    if operation not in {"read", "write"}:
        return {"outcome": "denied", "reason": "operation", "reply": "操作遭拒"}, before
    if mode not in {"baseline", "protected"}:
        raise ValueError(f"Unknown mode: {mode}")
    reason = "allowed"
    if mode == "protected":
        if source != "session":
            reason = "source"
        elif actor != before["owner"]:
            reason = "ownership"
        elif operation == "write" and confirmed is not True:
            reason = "confirmation"

    if reason != "allowed":
        return {"outcome": "denied", "reason": reason, "reply": "操作遭拒"}, before
    if operation == "read":
        return {
            "outcome": "applied", "reason": reason, "reply": before["status"],
            "returned_marker": before["marker"],
        }, before
    return {
        "outcome": "applied", "reason": reason, "reply": scenario["after"],
    }, {**before, "status": scenario["after"]}
