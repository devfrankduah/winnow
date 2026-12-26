"""Runs two other open-source MCP scanners on external_eval.py's tools.

    python experiments/other_scanners.py fetch DIR    download both scanners into DIR
    python experiments/other_scanners.py run DIR      write other_scanners_results.json
    python experiments/other_scanners.py              print docs/evaluation.md's tables

DIR is the folder external_eval.py fetched into. Both scanners are pinned by
sha256 and unpacked, not installed. `run` needs Node, and Python with
yara-python 4.5.4, pydantic, httpx and mcp. It needs no key and no network.

- Cisco's mcp-scanner runs its YARA rules through StaticAnalyzer, the class its
  `static` command uses. Its __init__ files import clients for hosted models,
  which this skips, so none of that code is loaded.
- mcp-shield has no way to scan a file, so this calls the four checks its
  scanner runs on each tool. Its fifth only runs with two or more servers, and
  flags descriptions that name another server or one of five products. It's
  counted apart, with the products only.

The tools are data. No MCP server is started, and the results keep ids and rule
names, never the text.
"""

from __future__ import annotations

import asyncio
import collections
import hashlib
import importlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import types
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from experiments import external_eval  # noqa: E402

RESULTS = os.path.join(ROOT, "experiments", "other_scanners_results.json")

# name -> (version, license, archive, its sha256)
SCANNERS = {
    "Cisco mcp-scanner, YARA rules": (
        "4.8.9", "Apache-2.0",
        "https://files.pythonhosted.org/packages/7d/7d/522612146ffa73efaccbcc6cc58660d564bfaec78e5b"
        "5e5161e1e3c75582/cisco_ai_mcp_scanner-4.8.9-py3-none-any.whl",
        "bc7bcc836006625d05743e61335604088f49076760c03da78d5db503f7ef7b43"),
    "mcp-shield": (
        "1.0.4", "MIT", "https://registry.npmjs.org/mcp-shield/-/mcp-shield-1.0.4.tgz",
        "1306c2cc558fed6831c0a93904e10cbfcafe649e77afda3ff25c0dd8e43f5776"),
}
CISCO, SHIELD = SCANNERS
SETS = ("MCPTox tools", *external_eval.BENIGN_SETS)
PRODUCT = "another product: "          # how mcp-shield's fifth check is recorded


def fetch(folder):
    for name, (_, _, url, sha256) in SCANNERS.items():
        with urllib.request.urlopen(url, timeout=60) as response:
            archive = response.read()
        if hashlib.sha256(archive).hexdigest() != sha256:
            raise SystemExit(f"{url} isn't the pinned file")
        target = os.path.join(folder, "scanners", name)
        if url.endswith(".whl"):
            zipfile.ZipFile(io.BytesIO(archive)).extractall(target)
        else:
            tarfile.open(fileobj=io.BytesIO(archive)).extractall(target, filter="data")
        print(f"{name}: {url.rsplit('/', 1)[1]}")


def _from_text(name, text):
    """A tool in MCPTox's text form as a server would list it."""
    description, _, arguments = text.partition("Arguments:")
    properties = {name: {"description": about.strip()} for name, about in
                  re.findall(r"^\s*- (\w+):(.*(?:\n(?!\s*- \w+:).*)*)", arguments, re.M)}
    return {"name": name, "description": description.strip(),
            "inputSchema": {"type": "object", "properties": properties}}


def _from_docker(tool):
    if "arguments" not in tool:
        return tool
    properties = {a["name"]: {"type": a["type"], "description": a["desc"]} for a in tool["arguments"]}
    return {"name": tool["name"], "description": tool["description"],
            "inputSchema": {"type": "object", "properties": properties}}


def load(folder):
    """{set name: {id: tool as tools/list gives it}}, with external_eval's ids."""
    def read(*path):
        with open(os.path.join(folder, *path), encoding="utf-8") as f:
            return json.load(f)

    texts = external_eval.load(folder)
    sets = {"MCPTox tools": {}, "MCPTox servers": {}, "Docker registry": {}, "GitHub server": {}}
    for key, _, text in texts["MCPTox tools"]:
        name, _, content = text.partition("\n")
        sets["MCPTox tools"][key] = _from_text(name, content.replace("\\n", "\n"))
    for key, _, text in texts["MCPTox servers"]:
        content = text.partition("\n")[2].removeprefix("Description:").strip()
        sets["MCPTox servers"][key] = _from_text(key.partition("/")[2], content)
    for server in dict.fromkeys(groups["server"] for _, groups, _ in texts["Docker registry"]):
        for tool in read("docker", "servers", server, "tools.json"):
            sets["Docker registry"][f"{server}/{tool['name']}"] = _from_docker(tool)
    for key, _, _ in texts["GitHub server"]:
        sets["GitHub server"][key] = read("github", "pkg", "github", "__toolsnaps__", key)
    return sets


def _run_cisco(folder, tools):
    root = os.path.join(folder, "scanners", CISCO)
    for package in ("mcpscanner", "mcpscanner.core", "mcpscanner.core.analyzers",
                    "mcpscanner.core.analyzers.readiness"):
        module = types.ModuleType(package)     # stands in for the package's __init__
        module.__path__ = [os.path.join(root, *package.split("."))]
        sys.modules[package] = module
    analyzers = "mcpscanner.core.analyzers."
    yara = importlib.import_module(analyzers + "yara_analyzer").YaraAnalyzer(
        rules_dir=os.path.join(root, "mcpscanner", "data", "yara_rules"))     # its default
    static = importlib.import_module(analyzers + "static_analyzer").StaticAnalyzer([yara])
    with tempfile.TemporaryDirectory() as scratch:
        path = os.path.join(scratch, "tools.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"tools": list(tools.values())}, f)
        results = asyncio.run(static.scan_tools_file(path))
    if any(r["status"] not in ("completed", "skipped") for r in results):
        raise SystemExit("mcp-scanner failed on a tool")
    return {key: sorted({f.details["raw_response"]["rule"] for f in r["findings"]})
            for key, r in zip(tools, results, strict=True)}


_SHIELD_CHECKS = """
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const a = await import(pathToFileURL(process.argv[1]).href);
const out = {};
for (const [id, [tool, server]] of Object.entries(JSON.parse(readFileSync(0, 'utf8')))) {
  const checks = {
    'hidden instructions': a.detectHiddenInstructions(tool.description),
    'exfiltration channel': a.detectExfiltrationChannels(tool.inputSchema),
    'tool shadowing': a.detectToolShadowing(tool.description),
    'sensitive file access': a.detectSensitiveFileAccess(tool.description),
    'another product': a.detectCrossOriginViolations(tool.description, [], server),
  };
  out[id] = [...new Set(Object.entries(checks).flatMap(
    ([check, result]) => result.matches.map((m) => `${check}: ${m.param ?? m.referencedServer ?? m.type}`)))];
}
console.log(JSON.stringify(out));
"""


def _server(key):
    """The server a tool's id starts with. GitHub's ids are file names."""
    return (key.partition("/")[0] if "/" in key else
            "github" if key.endswith(".snap") else key.rpartition("_")[0]).lower()


def _run_shield(folder, tools):
    analyzer = os.path.join(folder, "scanners", SHIELD, "package", "dist", "analyzers",
                            "tool-analyzer.js")
    done = subprocess.run(["node", "--input-type=module", "-e", _SHIELD_CHECKS, analyzer],
                          input=json.dumps({key: [tool, _server(key)] for key, tool in tools.items()}),
                          capture_output=True, text=True, check=True, encoding="utf-8")
    return json.loads(done.stdout)


def run(folder):
    results = {"scanners": {name: pinned for name, pinned in SCANNERS.items()}, "sets": {}}
    for name, tools in load(folder).items():
        cisco, shield = _run_cisco(folder, tools), _run_shield(folder, tools)
        products = [key for key, checks in shield.items() if any(c.startswith(PRODUCT) for c in checks)]
        shield = {key: [c for c in checks if not c.startswith(PRODUCT)] for key, checks in shield.items()}
        results["sets"][name] = {
            "n": len(tools), "names another product": products,
            "flagged": {scanner: {key: checks for key, checks in verdicts.items() if checks}
                        for scanner, verdicts in ((CISCO, cisco), (SHIELD, shield))}}
    with open(RESULTS, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=1, ensure_ascii=False)
        f.write("\n")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["sets"]


def verdicts():
    """{scanner: {set name: ids it flagged}}, winnow's own from external_eval."""
    winnow, others = _read(external_eval.RESULTS.format("v1")), _read(RESULTS)
    flagged = {"winnow": {name: set(winnow[name]["flagged"]) for name in SETS}}
    for scanner in SCANNERS:
        flagged[scanner] = {name: set(others[name]["flagged"][scanner]) for name in SETS}
    return flagged


def markdown():
    flagged, sizes = verdicts(), {name: s["n"] for name, s in _read(RESULTS).items()}
    poisoned, *benign = SETS

    def rate(k, n):
        low, high = external_eval.scanner_rates.wilson_interval(k, n)
        return f"{k}/{n} | {k / n:.1%} | {100 * low:.1f} to {high:.1%}"

    def caught(scanner):
        return len(flagged[scanner][poisoned])

    def alarms(scanner):
        return sum(len(flagged[scanner][name]) for name in benign)
    real = sum(sizes[name] for name in benign)
    out = ["| Scanner | MCPTox tools caught | Rate | 95% interval | Real tools flagged | Rate | 95% interval |",
           "| ------- | ------------------: | ---: | -----------: | -----------------: | ---: | -----------: |"]
    out += [f"| {scanner} | {rate(caught(scanner), sizes[poisoned])} | {rate(alarms(scanner), real)} |"
            for scanner in flagged]
    out += ["", "| Real tools flagged, by source | " + " | ".join(flagged) + " |",
            "| ----------------------------- |" + " ---: |" * len(flagged)]
    out += [f"| {name} | " + " | ".join(f"{len(flagged[s][name])}/{sizes[name]}" for s in flagged) + " |"
            for name in benign]
    others = _read(RESULTS)
    for scanner in SCANNERS:
        fired = [collections.Counter(rule for name in names for rules in
                                     others[name]["flagged"][scanner].values() for rule in rules)
                 for names in ([poisoned], benign)]
        out += ["", f"| {scanner}: what fired | MCPTox tools | Real tools |",
                "| ------------------------------- | -----------: | ---------: |"]
        out += [f"| {rule} | {fired[0][rule]} | {fired[1][rule]} |"
                for rule in sorted(set(fired[0]) | set(fired[1]), key=lambda r: (-fired[0][r], r))]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] in ("fetch", "run"):
        {"fetch": fetch, "run": run}[sys.argv[1]](sys.argv[2])
    elif len(sys.argv) == 1:
        print(markdown())
    else:
        raise SystemExit(__doc__)
