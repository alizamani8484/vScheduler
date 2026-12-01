"""Blender Flamenco render farm: keep a node's worker asleep while a user is logged in."""
import json
import urllib.parse
import urllib.request

from vscheduler.lib.config import Credentials as MyCredentials


def _request(method, path, body=None):
    base = MyCredentials.flamenco_api[MyCredentials.flamenco_environment].rstrip("/")
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=getattr(MyCredentials, "flamenco_timeout", 5)) as response:
        payload = response.read()
    return json.loads(payload) if payload else None


def node_workers(node):
    """Return the Flamenco workers named after node, e.g. w07, W07 or w07.<domain>."""
    names = {node.casefold(), "{}.{}".format(node, MyCredentials.domain).casefold()}
    workers = (_request("GET", "/worker-mgt/workers") or {}).get("workers", [])
    return [worker for worker in workers if str(worker.get("name", "")).casefold() in names]


def _set_status(node, status, is_lazy):
    """Request status for the node's workers; return a summary of what was changed."""
    workers = node_workers(node)
    if not workers:
        return "Flamenco: no worker named {} on {}".format(node, MyCredentials.flamenco_environment)

    changed, unchanged = [], []
    for worker in workers:
        pending = worker.get("status_change") or {}
        effective_status = pending.get("status") or worker.get("status")
        # A pending lazy sleep would let a render task keep running; replace it when sleeping now.
        if effective_status == status and not (pending.get("is_lazy") and not is_lazy):
            unchanged.append("{} ({})".format(worker["name"], effective_status))
            continue
        _request(
            "POST",
            "/worker-mgt/workers/{}/setstatus".format(urllib.parse.quote(worker["id"], safe="")),
            {"status": status, "is_lazy": is_lazy},
        )
        changed.append("{} ({} -> {})".format(worker["name"], worker.get("status"), status))

    parts = []
    if changed:
        parts.append("requested {}{}: {}".format(
            status, " lazily" if is_lazy else "", ", ".join(changed)))
    if unchanged:
        parts.append("already {}: {}".format(status, ", ".join(unchanged)))
    return "Flamenco: " + "; ".join(parts)


def sleep_node(node):
    """Stop the node's workers admitting render jobs."""
    return _set_status(node, "asleep", bool(getattr(MyCredentials, "flamenco_lazy_sleep", False)))


def wake_node(node):
    """Let the node's workers admit render jobs again."""
    return _set_status(node, "awake", False)
