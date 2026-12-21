# VLAN compliance audit with Ansible

Checks every switch against a single VLAN standard and reports drift: VLANs that are missing, VLANs nobody approved, and VLANs with the wrong name. A separate, opt-in playbook fixes the drift safely.

Works with Cisco IOS / IOS-XE and Arista EOS using the official resource modules (`cisco.ios.ios_vlans`, `arista.eos.eos_vlans`).

## Why

VLAN sprawl is one of the most common findings on inherited networks: test VLANs left behind, a guest VLAN that only exists on half the closets, names that no longer match the documentation. Finding it by hand means logging into every switch. This finds it in one run.

## Quick start (no devices needed)

```bash
pip install ansible
ansible-playbook -i inventory/demo.yml vlan_audit.yml
```

The demo audits three switches and finds a closet switch missing the guest VLAN, plus a distribution switch with a leftover test VLAN and a misnamed voice VLAN. Reports land in `reports/`.

## Using it on your network

1. Define the standard in `group_vars/all.yml`:
   ```yaml
   intended_vlans:
     - { vlan_id: 10, name: USERS }
     - { vlan_id: 20, name: VOICE }
   ```
   Site-specific VLANs go in `host_vars/<switch>.yml` under `site_vlans`.
2. Copy `inventory/hosts.example.yml` to `inventory/hosts.yml` and add your switches.
3. Run the audit (read-only):
   ```bash
   ansible-galaxy collection install -r requirements.yml   # if not using the full ansible package
   ansible-playbook vlan_audit.yml -u netadmin --ask-pass
   ```

## Reports

Each run writes two files to `reports/`:

- **Markdown** for people: a summary table, then the drift on each switch
- **JSON** for tools: the same data, ready for a ticketing system or dashboard

Set `fail_on_drift: true` to make the run fail when drift is found, which is useful in a CI pipeline or a scheduled check.

## Fixing drift

```bash
ansible-playbook vlan_remediate.yml --check --diff          # preview first, always
ansible-playbook vlan_remediate.yml --limit access-sw01     # then one switch at a time
```

Remediation uses `state: merged`, so it only adds missing VLANs and corrects names. It never deletes a VLAN. Extra VLANs are reported for a human to confirm, because "unused" VLANs are sometimes in use somewhere the standard doesn't know about.

## Layout

```
vlan_audit.yml                 read-only audit and report
vlan_remediate.yml             opt-in fix (add/rename only)
group_vars/all.yml             the VLAN standard
filter_plugins/vlan_compare.py drift logic (unit tested)
templates/vlan_report.md.j2    report template
inventory/                     real and demo inventories
demo/gathered/                 sample switch data for the demo
```

## Tests

```bash
pytest -q
ansible-playbook vlan_audit.yml vlan_remediate.yml --syntax-check -i inventory/demo.yml
```
