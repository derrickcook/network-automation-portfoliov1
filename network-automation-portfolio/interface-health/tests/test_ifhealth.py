import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ifhealth as ih  # noqa: E402


def base_intf(**overrides):
    intf = {
        "interface": "Gi1/0/1", "description": "TEST", "link_status": "up",
        "duplex": "Full-duplex", "speed": "1000Mb/s", "input_packets": "1000000",
        "input_errors": "0", "crc": "0", "output_packets": "1000000",
        "output_errors": "0", "queue_output_drops": "0", "last_input": "00:00:00",
    }
    intf.update(overrides)
    return intf


@pytest.mark.parametrize("value, days", [
    ("00:12:01", 0.0), ("3w2d", 23), ("1y2w", 379), ("never", None), ("", None),
])
def test_idle_days(value, days):
    result = ih.idle_days(value)
    assert result == days if days is None else round(result) == days


def test_healthy_port_has_no_findings():
    assert ih.analyze_interface("sw1", base_intf()) == []


def test_admin_down_port_is_ignored():
    assert ih.analyze_interface("sw1", base_intf(link_status="administratively down")) == []


def test_high_crc_rate_is_critical():
    findings = ih.analyze_interface("sw1", base_intf(input_errors="5000", crc="4900"))
    assert findings[0].severity == "CRITICAL"


def test_a_few_errors_on_a_busy_port_are_ignored():
    assert ih.analyze_interface("sw1", base_intf(input_errors="20", crc="20")) == []


def test_half_duplex_is_flagged():
    findings = ih.analyze_interface("sw1", base_intf(duplex="Half-duplex", speed="100Mb/s"))
    assert any("half-duplex" in f.issue for f in findings)


def test_long_idle_down_port_is_reclaim_candidate():
    findings = ih.analyze_interface("sw1", base_intf(link_status="down", last_input="8w"))
    assert findings[0].severity == "INFO"


def test_demo_end_to_end(tmp_path):
    out = tmp_path / "report.xlsx"
    assert ih.main(["--demo", "-o", str(out)]) == 0
    assert out.exists() and out.with_suffix(".csv").exists()

    from openpyxl import load_workbook
    wb = load_workbook(out)
    assert wb.sheetnames == ["Summary", "Findings", "All interfaces"]
    severities = [row[0] for row in wb["Findings"].iter_rows(min_row=2, values_only=True)]
    assert severities[0] == "CRITICAL"  # worst problems sort first
