"""Bootstrap réseau avant le premier export.

Le réseau de stockage ne dépend pas de exports.json.
Un support absent, refusé ou ambigu n'applique rien.
"""

import json
from pathlib import Path

LIVE_ADMIN_ADDRESS = "192.168.10.10/24"
LIVE_STORAGE_ADDRESS = "10.1.0.10/24"


def _read_json(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def medium_accepted(state):
    return bool(isinstance(state, dict) and state.get("ok"))


def network_bootstrap_allowed(medium_state, diagnostic=False):
    """Le réseau automatique exige un SANCONF accepté, hors diagnostic."""
    if diagnostic:
        return False, "diagnostic"
    if not medium_accepted(medium_state):
        reason = ""
        if isinstance(medium_state, dict):
            reason = medium_state.get("reason") or ""
        return False, reason or "support refusé"
    return True, "support accepté"


def _plan_ready(plan):
    if not isinstance(plan, dict):
        return False
    admin = plan.get("admin") or {}
    storage = plan.get("storage") or {}
    admin_iface = admin.get("iface") or ""
    storage_iface = storage.get("iface") or ""
    return bool(admin_iface and storage_iface and admin_iface != storage_iface)


def load_network_plan(paths):
    """exports.json d'abord, sinon network.json. L'absence d'export n'interdit rien."""
    exports = _read_json(paths.conf / "exports.json") or {}
    exported = exports.get("network") if isinstance(exports, dict) else None
    if _plan_ready(exported):
        return complete_addresses(exported), "exports.json"
    recorded = _read_json(paths.etc / "network.json")
    if _plan_ready(recorded):
        return complete_addresses(recorded), "network.json"
    return None, "configuration réseau absente"


def complete_addresses(plan):
    """Une NIC encore sans adresse reçoit l'adresse live du rôle."""
    out = {
        "admin": dict(plan.get("admin") or {}),
        "storage": dict(plan.get("storage") or {}),
    }
    if not out["admin"].get("address"):
        out["admin"]["address"] = LIVE_ADMIN_ADDRESS
    if not out["storage"].get("address"):
        out["storage"]["address"] = LIVE_STORAGE_ADDRESS
    storages = []
    for item in plan.get("storages") or [out["storage"]]:
        row = dict(item)
        if not row.get("address"):
            row["address"] = out["storage"]["address"]
        storages.append(row)
    out["storages"] = storages
    if plan.get("storage") and plan["storage"].get("mtu"):
        out["storage"]["mtu"] = plan["storage"]["mtu"]
    return out


def storage_address_host(plan):
    address = ((plan or {}).get("storage") or {}).get("address") or ""
    return address.split("/", 1)[0]
