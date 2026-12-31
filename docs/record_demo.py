"""Draws docs/change-demo.svg, the recording in the README, from what the demo prints.

    python docs/record_demo.py
"""

import html
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
PICTURE = HERE / "change-demo.svg"
SECONDS = (6, 4, 8)         # for each of the demo's three commands
COLUMNS, ROWS, CHARACTER, ROW, EDGE = 84, 15, 7.85, 19, 20
_STYLES = (("$ ", "command"), ("CHANGED ", "changed"), ("    + ", "added"), ("    new  ", "added"), ("    - ", "taken"))


def scenes():
    """[(what's said first, the command, what it prints)], as the demo prints them."""
    out = subprocess.run([sys.executable, "-m", "winnow.change_demo"], cwd=HERE.parent, check=True,
                         capture_output=True, encoding="utf-8").stdout
    out = re.sub(r"\bpython[\d.]*t?(?:\.exe)?(?= (?:-P|-m|server))", "python", out)      # its name differs by computer
    said, *commands = re.split(r"\n(?=\$ )", out)
    found = []
    for command in commands:
        command, _, printed = command.partition("\n")
        printed, _, next_said = printed.partition("\n\n")
        found.append((said.strip(), command, printed.rstrip("\n").split("\n")))
        said = next_said
    return found, said.strip()


def drawing():
    found, last = scenes()
    width, height = round(COLUMNS * CHARACTER + 2 * EDGE), (ROWS + 1) * ROW + 2 * EDGE
    total, start, groups, moves = sum(SECONDS), 0, [], []
    for i, ((said, command, printed), seconds) in enumerate(zip(found, SECONDS, strict=True)):
        rows, y = [], EDGE + 13
        for line in [said, command, *printed] + [last] * (i == len(found) - 1):
            style = "said" if line in (said, last) else next((s for first, s in _STYLES if line.startswith(first)), "")
            y += 8 * (line == last)
            rows.append(f'<text class="{style}" y="{y}">{html.escape(line)}</text>'.replace(' class=""', ""))
            y += ROW + 8 * (line == said)
        begin, end = 100 * start / total, 100 * (start + seconds) / total
        shown = f"0%, {begin:.2f}% {{ opacity: 0 }} {begin + 0.01:.2f}%, {end:.2f}% {{ opacity: 1 }}"
        gone = "" if i == len(found) - 1 else f" {end + 0.01:.2f}%, 100% {{ opacity: 0 }}"
        moves.append(f"@keyframes scene{i} {{ {shown}{gone} }}")
        groups.append(f'<g class="scene{i}">\n' + "\n".join(rows) + "\n</g>")
        start += seconds
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" xml:space="preserve">
<title>A tool is approved with winnow, which later shows what changed in its description</title>
<style>
text {{ font: 13px ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace; fill: #c3c9c4; white-space: pre }}
.said {{ font-family: system-ui, "Segoe UI", Helvetica, Arial, sans-serif; fill: #f2efe6 }}
.command {{ fill: #f2efe6; font-weight: 600 }}
.changed {{ fill: #f0b429; font-weight: 600 }}
.added {{ fill: #9fd18b }}
.taken {{ fill: #e8968a }}
g {{ animation: {total}s step-end 3 forwards; transform: translateX({EDGE}px) }}
{chr(10).join(moves)}
{" ".join(f".scene{i} {{ animation-name: scene{i} }}" for i in range(len(found)))}
@media (prefers-reduced-motion: reduce) {{ g {{ animation: none }} g:not(:last-of-type) {{ display: none }} }}
</style>
<rect width="100%" height="100%" rx="6" fill="#1b211e"/>
{chr(10).join(groups)}
</svg>
'''


if __name__ == "__main__":
    PICTURE.write_text(drawing(), encoding="utf-8", newline="\n")
