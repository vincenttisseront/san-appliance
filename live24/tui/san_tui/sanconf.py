"""Découverte de tous les supports LABEL=SANCONF. Un seul findfs ne suffit pas."""


AMBIGUITY_REASON = "plusieurs supports étiquetés SANCONF"


def parse_blkid_export(text):
    """Lit une sortie blkid -o export. Chaque bloc décrit un périphérique."""
    records = []
    current = {}
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            if current:
                records.append(current)
                current = {}
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        current[key] = value
    if current:
        records.append(current)
    return records


def sanconf_candidates(records, volumes=None):
    """Tous les périphériques dont le label est SANCONF. L'ordre d'entrée est conservé."""
    by_kernel = {}
    by_path = {}
    for volume in volumes or []:
        kernel = volume.get("kernel") or ""
        path = volume.get("path") or ""
        if kernel:
            by_kernel[kernel] = volume
        if path:
            by_path[path] = volume
    found = []
    seen = set()
    for record in records or []:
        label = str(record.get("LABEL") or record.get("label") or "")
        if label != "SANCONF":
            continue
        path = record.get("DEVNAME") or record.get("path") or ""
        kernel = path.rsplit("/", 1)[-1] if path else (record.get("kernel") or "")
        volume = by_path.get(path) or by_kernel.get(kernel) or {}
        item = {
            "path": path or volume.get("path") or "",
            "kernel": kernel or volume.get("kernel") or "",
            "id": volume.get("id") or record.get("id") or "",
            "serial": volume.get("serial") or record.get("serial") or "",
            "wwn": volume.get("wwn") or record.get("wwn") or "",
            "label": "SANCONF",
            "uuid": record.get("UUID") or record.get("uuid") or "",
        }
        key = item["path"] or item["id"] or item["kernel"]
        if not key or key in seen:
            continue
        seen.add(key)
        found.append(item)
    return found


def decide_sanconf(candidates):
    """Zéro, un, ou plusieurs candidats. Plusieurs : aucun n'est choisi."""
    items = list(candidates or [])
    if not items:
        return {
            "state": "absent",
            "selected": None,
            "candidates": [],
            "reason": "aucun support étiqueté SANCONF",
        }
    if len(items) == 1:
        return {
            "state": "single",
            "selected": items[0],
            "candidates": items,
            "reason": "un support étiqueté SANCONF",
        }
    return {
        "state": "ambiguous",
        "selected": None,
        "candidates": items,
        "reason": AMBIGUITY_REASON,
    }


def candidate_diagnostics(candidates):
    parts = []
    for item in candidates or []:
        parts.append(
            "path={} id={} serial={} wwn={}".format(
                item.get("path") or "",
                item.get("id") or "",
                item.get("serial") or "",
                item.get("wwn") or "",
            )
        )
    return "; ".join(parts)
