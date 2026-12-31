"""How can the servers in the public MCP registry be reached? Counts them, for docs/remote-servers.md.

    python experiments/registry_count.py        read the registry (some minutes) and write registry_counts.json

It only reads the registry's own list, and connects to none of the servers in it.
"""

from __future__ import annotations

import collections
import datetime
import json
import pathlib
import time
import urllib.parse
import urllib.request

RESULTS = pathlib.Path(__file__).with_name("registry_counts.json")
ADDRESS = "https://registry.modelcontextprotocol.io/v0.1/servers?limit=100&version=latest"


def entries():
    """Each server's entry, page by page."""
    cursor = ""
    while cursor is not None:
        address = ADDRESS + (f"&cursor={urllib.parse.quote(cursor)}" if cursor else "")
        request = urllib.request.Request(address, headers={"User-Agent": "Mozilla/5.0"})
        for left in reversed(range(5)):
            try:
                with urllib.request.urlopen(request, timeout=60) as answer:
                    page = json.load(answer)
                break
            except OSError:
                if not left:
                    raise
                time.sleep(5)
        yield from page["servers"]
        cursor = page["metadata"].get("nextCursor")
        time.sleep(0.15)


def ways(server):
    """How it can be reached: "stdio" is a program that a client starts, "web package" one that you start and
    that then listens at an address, and "remote" runs somewhere else."""
    kinds = {"stdio" if (package.get("transport") or {}).get("type") == "stdio" else "web package"
             for package in server.get("packages") or []}
    return " + ".join(sorted(kinds, key=["stdio", "web package"].index) + ["remote"] * bool(server.get("remotes"))) or "not said"


def counts(listed):
    """The counts of the active servers, without anything that names one."""
    active, publishers = collections.Counter(), {}
    total = 0
    for entry in listed:
        total += 1
        if entry["_meta"]["io.modelcontextprotocol.registry/official"]["status"] != "active":
            continue
        way = ways(entry["server"])
        active[way] += 1
        publishers.setdefault(entry["server"]["name"].partition("/")[0], []).append(way)
    only_web = [all(is_only_web(way) for way in own) for own in publishers.values()]
    return {"entries": total, "active": active.total(), "ways": dict(active.most_common()), "publishers": len(publishers),
            "publishers with only web servers": sum(only_web), "most by one publisher": max(map(len, publishers.values()))}


def is_only_web(way):
    return way != "not said" and "stdio" not in way


if __name__ == "__main__":
    read = datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")
    RESULTS.write_text(json.dumps({"read": read, "from": ADDRESS, **counts(entries())}, indent=1) + "\n", encoding="utf-8")
