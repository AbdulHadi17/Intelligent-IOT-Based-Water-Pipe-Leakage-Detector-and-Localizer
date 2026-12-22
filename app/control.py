from dataclasses import dataclass
from typing import Dict


@dataclass
class ValveAction:
    valve: str
    action: str
    reason: str


def decide_action(
    ranked_segments: list[Dict],
    network,
    manual_override: bool = False,
) -> ValveAction | None:
    if manual_override or not ranked_segments:
        return None
    top = ranked_segments[0]
    if not top.get("anomaly", False) or not top.get("critical", False) or top["confidence"] < 0.90:
        return None

    segment = top["segment"]
    valve = "V_MAIN"
    if segment in ("S5", "S6"):
        valve = "V_A"
    elif segment in ("S7", "S8"):
        valve = "V_B"
    elif segment in ("S9", "S10"):
        valve = "V_C"

    if valve in network.closed_valves:
        return None
    network.set_valve(valve, True)
    return ValveAction(valve, "closed", f"critical leak isolated on {segment}")

