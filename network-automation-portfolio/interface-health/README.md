# ifhealth: interface health report for Cisco switches

Turns `show interfaces` output from any number of switches into a prioritized Excel report of problem ports, with a recommended fix for each one.

## What it finds

| Check | Severity | Typical cause |
|---|---|---|
| Input / CRC error rate above 0.1% of packets | Critical | Bad patch cable, dirty fiber, failing optic or NIC |
| Input / CRC error rate above 0.01% | Warning | Marginal cabling worth fixing before users notice |
| Half-duplex on an access port | Warning | Duplex mismatch (one side hard-coded, the other on auto) |
| Output errors | Warning | Duplex mismatch or failing transceiver |
| Output drops above 0.05% of packets | Warning | Congestion on the link |
| Enabled port that is down | Warning | Unplugged device or faulty cabling |
| Port down for 30+ days | Info | Candidate to shut or reclaim |

Admin-down ports are skipped, and a handful of errors on a busy port (under 100) are ignored so the report shows real problems only. Thresholds are constants at the top of the script.

## Quick start

```bash
pip install -r requirements.txt
python ifhealth.py --demo
```

The demo finds a cable fault on a reception PC, a duplex mismatch on a finance printer, a congested 10G firewall uplink and a conference-room port that has been dead for six weeks.

## Running it on your network

From live devices:

```bash
cp inventory.example.yaml inventory.yaml
export NET_USERNAME=netadmin
python ifhealth.py --inventory inventory.yaml -o health-report.xlsx
```

From saved captures (useful when you can't run scripts against production, or a client sends you outputs). Put one file per switch in a folder, named `<device>.txt`:

```bash
python ifhealth.py --files captures/ -o health-report.xlsx
```

## Output

- **Excel workbook** with three sheets: a per-device Summary, color-coded Findings sorted worst-first with recommended actions, and All interfaces with the raw counters for filtering
- **CSV** of the findings for ticketing systems or further processing
- A console summary

## How it works

Output is parsed with the community-maintained [ntc-templates](https://github.com/networktocode/ntc-templates) TextFSM templates, so the tool doesn't depend on fragile hand-written regexes. Each interface is then checked against the rules above.

## Tests

```bash
pytest -q
```

## Extending it

Add NX-OS or Arista EOS by mapping their ntc-templates field names in `analyze()`, or schedule it weekly and email the workbook to the network team.
