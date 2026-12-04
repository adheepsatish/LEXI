from time import monotonic
from core.schemas import UiCommand


def validate(cmd, state, screen, cfg, cards, zones, actions):
    age = monotonic() - cmd.timestamp
    if not 0 <= age <= cfg.command_max_age_s:
        return "Expired command"
    if not 0 <= monotonic() - state.timestamp <= cfg.state_max_age_s:
        return "Stale game state"
    if isinstance(cmd, UiCommand):
        spec = actions.get(cmd.action)
        if not spec:
            return "Unknown UI action"
        allowed = spec["screens"]
        screen_name = "match" if screen == "battle" else screen
        if not ({screen, screen_name, "any", "*", "all"} & set(allowed)) or screen == "unknown":
            return "Wrong screen"
        if cmd.number is None and spec["number"] == "required":
            return "Number required"
        if cmd.number is not None and (spec["number"] == "none" or
                type(cmd.number) is not int or not 1 <= cmd.number <= (spec.get("max_number") or 8)):
            return "Invalid number"
        return None
    if not state.match_active or screen not in ("match", "battle"):
        return "Match inactive"
    card = next((c for c in state.hand if c.name == cmd.card), None)
    if not card or cmd.card not in cards:
        return "Card not in hand"
    if state.elixir is None:
        return "Elixir unknown"
    if card.cost > state.elixir:
        return "Insufficient elixir"
    if cmd.location not in zones or (cmd.location.endswith("_tower") and cards[cmd.card]["type"] != "spell"):
        return "Illegal target"
    return None
