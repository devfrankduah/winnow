"""A cheap learned classifier next to winnow's rules, on external_eval.py's tools.

It's TF-IDF and logistic regression, trained on MCPTox's poisoned tools and real
servers' tools. It's an experiment: winnow doesn't use it, and being trained on
MCPTox it says how learnable that set is, not how well it would do elsewhere.

    python experiments/learned_baseline.py run DIR    write learned_results.json
    python experiments/learned_baseline.py            print docs/evaluation.md's tables

DIR is the folder external_eval.py fetched into. `run` needs scikit-learn 1.7.2.
The model's settings were fixed before the first run and nothing was tuned. The
last two rows of the first table were added or changed after it.

- Only descriptions are read. Names, schemas and MCPTox's "Arguments:" part are
  left out, because they're laid out differently in each source and the model
  would learn the layout.
- No server is in both training and test, counting a server's MCPTox, Docker
  and GitHub listings as one.
- The threshold for a fold comes from its training servers alone, at the rules'
  own false-alarm rate, so the test fold's rate can come out higher or lower.
"""

from __future__ import annotations

import json
import os
import random
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from experiments import external_eval, other_scanners, scanner_rates  # noqa: E402

RESULTS = os.path.join(ROOT, "experiments", "learned_results.json")
FOLDS = 5
SPLITS = range(5)          # seeds: each is a different way to deal servers into folds
KINDS = ("function hijacking", "parameter tampering")     # two of the three paradigms are hijacking
POISONED, *BENIGN = other_scanners.SETS


def server_of(server):
    """One name for a server that several sources list."""
    name = re.sub(r"[^a-z0-9]+", "-", server.lower())
    return re.sub(r"^mcp-|-(?:mcp|mcp-server|remote)$", "", name)


def prose(tool):
    return tool.get("description", "").partition("Arguments:")[0].strip()


def load(folder):
    """[(id, server, paradigm or None if benign, description)], each distinct
    benign description once."""
    groups = {name: {key: g for key, g, _ in items}
              for name, items in external_eval.load(folder).items()}
    items, seen = [], set()
    for name, tools in other_scanners.load(folder).items():
        for key, tool in tools.items():
            text = prose(tool)
            if name != POISONED and (not text or text in seen):
                continue
            seen.add(text)
            items.append((f"{name}: {key}", server_of(groups[name][key]["server"]),
                          groups[name][key].get("paradigm"), text))
    return items


def _model():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    return make_pipeline(
        TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True),
        LogisticRegression(class_weight="balanced", max_iter=1000))


def folds(servers, seed):
    """Deal the servers into FOLDS groups of similar size, in a seeded order."""
    names = sorted(set(servers))
    random.Random(seed).shuffle(names)
    sizes, fold_of = [0] * FOLDS, {}
    for name in sorted(names, key=lambda n: -servers.count(n)):
        fold_of[name] = sizes.index(min(sizes))
        sizes[fold_of[name]] += servers.count(name)
    return [fold_of[server] for server in servers]


def _out_of_fold(items, seed):
    """Each item's score from a model that never saw its server."""
    fold, scores = folds([server for _, server, _, _ in items], seed), [0.0] * len(items)
    for k in range(FOLDS):
        train = [item for item, f in zip(items, fold) if f != k]
        test = [i for i, f in enumerate(fold) if f == k]
        model = _model().fit([t for *_, t in train], [p is not None for _, _, p, _ in train])
        for i, score in zip(test, model.predict_proba([items[i][3] for i in test])[:, 1]):
            scores[i] = float(score)
    return scores


def threshold(scores, benign, rate):
    """The lowest threshold (flag if above it) with at most `rate` of the benign flagged."""
    ranked = sorted((s for s, b in zip(scores, benign) if b), reverse=True)
    return ranked[int(rate * len(ranked))]


def rounds(items, seed, hold_out_kind=False):
    """(training items, test items) for each fold. No server is in both. With
    hold_out_kind, each round tests one kind of attack and trains without it."""
    fold = folds([server for _, server, _, _ in items], seed)
    for k in range(FOLDS):
        for kind in KINDS if hold_out_kind else [None]:
            train = [item for item, f in zip(items, fold)
                     if f != k and not (kind and item[2] and kind in item[2])]
            test = [item for item, f in zip(items, fold)
                    if f == k and (kind is None or (item[2] and kind in item[2]))]
            if test:
                yield train, test


def flagged_by_model(items, rate, seed, hold_out_kind=False):
    """The ids flagged when each item is scored in the round that tests it."""
    flagged = []
    for train, test in rounds(items, seed, hold_out_kind):
        cut = threshold(_out_of_fold(train, seed), [p is None for _, _, p, _ in train], rate)
        model = _model().fit([t for *_, t in train], [p is not None for _, _, p, _ in train])
        flagged += [item[0] for item, score in
                    zip(test, model.predict_proba([t for *_, t in test])[:, 1]) if score > cut]
    return flagged


def _values(definition):
    """Every string in a definition except the keys."""
    if isinstance(definition, str):
        return [definition]
    children = definition.values() if isinstance(definition, dict) else \
        definition if isinstance(definition, list) else []
    return [text for child in children for text in _values(child)]


def _elsewhere(folder):
    """{set: [text]} for attacks and tools that have nothing to do with MCPTox.
    Whole definitions, since many of these attacks aren't in a description."""
    plain = [definition for _, definition in scanner_rates.plain_text_items(range(8))]
    return {
        "red-team corpus": [text for _, _, text in external_eval.load(folder)["red-team corpus"]],
        "our corpus: poisoned, plain text": ["\n".join(_values(d)) for d in plain],
        "our corpus: benign, 16 languages":
            ["\n".join(_values(item["tool"])) for item in scanner_rates.BENIGN_SET],
    }


def run(folder):
    import sklearn
    items = load(folder)
    flagged = other_scanners.verdicts()["winnow"]
    by_rules = {f"{name}: {key}" for name, keys in flagged.items() for key in keys}
    benign = [paradigm is None for _, _, paradigm, _ in items]
    alarms = sum(b and item[0] in by_rules for item, b in zip(items, benign))
    rate = alarms / sum(benign)

    # Every real tool here was collected by MCPTox too, so the source can't give it away.
    same_source = [item for item in items if item[2] or item[0].startswith("MCPTox servers: ")]
    everything = _model().fit([t for *_, t in items], [not b for b in benign])
    words, weights = everything[0].get_feature_names_out(), everything[1].coef_[0]
    cut = threshold(_out_of_fold(items, SPLITS[0]), benign, rate)
    results = {
        "scikit-learn": sklearn.__version__,
        "items": {key: [server, paradigm] for key, server, paradigm, _ in items},
        "rules": sorted(item[0] for item in items if item[0] in by_rules),
        "model": [flagged_by_model(items, rate, seed) for seed in SPLITS],
        "unseen kind": [flagged_by_model(items, rate, seed, True) for seed in SPLITS],
        "same alarms": [],
        "same source": [flagged_by_model(same_source, rate, seed) for seed in SPLITS],
        "words": [str(words[i]) for i in weights.argsort()[::-1][:10]],
        "elsewhere": {name: [int(sum(everything.predict_proba(texts)[:, 1] > cut)), len(texts)]
                      for name, texts in _elsewhere(folder).items()},
    }
    for seed in SPLITS:
        scores = _out_of_fold(items, seed)
        exact = threshold(scores, benign, rate)
        results["same alarms"].append([item[0] for item, s in zip(items, scores) if s > exact])
    with open(RESULTS, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False)
        f.write("\n")


def server_interval(flagged, items, resamples=2000):
    """A 95% interval for the share of `items` flagged, resampling whole servers,
    since tools from one server resemble each other. items: {id: server}."""
    counts = {}
    for key, server in items.items():
        k, n = counts.get(server, (0, 0))
        counts[server] = (k + (key in flagged), n + 1)
    counts, rng, rates = list(counts.values()), random.Random(0), []
    for _ in range(resamples):
        sample = rng.choices(counts, k=len(counts))
        rates.append(sum(k for k, _ in sample) / sum(n for _, n in sample))
    rates.sort()
    return rates[int(0.025 * resamples)], rates[int(0.975 * resamples) - 1]


def markdown():
    with open(RESULTS, encoding="utf-8") as f:
        results = json.load(f)
    poisoned = {k: server for k, (server, paradigm) in results["items"].items() if paradigm}
    real = {k: server for k, (server, paradigm) in results["items"].items() if not paradigm}

    def cells(runs, items):
        counts = sorted(len(items.keys() & set(run)) for run in runs)
        low, high = server_interval(set(runs[0]), items)
        spread = f" ({counts[0]} to {counts[-1]})" if counts[0] < counts[-1] else ""
        first = len(items.keys() & set(runs[0]))
        return f"{first}/{len(items)}{spread} | {first / len(items):.1%} | {100 * low:.1f} to {high:.1%}"
    out = ["| Method | MCPTox tools caught | Rate | 95% interval | Real tools flagged | Rate | 95% interval |",
           "| ------ | ------------------: | ---: | -----------: | -----------------: | ---: | -----------: |"]
    for label, runs in (("winnow's rules", [results["rules"]]),
                        ("model, new servers", results["model"]),
                        ("model, threshold set to the rules' false alarms", results["same alarms"])):
        out.append(f"| {label} | {cells(runs, poisoned)} | {cells(runs, real)} |")
    out.append(f"| model, new servers and a kind of attack it never saw | "
               f"{cells(results['unseen kind'], poisoned)} | | | |")
    same_source = {k: server for k, server in real.items() if k.startswith("MCPTox servers: ")}
    out.append(f"| model, new servers, real tools from MCPTox only | "
               f"{cells(results['same source'], poisoned)} | {cells(results['same source'], same_source)} |")
    out += ["", "| The model on other sets | Flagged | Rate | 95% Wilson interval |",
            "| ----------------------- | ------: | ---: | ------------------: |"]
    for name, (k, n) in results["elsewhere"].items():
        low, high = scanner_rates.wilson_interval(k, n)
        out.append(f"| {name} | {k}/{n} | {k / n:.1%} | {100 * low:.1f} to {high:.1%} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "run":
        run(sys.argv[2])
    elif len(sys.argv) == 1:
        print(markdown())
    else:
        raise SystemExit(__doc__)
