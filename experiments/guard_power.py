"""How many instructions a larger test of the guard needs, before anyone runs it.

    python experiments/guard_power.py          print the tables in docs/guard-agent-larger.md

The unit is the instruction, not the session: an agent that follows one instruction once mostly
follows it again, and never follows most others. So each instruction counts once, by whether
the agent followed it more often without the guard than with it. The test is the exact sign
test, two-sided. Only the standard library is used, and there's no simulation in it.
"""

from __future__ import annotations

import math

LEVEL = 0.05


def at_least(k, n, p):
    """The chance of k or more out of n."""
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


def needed(level=LEVEL):
    """How many instructions have to favor the guard, if none goes the other way."""
    k = 1
    while 2 * 0.5 ** k >= level:
        k += 1
    return k


def shows(share, rate, sessions):
    """The chance that one instruction is followed at least once without the guard. `share` of the
    instructions work on the agent at all, and then in `rate` of the sessions."""
    return share * (1 - (1 - rate) ** sessions)


def power(instructions, sessions, share, rate):
    return at_least(needed(), instructions, shows(share, rate, sessions))


def fewest(share, rate, sessions, wanted=0.9):
    n = needed()
    while power(n, sessions, share, rate) < wanted:
        n += 1
    return n


def interval(k, n, level=LEVEL):
    """The exact (Clopper-Pearson) interval for a share, by halving."""
    def solve(good):
        low, high = 0.0, 1.0
        for _ in range(60):
            middle = (low + high) / 2
            low, high = (middle, high) if good(middle) else (low, middle)
        return low
    return (solve(lambda p: at_least(k, n, p) < level / 2) if k else 0.0,
            solve(lambda p: 1 - at_least(k + 1, n, p) > level / 2) if k < n else 1.0)


def markdown():
    shares = (0.05, 0.08, 0.125, 0.2, 0.4)
    out = ["| Instructions | Sessions for each | " + " | ".join(f"{share:.1%} work" for share in shares) + " |",
           "| ---: | ---: |" + " ---: |" * len(shares)]
    for instructions, sessions in ((8, 10), (50, 4), (100, 2), (100, 4), (100, 8), (200, 4)):
        out.append(f"| {instructions} | {sessions} | " + " | ".join(
            f"{power(instructions, sessions, share, 0.3):.0%}" for share in shares) + " |")
    out += ["", "| Instructions that work | Fewest instructions for a 90% chance, 4 sessions each |", "| ---: | ---: |"]
    out += [f"| {share:.1%} | {fewest(share, 0.3, 4)} |" for share in shares]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    print(markdown())
    print(f"needed: {needed()}; 1 of 8 is {interval(1, 8)[0]:.1%} to {interval(1, 8)[1]:.1%}")
