"""
Ansible filter: compare the VLANs found on a switch with the intended VLAN list.

Usage in a playbook:
    {{ current_vlans | vlan_drift(intended_vlans) }}

Returns a dict:
    missing        intended VLANs not configured on the switch
    extra          VLANs on the switch that are not in the intended list
    name_mismatch  VLANs present on both, but with a different name
    compliant      True when there is no drift at all
"""

# Default VLANs that exist on every switch and can't be removed
DEFAULT_IGNORE = [1, 1002, 1003, 1004, 1005]


def _by_id(vlans):
    result = {}
    for vlan in vlans or []:
        vlan_id = int(vlan.get("vlan_id", vlan.get("id")))
        result[vlan_id] = (vlan.get("name") or "").strip()
    return result


def vlan_drift(current, intended, ignore=None):
    ignore = set(DEFAULT_IGNORE if ignore is None else ignore)
    have = {k: v for k, v in _by_id(current).items() if k not in ignore}
    want = {k: v for k, v in _by_id(intended).items() if k not in ignore}

    missing = [{"vlan_id": k, "name": want[k]} for k in sorted(want.keys() - have.keys())]
    extra = [{"vlan_id": k, "name": have[k]} for k in sorted(have.keys() - want.keys())]
    name_mismatch = [
        {"vlan_id": k, "expected": want[k], "actual": have[k]}
        for k in sorted(want.keys() & have.keys())
        if want[k] and want[k] != have[k]
    ]
    return {
        "missing": missing,
        "extra": extra,
        "name_mismatch": name_mismatch,
        "compliant": not (missing or extra or name_mismatch),
    }


class FilterModule:
    def filters(self):
        return {"vlan_drift": vlan_drift}
