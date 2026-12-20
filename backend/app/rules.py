"""Safety rules. Pure function. No AI decides risk. See SPEC.md section 4."""

HEAT = ("coal", "gas", "electric", "none")   # coal = angithi / coal / charcoal / wood, gas = LPG or gas heater
VENT = ("open", "gap", "closed")
FUEL = ("coal", "gas")


def assess(heat_source, ventilation, burns_while_sleeping, vulnerable):
    """Return {"level": GREEN|AMBER|RED, "rule_id": str}. Raises ValueError on missing/invalid input."""
    if heat_source not in HEAT:
        raise ValueError(f"heat_source must be one of {HEAT}")
    if ventilation not in VENT:
        raise ValueError(f"ventilation must be one of {VENT}")
    if not isinstance(vulnerable, bool):
        raise ValueError("vulnerable must be True/False")
    if heat_source in FUEL and not isinstance(burns_while_sleeping, bool):
        raise ValueError("burns_while_sleeping must be True/False for coal/gas")

    if heat_source in ("none", "electric"):
        return {"level": "GREEN", "rule_id": "R1_NO_FUEL"}
    if not burns_while_sleeping:
        return {"level": "GREEN", "rule_id": "R2_EXTINGUISHED"}
    if ventilation in ("closed", "gap"):
        return {"level": "RED", "rule_id": "R3_FUEL_CLOSED"}
    if vulnerable:
        return {"level": "RED", "rule_id": "R4_FUEL_OPEN_VULNERABLE"}
    return {"level": "AMBER", "rule_id": "R5_FUEL_OPEN"}
