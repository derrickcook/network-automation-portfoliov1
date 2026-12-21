# Network Automation Portfolio

Practical automation tools for multi-vendor enterprise networks, built from 26 years of operating, engineering and designing them.

Each project solves a problem I've seen on real networks, runs in a demo mode with sample data so you can try it without any devices, and includes tests.

| Project | What it does | Built with |
|---|---|---|
| [config-backup](config-backup/) | Backs up configs from Cisco, Arista, Juniper, Palo Alto and Fortinet devices in parallel and reports exactly what changed, with secrets masked | Python, Netmiko |
| [interface-health](interface-health/) | Turns `show interfaces` output into a prioritized Excel report of CRC errors, duplex mismatches, congestion and dead ports, with a recommended fix for each | Python, TextFSM / ntc-templates, openpyxl |
| [vlan-audit](vlan-audit/) | Audits every switch against a VLAN standard, reports drift, and fixes it safely (add and rename only, never delete) | Ansible, Cisco IOS and Arista EOS resource modules |

## Try them

```bash
git clone <this repo>
cd network-automation-portfolio

pip install -r config-backup/requirements.txt -r interface-health/requirements.txt ansible

(cd config-backup && python netbackup.py --demo && python netbackup.py --demo)
(cd interface-health && python ifhealth.py --demo)
(cd vlan-audit && ansible-playbook -i inventory/demo.yml vlan_audit.yml)
```

## How I build automation

- **Read-only first.** Audits and reports come before anything that changes a device.
- **Safe by default.** Changes are previewed with check mode, applied one device at a time, and never delete what a human hasn't confirmed.
- **No secrets in code.** Credentials come from environment variables, prompts or Ansible Vault.
- **One bad device never stops the run.** Failures are reported clearly and the rest of the network still gets processed.
- **Documented and tested,** so the team that inherits it can run it without me.

## About me

Network engineer and architect with 26 years in operations, engineering and architecture, and more than 20 years of hands-on CLI configuration and troubleshooting across Cisco, Juniper, Arista, Palo Alto and Fortinet. Available for freelance network automation, assessments and design work.

## License

MIT
