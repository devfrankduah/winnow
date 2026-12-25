"""Checks that the evaluation data hasn't changed since it was frozen.

frozen_data.json lists the sha256 of every file external_eval.py fetches and of
winnow's own two sets of definitions. external_eval.load() calls verify() before
it reads anything, so a score can't come from other data, and the tests check
winnow's own sets on every run.

No scanner rule may be tuned on this data. A changed hash means a different
test, and its results can't be compared with the ones in docs/evaluation.md.

    python experiments/frozen_data.py DIR    check the data fetched into DIR
"""

from __future__ import annotations

import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from experiments import scanner_rates  # noqa: E402

MANIFEST = os.path.join(ROOT, "experiments", "frozen_data.json")


def manifest():
    with open(MANIFEST, encoding="utf-8") as f:
        return json.load(f)


def fetched_hashes(folder):
    """{path in folder, with forward slashes: sha256} for every fetched file."""
    hashes = {}
    for here, folders, names in os.walk(folder):
        # scanners/ is other_scanners.py's, which pins its own downloads
        folders[:] = [f for f in folders if f != ".git" and not (here == folder and f == "scanners")]
        for name in names:
            path = os.path.join(here, name)
            with open(path, "rb") as f:
                hashes[os.path.relpath(path, folder).replace(os.sep, "/")] = (
                    hashlib.sha256(f.read()).hexdigest())
    return hashes


def own_hashes():
    """{set: sha256} for winnow's own definitions, hashed as canonical JSON: some
    are built by code, and a checkout can change a file's line endings."""
    return {name: hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()
            for name, items in (("poisoned", scanner_rates.corpus()),
                                ("benign", scanner_rates.BENIGN),
                                ("benign, 16 languages", scanner_rates.BENIGN_SET))}


def verify(folder, frozen=None):
    """Exit with the names of the files that were changed, added or removed."""
    frozen = manifest()["fetched"] if frozen is None else frozen
    found = fetched_hashes(folder)
    different = sorted(path for path in frozen.keys() | found.keys()
                       if frozen.get(path) != found.get(path))
    if different:
        raise SystemExit(f"{len(different)} file(s) in {folder} aren't the frozen data: "
                         + ", ".join(different[:5]))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    verify(sys.argv[1])
    print(f"all {len(manifest()['fetched'])} files are the frozen ones")
