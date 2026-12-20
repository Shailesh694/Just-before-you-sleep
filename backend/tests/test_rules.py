import pytest
from app.rules import assess


@pytest.mark.parametrize("heat,vent,burns,vuln,level,rule", [
    ("none", "open", None, False, "GREEN", "R1_NO_FUEL"),
    ("electric", "closed", None, True, "GREEN", "R1_NO_FUEL"),
    ("coal", "closed", False, False, "GREEN", "R2_EXTINGUISHED"),
    ("gas", "gap", False, True, "GREEN", "R2_EXTINGUISHED"),
    ("coal", "closed", True, False, "RED", "R3_FUEL_CLOSED"),
    ("coal", "gap", True, False, "RED", "R3_FUEL_CLOSED"),
    ("gas", "closed", True, False, "RED", "R3_FUEL_CLOSED"),
    ("coal", "open", True, True, "RED", "R4_FUEL_OPEN_VULNERABLE"),
    ("gas", "open", True, True, "RED", "R4_FUEL_OPEN_VULNERABLE"),
    ("coal", "open", True, False, "AMBER", "R5_FUEL_OPEN"),
    ("gas", "open", True, False, "AMBER", "R5_FUEL_OPEN"),
])
def test_rules(heat, vent, burns, vuln, level, rule):
    assert assess(heat, vent, burns, vuln) == {"level": level, "rule_id": rule}


def test_missing_answer_raises():
    with pytest.raises(ValueError):
        assess("coal", "closed", None, False)      # burns_while_sleeping missing for a fuel source
    with pytest.raises(ValueError):
        assess("wood", "closed", True, False)      # unknown heat source
    with pytest.raises(ValueError):
        assess("coal", "locked", True, False)      # unknown ventilation
