"""Per-entity lifecycles: canonical projection, transitions, required fields, terminal flags."""
from __future__ import annotations
from .errors import IllegalTransition, ValidationFailed

# entity -> {states, transitions{from:[to]}, required{to:[fields]}, terminal:[...]}
LIFECYCLES: dict[str, dict] = {
    "incident": {
        "states": ["new", "assigned", "in_progress", "on_hold", "resolved", "closed", "cancelled"],
        "transitions": {"new": ["assigned", "in_progress", "cancelled"],
                        "assigned": ["in_progress", "on_hold", "resolved", "cancelled"],
                        "in_progress": ["on_hold", "resolved", "cancelled"],
                        "on_hold": ["in_progress", "resolved", "cancelled"],
                        "resolved": ["closed", "in_progress"], "closed": [], "cancelled": []},
        "required": {"on_hold": ["hold_reason"], "resolved": ["closure_code", "closure_notes"],
                     "closed": ["closure_code"], "cancelled": ["closure_notes"]},
        "terminal": ["closed", "cancelled"]},
    "problem": {
        "states": ["new", "assess", "root_cause", "known_error", "resolved", "closed", "cancelled"],
        "transitions": {"new": ["assess", "cancelled"], "assess": ["root_cause", "cancelled"],
                        "root_cause": ["known_error", "resolved", "cancelled"],
                        "known_error": ["resolved", "cancelled"], "resolved": ["closed", "root_cause"],
                        "closed": [], "cancelled": []},
        "required": {"resolved": ["closure_code", "closure_notes"], "known_error": ["workaround"]},
        "terminal": ["closed", "cancelled"]},
    "known_error": {
        "states": ["new", "published", "resolved", "closed"],
        "transitions": {"new": ["published"], "published": ["resolved"], "resolved": ["closed"], "closed": []},
        "required": {"published": ["workaround"]}, "terminal": ["closed"]},
    "change": {
        "states": ["new", "assess", "authorize", "scheduled", "implement", "review", "closed", "cancelled"],
        "transitions": {"new": ["assess", "cancelled"], "assess": ["authorize", "cancelled"],
                        "authorize": ["scheduled", "cancelled"], "scheduled": ["implement", "cancelled"],
                        "implement": ["review", "cancelled"], "review": ["closed"], "closed": [], "cancelled": []},
        "required": {"authorize": ["risk", "planned_start", "planned_end"],
                     "implement": ["implementation_plan", "backout_plan"],
                     "closed": ["closure_code", "closure_notes"]},
        "terminal": ["closed", "cancelled"]},
    "release": {
        "states": ["new", "planned", "build", "test", "deploy", "closed", "cancelled"],
        "transitions": {"new": ["planned", "cancelled"], "planned": ["build", "cancelled"],
                        "build": ["test"], "test": ["deploy", "build"], "deploy": ["closed"],
                        "closed": [], "cancelled": []},
        "required": {"deploy": ["planned_start"]}, "terminal": ["closed", "cancelled"]},
    "task": {
        "states": ["new", "in_progress", "on_hold", "completed", "cancelled"],
        "transitions": {"new": ["in_progress", "cancelled"], "in_progress": ["on_hold", "completed", "cancelled"],
                        "on_hold": ["in_progress", "cancelled"], "completed": [], "cancelled": []},
        "required": {}, "terminal": ["completed", "cancelled"]},
    "service_request": {
        "states": ["new", "in_progress", "fulfilled", "closed", "cancelled"],
        "transitions": {"new": ["in_progress", "cancelled"], "in_progress": ["fulfilled", "cancelled"],
                        "fulfilled": ["closed"], "closed": [], "cancelled": []},
        "required": {}, "terminal": ["closed", "cancelled"]},
    "requested_item": {
        "states": ["new", "in_progress", "fulfilled", "closed", "cancelled"],
        "transitions": {"new": ["in_progress", "cancelled"], "in_progress": ["fulfilled", "cancelled"],
                        "fulfilled": ["closed"], "closed": [], "cancelled": []},
        "required": {}, "terminal": ["closed", "cancelled"]},
    "fulfillment_task": {
        "states": ["new", "in_progress", "completed", "cancelled"],
        "transitions": {"new": ["in_progress", "cancelled"], "in_progress": ["completed", "cancelled"],
                        "completed": [], "cancelled": []},
        "required": {}, "terminal": ["completed", "cancelled"]},
    "approval": {
        "states": ["requested", "approved", "rejected", "not_required", "cancelled"],
        "transitions": {"requested": ["approved", "rejected", "not_required", "cancelled"],
                        "approved": [], "rejected": [], "not_required": [], "cancelled": []},
        "required": {"rejected": ["comments"]}, "terminal": ["approved", "rejected", "not_required", "cancelled"]},
    "knowledge_article": {
        "states": ["draft", "review", "published", "archived"],
        "transitions": {"draft": ["review"], "review": ["published", "draft"],
                        "published": ["archived"], "archived": []},
        "required": {}, "terminal": ["archived"]},
}


def allowed_transitions(entity: str, current: str | None) -> list[str]:
    lc = LIFECYCLES.get(entity)
    if not lc or current is None:
        return list(lc["states"]) if lc else []
    return list(lc["transitions"].get(current, []))


def validate_transition(entity: str, current: str | None, target: str, record: dict) -> None:
    lc = LIFECYCLES.get(entity)
    if not lc:
        raise ValidationFailed(f"no lifecycle defined for entity {entity!r}", entity=entity)
    if target not in lc["states"]:
        raise IllegalTransition(f"{target!r} is not a {entity} state; states={lc['states']}",
                                entity=entity, extra={"allowed": allowed_transitions(entity, current)})
    if current is not None and current != target and target not in lc["transitions"].get(current, []):
        raise IllegalTransition(
            f"{entity} cannot move {current} -> {target}; allowed={allowed_transitions(entity, current)}"
            + (" (terminal/irreversible)" if current in lc["terminal"] else ""),
            entity=entity, extra={"allowed": allowed_transitions(entity, current), "from": current, "to": target})
    missing = [f for f in lc["required"].get(target, []) if not record.get(f)]
    if missing:
        raise ValidationFailed(f"transition to {target} requires fields {missing}",
                               entity=entity, extra={"missing_fields": missing})
