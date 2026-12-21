import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "filter_plugins"))
from vlan_compare import vlan_drift  # noqa: E402

INTENDED = [{"vlan_id": 10, "name": "USERS"}, {"vlan_id": 20, "name": "VOICE"}]


def test_compliant_switch():
    current = [{"vlan_id": 1, "name": "default"}, *INTENDED]
    assert vlan_drift(current, INTENDED)["compliant"] is True


def test_default_vlans_are_ignored():
    current = INTENDED + [{"vlan_id": v, "name": "x"} for v in (1, 1002, 1003, 1004, 1005)]
    assert vlan_drift(current, INTENDED)["extra"] == []


def test_missing_extra_and_misnamed():
    current = [{"vlan_id": 10, "name": "users"}, {"vlan_id": 666, "name": "TEST"}]
    d = vlan_drift(current, INTENDED)
    assert d["missing"] == [{"vlan_id": 20, "name": "VOICE"}]
    assert d["extra"] == [{"vlan_id": 666, "name": "TEST"}]
    assert d["name_mismatch"] == [{"vlan_id": 10, "expected": "USERS", "actual": "users"}]
    assert d["compliant"] is False


def test_vlan_ids_given_as_strings_still_match():
    current = [{"vlan_id": "10", "name": "USERS"}, {"vlan_id": "20", "name": "VOICE"}]
    assert vlan_drift(current, INTENDED)["compliant"] is True


def test_empty_switch_reports_everything_missing():
    assert len(vlan_drift([], INTENDED)["missing"]) == 2
