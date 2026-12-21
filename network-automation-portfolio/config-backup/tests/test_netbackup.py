import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import netbackup as nb  # noqa: E402


def test_volatile_lines_do_not_count_as_changes():
    old = "Building configuration...\n! Last configuration change at 09:00\nhostname sw1\n"
    new = "Building configuration...\n! Last configuration change at 17:30\nhostname sw1\n"
    assert nb.config_diff(old, new, "sw1") == []


def test_real_change_is_detected():
    diff = nb.config_diff("hostname sw1\nvlan 10\n", "hostname sw1\nvlan 10\nvlan 20\n", "sw1")
    assert "+vlan 20" in diff


@pytest.mark.parametrize("line, secret", [
    ("enable secret 9 $9$abc", "$9$abc"),
    ("snmp-server community PUBLIC RO", "PUBLIC"),
    (" pre-shared-key MySharedKey", "MySharedKey"),
    ('set protocols bgp group X authentication-key "$9$abc"', "$9$abc"),
    ("username bob password 0 hunter2", "hunter2"),
])
def test_secrets_are_masked_in_diffs(line, secret):
    masked = nb.mask_secrets(line)
    assert "<masked>" in masked
    assert secret not in masked


def test_unsupported_platform_is_rejected():
    with pytest.raises(ValueError, match="unsupported platform"):
        nb.Device(name="x", host="1.1.1.1", platform="hp_procurve_typo")


def test_backup_flow_new_unchanged_changed(tmp_path):
    configs = iter(["hostname sw1\n", "hostname sw1\n", "hostname sw1\nvlan 30\n"])
    device = nb.Device(name="sw1", host="10.0.0.1", platform="cisco_ios")
    fetch = lambda d: next(configs)  # noqa: E731

    assert nb.backup_device(device, tmp_path, fetch).status == "NEW"
    assert nb.backup_device(device, tmp_path, fetch).status == "UNCHANGED"
    changed = nb.backup_device(device, tmp_path, fetch)
    assert changed.status == "CHANGED"
    assert "+vlan 30" in changed.diff
    # three snapshots kept, none overwritten, plus latest.cfg and one diff file
    assert len(list((tmp_path / "sw1").glob("sw1_*.cfg"))) == 3
    assert len(list((tmp_path / "sw1").glob("*.diff"))) == 1


def test_failed_device_does_not_stop_the_run(tmp_path):
    def fetch(d):
        if d.name == "bad":
            raise TimeoutError("connection timed out")
        return "hostname good\n"

    devices = [nb.Device("good", "10.0.0.1", "cisco_ios"), nb.Device("bad", "10.0.0.2", "arista_eos")]
    results = {r.device: r for r in nb.run(devices, tmp_path, fetch, workers=2)}
    assert results["good"].status == "NEW"
    assert results["bad"].status == "FAILED"
    assert "timed out" in results["bad"].error


def test_demo_inventory_loads():
    devices = nb.load_inventory(nb.DEMO_DIR / "inventory.yaml")
    assert {d.platform for d in devices} >= {"cisco_ios", "juniper_junos"}
