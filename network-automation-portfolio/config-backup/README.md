# netbackup: multi-vendor config backup with change detection

Pulls running configurations from Cisco, Arista, Juniper, Palo Alto and Fortinet devices in parallel, keeps a timestamped history, and reports exactly what changed since the last backup.

## Why

Most outages start with a change nobody wrote down. This tool answers "what changed on the network since yesterday?" in seconds, and gives you a known-good config to restore from.

## Features

- **Multi-vendor:** Cisco IOS/IOS-XE/NX-OS, Arista EOS, Juniper Junos (set format), Palo Alto PAN-OS, Fortinet FortiOS
- **Parallel backups** with a configurable worker count
- **Change detection that ignores noise:** timestamps, "last change" banners and other lines that change on every pull are filtered out, so a diff means a real change
- **Safe diff reports:** passwords, secrets, SNMP communities and keys are masked in diff output so reports can be shared. Saved backups keep them so they can be used for a restore
- **No stored credentials:** read from `NET_USERNAME` / `NET_PASSWORD` or prompted at run time
- **One bad device never stops the run:** failures are reported, and the exit code is non-zero so cron or CI can alert on it

## Quick start

```bash
pip install -r requirements.txt

# Try it with no devices: run the demo twice to see change detection
python netbackup.py --demo
python netbackup.py --demo
```

The second demo run shows a real-world style finding: someone added a local admin account, a guest VLAN, and an SSH rule that opens management access to any source.

## Using it on a real network

```bash
cp inventory.example.yaml inventory.yaml   # edit with your devices
export NET_USERNAME=netadmin
python netbackup.py --inventory inventory.yaml --diff
```

Output layout:

```
backups/
  core-sw01/
    latest.cfg
    core-sw01_20261221-020000.cfg
    core-sw01_20261222-020000.cfg
    core-sw01_20261222-020000.diff
```

Schedule it nightly with cron (Linux) or Task Scheduler (Windows):

```
0 2 * * * cd /opt/netbackup && NET_USERNAME=svc_backup NET_PASSWORD=... python netbackup.py --diff >> backup.log 2>&1
```

## Options

| Option | Default | Purpose |
|---|---|---|
| `-i, --inventory` | `inventory.yaml` | Device list |
| `-o, --output` | `backups` | Where backups are stored |
| `-w, --workers` | `5` | Devices backed up in parallel |
| `-t, --timeout` | `15` | SSH connection timeout (seconds) |
| `--diff` | off | Print changes after the summary |
| `--demo` | off | Use bundled sample configs |

## Tests

```bash
pytest -q
```

## Ideas for extending it

Commit each backup to a Git repo for a full audit trail, send the diff summary to Slack or Teams, or pull the inventory from NetBox instead of a YAML file.
