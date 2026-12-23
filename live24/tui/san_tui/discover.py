"""Découverte d'initiateur avant le premier export.

Le portail de découverte lit InitiatorName. Il ne crée ni layout ni LUN.
"""

import json
import socket
import time

from san_tui.autoboot import remember_initiator
from san_tui.evolve import seen_names
from san_tui.netboot import storage_address_host

DISCOVERY_PORT = 3260
DISCOVERY_SECONDS = 25


def initiator_from_login(payload):
    """Extrait l'IQN d'une PDU de login iSCSI. Rien d'autre n'est retenu."""
    if not payload:
        return ""
    text = payload.decode("utf-8", "replace") if isinstance(payload, (bytes, bytearray)) else str(payload)
    marker = "InitiatorName="
    start = text.find(marker)
    if start < 0:
        names = [name for name in seen_names(text, "iqn") if "local.san:" not in name]
        return names[0] if names else ""
    rest = text[start + len(marker):]
    iqn = rest.split("\x00", 1)[0].strip()
    if iqn.startswith("iqn.") and "local.san:" not in iqn:
        return iqn
    return ""


def record_initiator(paths, iqn):
    if not iqn:
        return ""
    remember_initiator(paths, iqn)
    _refresh_autoboot(paths, iqn)
    return iqn


def discover_initiators(paths, address, port=DISCOVERY_PORT, seconds=DISCOVERY_SECONDS, server=None):
    """Écoute le portail le temps de la découverte, puis le libère pour restore."""
    host = (address or "").split("/", 1)[0]
    found = []
    if not host:
        return {"seen": found, "reason": "adresse stockage absente"}
    own = server is None
    sock = server
    try:
        if sock is None:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((host, int(port)))
            sock.listen(5)
        sock.settimeout(1)
        deadline = time.time() + max(1, int(seconds))
        while time.time() < deadline:
            try:
                conn, _peer = sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.settimeout(2)
                payload = conn.recv(8192)
                iqn = initiator_from_login(payload)
                if iqn:
                    record_initiator(paths, iqn)
                    if iqn not in found:
                        found.append(iqn)
            except OSError:
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass
    finally:
        if own and sock is not None:
            try:
                sock.close()
            except OSError:
                pass
    return {"seen": found, "reason": "" if found else "aucun initiateur vu"}


def _refresh_autoboot(paths, iqn):
    path = paths.run / "auto-boot.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    current = list(data.get("initiators") or [])
    if iqn not in current:
        current.append(iqn)
    data["initiators"] = current
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")


def discovery_address(paths):
    from san_tui.netboot import load_network_plan
    plan, _source = load_network_plan(paths)
    return storage_address_host(plan)
