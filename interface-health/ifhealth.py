#!/usr/bin/env python3
"""
ifhealth - interface health report for Cisco IOS / IOS-XE switches.

Parses "show interfaces" output (collected live over SSH, or from saved text
files) and produces an Excel report of problem ports: CRC and input errors,
duplex mismatches, output drops from congestion, and ports that have been
down long enough to reclaim.

Usage:
    python ifhealth.py --demo                          # sample data, no devices needed
    python ifhealth.py --files captures/               # one <device>.txt per switch
    python ifhealth.py --inventory inventory.yaml      # collect live with Netmiko
"""

from __future__ import annotations

import argparse
import csv
import getpass
import os
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from ntc_templates.parse import parse_output

DEMO_DIR = Path(__file__).parent / "demo"
SEVERITY_ORDER = {"CRITICAL": 0, "WARNING": 1, "INFO": 2}

# Thresholds. Ratios are fractions of total packets on the interface.
ERROR_RATE_CRITICAL = 0.001    # 0.1% input errors: users will notice
ERROR_RATE_WARNING = 0.0001    # 0.01%: worth checking the cable or optic
MIN_ERRORS = 100               # ignore a handful of errors on a busy port
DROP_RATE_WARNING = 0.0005     # 0.05% output drops: congestion
UNUSED_DAYS = 30               # down this long: candidate to reclaim


@dataclass
class Finding:
    device: str
    interface: str
    description: str
    severity: str
    issue: str
    action: str


def to_int(value: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def idle_days(last_input: str) -> float | None:
    """Convert a Cisco 'Last input' value such as '3w2d', '1d04h' or '00:12:01' to days."""
    if not last_input or last_input == "never":
        return None
    if ":" in last_input:
        return 0.0
    units = {"y": 365, "w": 7, "d": 1, "h": 1 / 24}
    total = 0.0
    for amount, unit in re.findall(r"(\d+)([ywdh])", last_input):
        total += int(amount) * units[unit]
    return total


def analyze_interface(device: str, intf: dict) -> list[Finding]:
    name = intf["interface"]
    desc = intf.get("description", "")
    link = intf.get("link_status", "")
    findings: list[Finding] = []

    def add(severity: str, issue: str, action: str) -> None:
        findings.append(Finding(device, name, desc, severity, issue, action))

    if link == "administratively down":
        return findings  # intentionally shut, nothing to report

    if link != "up":
        days = idle_days(intf.get("last_input", ""))
        if days is not None and days >= UNUSED_DAYS:
            add("INFO", f"Down, no traffic for about {int(days)} days",
                "Confirm with the site whether the port is still needed; shut it or reclaim it")
        elif "UNUSED" not in desc.upper():
            add("WARNING", "Enabled but down (not connected)",
                "Check whether the device is unplugged or the cable/patch is faulty")
        return findings

    in_pkts = to_int(intf.get("input_packets"))
    out_pkts = to_int(intf.get("output_packets"))
    in_errors = to_int(intf.get("input_errors"))
    crc = to_int(intf.get("crc"))
    out_errors = to_int(intf.get("output_errors"))
    out_drops = to_int(intf.get("queue_output_drops"))

    if in_errors >= MIN_ERRORS and in_pkts:
        rate = in_errors / in_pkts
        detail = f"{in_errors:,} input errors ({crc:,} CRC), {rate:.3%} of packets"
        if rate >= ERROR_RATE_CRITICAL:
            add("CRITICAL", detail, "Replace the patch cable first, then check the optic/NIC and the far-end port")
        elif rate >= ERROR_RATE_WARNING:
            add("WARNING", detail, "Check the patch cable and connectors; clear counters and recheck in 24h")

    if intf.get("duplex", "").lower().startswith("half"):
        add("WARNING", f"Running half-duplex at {intf.get('speed', '?')}",
            "Likely duplex mismatch: set both ends to auto (or both to the same fixed speed/duplex)")

    if out_errors >= MIN_ERRORS:
        add("WARNING", f"{out_errors:,} output errors", "Check for duplex mismatch or a failing transceiver")

    if out_drops and out_pkts and out_drops / out_pkts >= DROP_RATE_WARNING:
        add("WARNING", f"{out_drops:,} output drops, {out_drops / out_pkts:.3%} of packets (congestion)",
            "Review utilization; consider QoS, a port-channel member or a faster uplink")

    return findings


def analyze(device: str, raw_output: str) -> tuple[list[dict], list[Finding]]:
    interfaces = parse_output(platform="cisco_ios", command="show interfaces", data=raw_output)
    findings = [f for intf in interfaces for f in analyze_interface(device, intf)]
    return interfaces, findings


# ---------------------------------------------------------------- collection

def collect_from_files(folder: Path) -> dict[str, str]:
    files = sorted(folder.glob("*.txt"))
    if not files:
        raise FileNotFoundError(f"No .txt captures found in {folder}")
    return {f.stem: f.read_text() for f in files}


def collect_live(inventory: Path) -> dict[str, str]:
    import yaml
    from netmiko import ConnectHandler

    devices = (yaml.safe_load(inventory.read_text()) or {}).get("devices", [])
    username = os.environ.get("NET_USERNAME") or input("Username: ")
    password = os.environ.get("NET_PASSWORD") or getpass.getpass("Password: ")
    outputs: dict[str, str] = {}
    for d in devices:
        try:
            with ConnectHandler(device_type=d.get("platform", "cisco_ios"), host=d["host"],
                                username=username, password=password, conn_timeout=15) as conn:
                outputs[d["name"]] = conn.send_command("show interfaces", read_timeout=120)
            print(f"collected {d['name']}")
        except Exception as exc:
            print(f"FAILED {d['name']}: {exc}", file=sys.stderr)
    return outputs


# ---------------------------------------------------------------- reporting

def write_csv(findings: list[Finding], path: Path) -> None:
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(Finding.__dataclass_fields__))
        writer.writeheader()
        writer.writerows(asdict(f) for f in findings)


def write_excel(all_interfaces: dict[str, list[dict]], findings: list[Finding], path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1F3A5F")
    sev_fill = {
        "CRITICAL": PatternFill("solid", fgColor="F8D7DA"),
        "WARNING": PatternFill("solid", fgColor="FFF3CD"),
        "INFO": PatternFill("solid", fgColor="DDEBF7"),
    }

    def header(ws, row: list[str]) -> None:
        ws.append(row)
        for cell in ws[ws.max_row]:
            cell.font, cell.fill = header_font, header_fill
        ws.freeze_panes = f"A{ws.max_row + 1}"  # a string, so no empty row is created

    def widths(ws, sizes: list[int]) -> None:
        for i, size in enumerate(sizes, start=1):
            ws.column_dimensions[get_column_letter(i)].width = size

    wb = Workbook()

    # Summary
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Interface Health Report"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"Generated {datetime.now():%Y-%m-%d %H:%M}"])
    ws.append([])
    header(ws, ["Device", "Interfaces", "Critical", "Warning", "Info"])
    for device, intfs in sorted(all_interfaces.items()):
        dev = [f for f in findings if f.device == device]
        ws.append([device, len(intfs)] + [sum(f.severity == s for f in dev) for s in ("CRITICAL", "WARNING", "INFO")])
    ws.append(["Total", sum(len(i) for i in all_interfaces.values())]
              + [sum(f.severity == s for f in findings) for s in ("CRITICAL", "WARNING", "INFO")])
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
    widths(ws, [22, 12, 10, 10, 10])

    # Findings
    ws = wb.create_sheet("Findings")
    header(ws, ["Severity", "Device", "Interface", "Description", "Issue", "Recommended action"])
    for f in findings:
        ws.append([f.severity, f.device, f.interface, f.description, f.issue, f.action])
        for cell in ws[ws.max_row]:
            cell.fill = sev_fill[f.severity]
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    widths(ws, [11, 16, 26, 22, 48, 60])
    ws.auto_filter.ref = ws.dimensions

    # Raw interface data
    ws = wb.create_sheet("All interfaces")
    cols = ["interface", "description", "link_status", "protocol_status", "duplex", "speed",
            "input_packets", "input_errors", "crc", "output_packets", "output_errors",
            "queue_output_drops", "last_input"]
    header(ws, ["device"] + cols)
    for device, intfs in sorted(all_interfaces.items()):
        for intf in intfs:
            ws.append([device] + [to_int(intf.get(c)) if c.endswith(("packets", "errors", "crc", "drops"))
                                  else intf.get(c, "") for c in cols])
    widths(ws, [16, 26, 22, 22, 16, 12, 10, 16, 14, 12, 16, 14, 18, 12])
    ws.auto_filter.ref = ws.dimensions

    wb.save(path)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Interface health report from 'show interfaces' output.")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--demo", action="store_true", help="use bundled sample captures")
    src.add_argument("--files", type=Path, help="folder of <device>.txt captures")
    src.add_argument("--inventory", type=Path, help="inventory YAML to collect from live devices")
    p.add_argument("-o", "--output", type=Path, default=Path("interface-health-report.xlsx"))
    args = p.parse_args(argv)

    if args.demo:
        outputs = collect_from_files(DEMO_DIR)
    elif args.files:
        outputs = collect_from_files(args.files)
    else:
        outputs = collect_live(args.inventory)

    all_interfaces: dict[str, list[dict]] = {}
    findings: list[Finding] = []
    for device, raw in outputs.items():
        intfs, found = analyze(device, raw)
        all_interfaces[device] = intfs
        findings.extend(found)
    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.device, f.interface))

    write_excel(all_interfaces, findings, args.output)
    write_csv(findings, args.output.with_suffix(".csv"))

    total = sum(len(i) for i in all_interfaces.values())
    print(f"Checked {total} interfaces on {len(all_interfaces)} devices: {len(findings)} findings\n")
    for f in findings:
        print(f"[{f.severity:<8}] {f.device:<13} {f.interface:<24} {f.issue}")
    print(f"\nReport: {args.output}  (CSV: {args.output.with_suffix('.csv')})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
