#!/usr/bin/env python3
"""
netbackup - multi-vendor network configuration backup with change detection.

Connects to devices listed in an inventory file, pulls the running
configuration, saves a timestamped copy and reports what changed since the
last backup.

Supported platforms: Cisco IOS/IOS-XE, Cisco NX-OS, Arista EOS, Juniper Junos,
Palo Alto PAN-OS and Fortinet FortiOS.

Usage:
    python netbackup.py --inventory inventory.yaml
    python netbackup.py --demo            # runs against sample data, no devices needed
"""

from __future__ import annotations

import argparse
import difflib
import getpass
import logging
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

log = logging.getLogger("netbackup")

# Command that returns the full running config on each platform.
# Keys are Netmiko device_type names.
PLATFORM_COMMANDS: dict[str, str] = {
    "cisco_ios": "show running-config",
    "cisco_xe": "show running-config",
    "cisco_nxos": "show running-config",
    "arista_eos": "show running-config",
    "juniper_junos": "show configuration | display set",
    "paloalto_panos": "show config running",
    "fortinet": "show",
}

# Lines that change on every pull without anyone changing the config.
# They are ignored when deciding whether a config changed.
VOLATILE_PATTERNS = [
    re.compile(r"^! Last configuration change"),
    re.compile(r"^! NVRAM config last updated"),
    re.compile(r"^! Time:"),
    re.compile(r"^Building configuration"),
    re.compile(r"^Current configuration\s*:"),
    re.compile(r"^ntp clock-period"),
    re.compile(r"^## Last commit"),
    re.compile(r"^#conf_file_ver="),
]

# Lines that contain secrets. They are masked in diff output so change
# reports can be shared safely. The saved backups keep them, because a
# backup without secrets can't be used to restore a device.
SECRET_PATTERNS = [
    re.compile(r"(\b(?:password|secret|key-string|pre-shared-key|authentication-key|community|passwd|set pass|encrypted-password)\b\s+)(\S+.*)", re.IGNORECASE),
    re.compile(r"(\bkey \d+\s+)(\S+)", re.IGNORECASE),
]

DEMO_DIR = Path(__file__).parent / "demo"


@dataclass
class Device:
    name: str
    host: str
    platform: str
    port: int = 22

    def __post_init__(self) -> None:
        if self.platform not in PLATFORM_COMMANDS:
            supported = ", ".join(sorted(PLATFORM_COMMANDS))
            raise ValueError(f"{self.name}: unsupported platform '{self.platform}' (supported: {supported})")


@dataclass
class Result:
    device: str
    status: str  # NEW, CHANGED, UNCHANGED, FAILED
    path: Path | None = None
    diff: list[str] = field(default_factory=list)
    error: str = ""


def load_inventory(path: Path) -> list[Device]:
    data = yaml.safe_load(path.read_text()) or {}
    devices = data.get("devices", [])
    if not devices:
        raise ValueError(f"No devices found in {path}")
    return [Device(**d) for d in devices]


def normalize(config: str) -> list[str]:
    """Strip volatile lines and trailing whitespace so diffs show real changes only."""
    lines = []
    for line in config.splitlines():
        line = line.rstrip()
        if any(p.search(line) for p in VOLATILE_PATTERNS):
            continue
        lines.append(line)
    # Drop leading/trailing blank lines
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def mask_secrets(line: str) -> str:
    for pattern in SECRET_PATTERNS:
        line = pattern.sub(r"\1<masked>", line)
    return line


def config_diff(old: str, new: str, name: str) -> list[str]:
    diff = difflib.unified_diff(
        normalize(old), normalize(new),
        fromfile=f"{name} (previous)", tofile=f"{name} (current)", lineterm="",
    )
    return [mask_secrets(line) for line in diff]


def fetch_config(device: Device, username: str, password: str, timeout: int) -> str:
    """Pull the running config from a live device with Netmiko."""
    from netmiko import ConnectHandler  # imported here so --demo works without a network stack

    params = {
        "device_type": device.platform,
        "host": device.host,
        "port": device.port,
        "username": username,
        "password": password,
        "conn_timeout": timeout,
        "fast_cli": False,
    }
    with ConnectHandler(**params) as conn:
        if device.platform in ("cisco_ios", "cisco_xe", "cisco_nxos", "arista_eos"):
            conn.enable()
        return conn.send_command(PLATFORM_COMMANDS[device.platform], read_timeout=120)


def fetch_demo_config(device: Device, output_dir: Path) -> str:
    """Return sample config. A second demo run returns a changed version to show diffs."""
    has_previous = (output_dir / device.name / "latest.cfg").exists()
    changed = DEMO_DIR / f"{device.name}.v2.cfg"
    source = changed if has_previous and changed.exists() else DEMO_DIR / f"{device.name}.cfg"
    return source.read_text()


def backup_device(device: Device, output_dir: Path, fetch) -> Result:
    try:
        config = fetch(device)
    except Exception as exc:  # report and keep going with the other devices
        log.debug("%s failed", device.name, exc_info=True)
        return Result(device.name, "FAILED", error=f"{type(exc).__name__}: {exc}")

    if not config.strip():
        return Result(device.name, "FAILED", error="device returned an empty config")

    device_dir = output_dir / device.name
    device_dir.mkdir(parents=True, exist_ok=True)
    latest = device_dir / "latest.cfg"
    previous = latest.read_text() if latest.exists() else None

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    snapshot = device_dir / f"{device.name}_{stamp}.cfg"
    n = 1
    while snapshot.exists():  # two runs in the same second must not overwrite each other
        snapshot = device_dir / f"{device.name}_{stamp}-{n}.cfg"
        n += 1
    stamp = snapshot.stem.removeprefix(f"{device.name}_")
    snapshot.write_text(config)
    latest.write_text(config)

    if previous is None:
        return Result(device.name, "NEW", path=snapshot)

    diff = config_diff(previous, config, device.name)
    if not diff:
        return Result(device.name, "UNCHANGED", path=snapshot)

    (device_dir / f"{device.name}_{stamp}.diff").write_text("\n".join(diff) + "\n")
    return Result(device.name, "CHANGED", path=snapshot, diff=diff)


def get_credentials() -> tuple[str, str]:
    """Credentials come from environment variables or a prompt. They are never written to disk."""
    username = os.environ.get("NET_USERNAME") or input("Username: ")
    password = os.environ.get("NET_PASSWORD") or getpass.getpass("Password: ")
    return username, password


def run(devices: list[Device], output_dir: Path, fetch, workers: int) -> list[Result]:
    output_dir.mkdir(parents=True, exist_ok=True)
    results: list[Result] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(backup_device, d, output_dir, fetch): d for d in devices}
        for future in as_completed(futures):
            result = future.result()
            log.debug("%-12s %s", result.device, result.status)
            results.append(result)
    return sorted(results, key=lambda r: r.device)


def print_summary(results: list[Result], show_diffs: bool) -> None:
    print("\nBackup summary")
    print("-" * 60)
    for r in results:
        detail = r.error if r.status == "FAILED" else (r.path.name if r.path else "")
        print(f"{r.device:<14} {r.status:<10} {detail}")
    counts = {s: sum(r.status == s for r in results) for s in ("NEW", "CHANGED", "UNCHANGED", "FAILED")}
    print("-" * 60)
    print("  ".join(f"{k.title()}: {v}" for k, v in counts.items()))

    if show_diffs:
        for r in results:
            if r.diff:
                print(f"\n=== Changes on {r.device} ===")
                print("\n".join(r.diff))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Multi-vendor network config backup with change detection.")
    p.add_argument("-i", "--inventory", type=Path, default=Path("inventory.yaml"), help="inventory YAML file")
    p.add_argument("-o", "--output", type=Path, default=Path("backups"), help="backup directory")
    p.add_argument("-w", "--workers", type=int, default=5, help="devices to back up in parallel")
    p.add_argument("-t", "--timeout", type=int, default=15, help="connection timeout in seconds")
    p.add_argument("--diff", action="store_true", help="print config changes after the summary")
    p.add_argument("--demo", action="store_true", help="use bundled sample configs instead of real devices")
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(message)s")

    if args.demo:
        devices = load_inventory(DEMO_DIR / "inventory.yaml")
        output_dir = args.output if args.output != Path("backups") else Path("demo-backups")
        fetch = lambda d: fetch_demo_config(d, output_dir)  # noqa: E731
        args.diff = True
    else:
        devices = load_inventory(args.inventory)
        output_dir = args.output
        username, password = get_credentials()
        fetch = lambda d: fetch_config(d, username, password, args.timeout)  # noqa: E731

    results = run(devices, output_dir, fetch, args.workers)
    print_summary(results, args.diff)
    return 1 if any(r.status == "FAILED" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
