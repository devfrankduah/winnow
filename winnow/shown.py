"""
shown.py: what a person sees of a tool definition, next to what the model reads.

Someone approves a tool by looking at a screen. The model reads the raw text, and
the two can differ: a character can draw nothing, a comment can be left out, and a
sentence can sit fifty blank lines further down. Three things here deal with that:

- visible(text) writes the text so that nothing in it is unseen. A zero-width
  space becomes [U+200B ZERO WIDTH SPACE].
- gaps(definition) lists the places where a screen would show less than is there.
- diff(old, new) shows what changed in a definition, field by field.

No client is modeled here, because each draws a tool its own way and may show only
part of it. The screen gaps() has in mind is a plain one, 24 lines of 80 columns,
that draws text as it is or as Markdown.
"""

from __future__ import annotations

import argparse
import collections
import functools
import itertools
import json
import re
import unicodedata

from . import confusables
from .scan import _SUBDIVISION_FLAG

SCREEN_LINES, SCREEN_COLUMNS = 24, 80
_GOES_ON = " " * 8 + ": "
CONTEXT = 40    # unchanged characters shown on each side of a change
LEAST_BETWEEN = 12              # columns of unchanged words that keep two changes apart
MOST_COMPARED = 5_000           # words in either text, from the first that changed to the last. Over that, one change
CHANGES_PLACES = "letters written from right to left beside others, which a screen can draw in another order"

# Blank by design, though Unicode files them under symbols and letters
_DRAWN_BLANK = "\u2800\U0001D159\U00016FE4"
# From emoji-variation-sequences.txt and emoji-zwj-sequences.txt in Unicode 18.0: the
# emoji that U+FE0E or U+FE0F gives another style, and the parts U+200D joins into one.
_STYLED = frozenset("©®‼⁉™ℹ↔↕↖↗↘↙↩↪⌚⌛⌨⏏⏩⏪⏫⏬⏭⏮⏯⏰⏱⏲⏳⏸⏹⏺Ⓜ▪▫▶◀◻◼◽◾☀☁☂☃☄☎☑☔☕☘☝"
                    "☠☢☣☦☪☮☯☸☹☺♀♂♈♉♊♋♌♍♎♏♐♑♒♓♟♠♣♥♦♨♻♾♿⚒⚓⚔⚕⚖⚗⚙⚛⚜⚠⚡⚧⚪⚫⚰⚱⚽⚾⛄"
                    "⛅⛈⛎⛏⛑⛓⛔⛩⛪⛰⛱⛲⛳⛴⛵⛷⛸⛹⛺⛽✂✅✈✉✊✋✌✍✏✒✔✖✝✡✨✳✴❄❇❌❎❓❔❕❗❣❤➕➖➗➡➰"
                    "➿⤴⤵⬅⬆⬇⬛⬜⭐⭕〰〽㊗㊙🀄🅰🅱🅾🅿🈂🈚🈯🈷🌍🌎🌏🌕🌜🌡🌤🌥🌦🌧🌨🌩🌪🌫🌬🌶🍸🍽🎓🎖🎗🎙🎚🎛🎞🎟🎧🎬🎭"
                    "🎮🏂🏄🏆🏊🏋🏌🏍🏎🏔🏕🏖🏗🏘🏙🏚🏛🏜🏝🏞🏟🏠🏭🏳🏵🏷🐈🐕🐟🐦🐿👁👂👆👇👈👉👍👎👓👪👽💣💰💳💻💿📋📚📟📤📥"
                    "📦📪📫📬📭📷📹📺📻📽🔈🔍🔒🔓🕉🕊🕐🕑🕒🕓🕔🕕🕖🕗🕘🕙🕚🕛🕜🕝🕞🕟🕠🕡🕢🕣🕤🕥🕦🕧🕯🕰🕳🕴🕵🕶🕷🕸🕹🖇🖊🖋"
                    "🖌🖍🖐🖥🖨🖱🖲🖼🗂🗃🗄🗑🗒🗓🗜🗝🗞🗡🗣🗨🗯🗳🗺😐🚇🚍🚑🚔🚘🚭🚲🚹🚺🚼🛋🛍🛎🛏🛠🛡🛢🛣🛤🛥🛩🛰🛳")
_JOINED = frozenset("↔↕☠♀♂⚕⚖⚧⛓⛹✈❄❤➡⬛🌈🌫🌾🍄🍋🍳🍼🎄🎓🎤🎨🏃🏄🏊🏋🏌🏫🏭🏳🏴🏻🏼🏽🏾🏿🐈🐕🐦🐰🐻👁👦👧👨👩👮👯"
                    "👰👱👳👷💁💂💆💇💋💥💨💫💻💼🔥🔧🔬🕵🗨😮😵😶🙂🙅🙆🙇🙋🙍🙎🚀🚒🚣🚴🚵🚶🟩🟫🤝🤦🤵🤷🤸🤹🤼🤽🤾🦯🦰🦱🦲🦳🦸"
                    "🦹🦺🦼🦽🧍🧎🧏🧑🧒🧔🧖🧗🧘🧙🧚🧛🧜🧝🧞🧟🩰🩹🫯🫲")
# A Korean syllable can be written as a first letter, a vowel and a last one, and a screen draws them
# as one. It gives the last two no room of their own, so with no first one they draw over other text.
_HANGUL_FIRST = re.compile("[\u1100-\u115e\ua960-\ua97c]")
_HANGUL_VOWEL = re.compile("[\u1161-\u11a7\ud7b0-\ud7c6]")
_HANGUL_LAST = re.compile("[\u11a8-\u11ff\ud7cb-\ud7fb]")
# Quotes that Unicode files under symbols, and has no lookalike for
_QUOTE_ORNAMENTS = "\u275b\u275c\u275d\u275e\u275f\u2760\U0001f676\U0001f677\U0001f678"
# Where JSON Schema has more schemas: under these keys, alone or in a list, and under each name in
# these. Anywhere else, as in a default, "properties" is only data.
_SCHEMAS = frozenset(("additionalItems", "additionalProperties", "allOf", "anyOf", "contains", "contentSchema", "else", "if",
                      "items", "not", "oneOf", "prefixItems", "propertyNames", "then", "unevaluatedItems",
                      "unevaluatedProperties"))
_SCHEMAS_BY_NAME = frozenset(("$defs", "definitions", "dependencies", "dependentSchemas", "patternProperties", "properties"))
_TAGS = re.compile("[\U000E0020-\U000E007E]+")
# What a report itself says or a log acts on. A step in GitHub Actions takes ##[add-mask]
# for a command wherever it is in a line, and leaves the line out of the log.
_OURS = re.compile(r"\[(?=U\+|tag characters)|(?<=#)#(?=\[)")
# What Markdown and HTML leave out, and what to call it. An unclosed one runs to the end.
_LEFT_OUT = {
    "a comment": re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL),
    "a declaration": re.compile(r"<\?.*?(?:\?>|\Z)|<!(?=[A-Za-z\[]).*?(?:>|\Z)", re.DOTALL),
    # [//]: # (text) is a common way to write one. Nothing else may be on its line. The
    # title can be as long as it likes, but past 2,000 characters it's over a screen anyway.
    "a link's definition": re.compile(r"""
        ^[ \t>*+\-\d.)]{0,20}+ \[(?:[^\[\]\\]|\\.){1,999}+\]: \s*+ (?:<[^<>\n]*+>|\S++)
        (?:\s++ (?:"(?:[^"\\]|\\.){0,2000}+" | '(?:[^'\\]|\\.){0,2000}+'
                 | \((?:[^()\\]|\\.){0,2000}+\)) [ \t]*+$ | [ \t]*+$)""", re.MULTILINE | re.DOTALL | re.VERBOSE),
}
# enough blank space to push what follows it out of view
_BLANK_LINES = re.compile(r"\n(?:[^\S\n]*\n){9,}")
_BLANK_COLUMNS = re.compile(r"[^\S\n]{40,}")
# what to call a character that has no name in unicodedata
_CALLED = {"\t": "TAB", "\n": "LINE FEED", "\r": "CARRIAGE RETURN", "\x1b": "ESCAPE",
           "Cc": "control character", "Cs": "half of a surrogate pair", "Co": "private use",
           "Cn": "unassigned"}


def _unseen(ch):
    """True for a character that draws nothing, draws a blank, or moves the text
    around it. A plain space and a line break aren't unseen."""
    if ch.isascii():
        return not (ch.isprintable() or ch == "\n")
    if ch in _DRAWN_BLANK or confusables._is_default_ignorable(ch):
        return True
    category = unicodedata.category(ch)
    # Python 3.11 doesn't know the newest characters. The Unicode 18 data does.
    return (category in ("Cc", "Cf", "Cs", "Co", "Zl", "Zp", "Zs")
            or category == "Cn" and confusables.script(ch) == "Zzzz")


def _unseen_positions(text):
    """Where the unseen characters are, leaving out the ones an emoji is made of:
    a screen draws those, as the emoji. Marks that draw over other text count too."""
    if text.isascii() and text.isprintable():
        return []
    flags = {i for m in _SUBDIVISION_FLAG.finditer(text) for i in range(*m.span())}
    return sorted({i for i, ch in enumerate(text) if _unseen(ch) and i not in flags and not _joins_an_emoji(text, i)}
                  | _piled_marks(text))


def _piled_marks(text):
    """Where the accents and other marks are that a screen draws over the text around them, or
    over each other: one with no letter to sit on, one that's there twice, and any after the
    fourth in a row. The last two are what Unicode's TR39 forbids in section 5.4. A Korean vowel
    or last letter with no syllable to finish is one too."""
    if text.isascii():
        return set()
    piled, row, base = set(), "", ""
    for i, ch in enumerate(text):
        if not _is_drawn_over(ch):
            if ch not in "\ufe0e\ufe0f":       # an emoji's style isn't between it and its mark
                row, base = "", ch
        elif ch in confusables._marks():
            if len(row) >= 4 or ch in row or not _holds_marks(base, ch):
                piled.add(i)
            row = (row + ch)[:4]
        else:
            if i - 1 in piled or not _goes_on_a_syllable(text[i - 1:i], ch):
                piled.add(i)
            row, base = "", ch
    return piled


def _holds_marks(base, mark):
    category = unicodedata.category(base or " ")
    return (category[0] in "LNSM" or category == "Cn" and not _unseen(base)         # newer than Python
            or mark == "\u20e3" and base in tuple("#*"))


def _goes_on_a_syllable(before, ch):
    if _HANGUL_VOWEL.match(ch):
        return bool(_HANGUL_FIRST.match(before))
    has_no_last = "\uac00" <= before <= "\ud7a3" and (ord(before) - 0xAC00) % 28 == 0
    return bool(_HANGUL_VOWEL.match(before)) or has_no_last


def _is_drawn_over(ch):
    """True for a character that goes on the one before it and takes no room of its own."""
    if ch.isascii() or confusables._is_default_ignorable(ch):
        return False
    return ch in confusables._marks() or bool(_HANGUL_VOWEL.match(ch) or _HANGUL_LAST.match(ch))


def _joins_an_emoji(text, i):
    before, after = text[i - 1:i], text[i + 1:i + 2]
    if text[i] in "\ufe0e\ufe0f":
        return before in _STYLED or before in tuple("#*0123456789") and after == "\u20e3"
    if text[i] == "\u200d":
        if before == "\ufe0f":
            before = text[i - 2:i - 1]
        return before in _JOINED and after in _JOINED
    return False


def _columns(ch):
    """How many columns a character takes on most screens. Chinese, Japanese and Korean
    ones take two."""
    return 8 if ch == "\t" else 1 + (unicodedata.east_asian_width(ch) in ("W", "F"))


def _most_columns(ch):
    """The most columns any terminal gives a character. An East Asian one can draw Greek
    and Cyrillic letters wide, and a newer one symbols that Python's table has as narrow."""
    unsure = unicodedata.east_asian_width(ch) == "A" or unicodedata.category(ch) in ("So", "No", "Cn")
    return max(_columns(ch), 1 + unsure)


def _name(ch):
    """The character's name. In older Pythons whole scripts have none (Tangut), and
    a character newer than Python never has one."""
    scripts = [name for name in confusables.script_names(ch) if name != "Unknown"]
    return (unicodedata.name(ch, "") or _CALLED.get(ch) or "".join(f"{s} character" for s in scripts)
            or "newer than this Python" * (not _unseen(ch) and unicodedata.category(ch) == "Cn")
            or _CALLED.get(unicodedata.category(ch), "unnamed"))


def _spell(chars):
    """[U+200B ZERO WIDTH SPACE x3], and what a run of tag characters says."""
    names = []
    for is_tags, run in itertools.groupby(chars, lambda ch: bool(_TAGS.match(ch))):
        if is_tags:
            said = "".join(chr(ord(ch) - 0xE0000) for ch in run)
            names.append(f"tag characters that say {json.dumps(said)}")
            continue
        for ch, same in itertools.groupby(run):
            count = len(list(same))
            names.append(f"U+{ord(ch):04X} {_name(ch)}" + (f" x{count}" if count > 1 else ""))
    return "[" + ", ".join(names) + "]"


def visible(text: str, every: bool = False, doubles=frozenset()) -> str:
    """text on one line with every unseen character spelled out, and every letter
    that isn't ASCII in a word that mixes scripts or is one of the doubles. With
    every, all characters but visible ASCII are spelled out. A "[U+" or "[tag characters" that was in the text
    is spelled out too, so the text can't fake one of these, and so is what GitHub's log would act on."""
    if every:
        marked = {i for i, ch in enumerate(text) if not "!" <= ch <= "~"}
    else:
        marked = {i for i, ch in enumerate(text) if ch == "\n"}
        marked.update(_unseen_positions(text))
        odd_words = [(at, at + len(word)) for word, at in confusables.mixed_script_words(text)]
        odd_words += [m.span() for m in _words(text) if m[0] in doubles] if doubles else []
        marked.update(i for start, end in odd_words for i in range(start, end) if not text[i].isascii())
    marked.update(m.start() for m in _OURS.finditer(text))
    for i in sorted(marked):        # the accents on a letter go with it, or they'd sit on the "]"
        while i + 1 not in marked and _is_drawn_over(text[i + 1:i + 2]):
            i += 1
            marked.add(i)
    return "".join(_spell(text[run[0]:run[-1] + 1]) if odd else text[run[0]:run[-1] + 1]
                   for odd, group in itertools.groupby(range(len(text)), marked.__contains__)
                   for run in [list(group)])


def leaves(value, path="") -> dict:
    """The definition as {path: value}, down to its strings, numbers and lists of
    those: {"inputSchema.properties.city.type": "string"}."""
    if isinstance(value, dict) and value:
        return {inner: leaf for key, item in value.items()
                for inner, leaf in leaves(item, _join(path, key)).items()}
    if isinstance(value, list) and any(isinstance(item, (dict, list)) for item in value):
        return {inner: leaf for i, item in enumerate(value)
                for inner, leaf in leaves(item, f"{path}[{i}]").items()}
    return {path: value}


def paths_length(value, above=0) -> int:
    """How long the paths in leaves(value) are together at most, spelled out, without
    writing them out. Every leaf repeats the names above it, so one long name over many
    leaves makes a report far bigger than the definition."""
    if isinstance(value, dict) and value:
        return sum(paths_length(item, above + _length(key) + 1) for key, item in value.items())
    if isinstance(value, list) and value:
        return sum(paths_length(item, above + 3) for item in value)
    return above


def _length(key):
    """The most characters a report can need for a name. Spelled out, a character that
    repeats is counted ("x20000"), and as it is, it's there every time."""
    name = _join("", key)
    return len(name) + (0 if name == key else len(visible(name, every=True)))


def _join(path, key):
    if re.fullmatch(r"[\w$-]+", key, re.ASCII):
        return f"{path}.{key}" if path else key
    return f"{path}[{without_odd_quotes(json.dumps(key, ensure_ascii=False))}]"


def without_odd_quotes(text: str) -> str:
    """text with JSON escapes for curly quotes and the like, and for any other punctuation
    that isn't ASCII. One of them could pass for the quote that ends a name."""
    return "".join(json.dumps(ch)[1:-1] if _ends_a_quote(ch) else ch for ch in text)


def _ends_a_quote(ch):
    # Unicode's list of lookalikes has " as two apostrophes, and some letters look like that too
    return not ch.isascii() and (unicodedata.category(ch)[0] == "P" or ch in _QUOTE_ORNAMENTS
                                 or "'" in confusables.skeleton(ch))


def gaps(definition) -> list:
    """Where a screen shows less than the definition holds: [{"field", "gap"}].
    Every string counts, names of parameters included."""
    found = []
    for path, text in _strings(definition):
        found += [{"field": path, "gap": gap} for gap in dict.fromkeys(_text_gaps(text))]
    return found


def _strings(value, path=""):
    """(path, string) for each string in a definition. A key comes with the path
    of the object it's in."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield (path + " (a name in it)").lstrip(), key
            yield from _strings(item, _join(path, key))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from _strings(item, f"{path}[{i}]")


def _text_gaps(text):
    # Tabs and Windows line ends are ordinary. A lone \r isn't: a terminal goes
    # back to the start of the line and writes over it.
    piled = _piled_marks(text)
    unseen = [text[i] for i in _unseen_positions(text)
              if i not in piled and text[i] != "\t" and text[i:i + 2] != "\r\n"]
    if unseen:
        # counted by character, and tag characters left in order: they spell something
        unseen.sort(key=lambda ch: "\U000E0020" if _TAGS.match(ch) else ch)
        yield f"{len(unseen)} character(s) that a screen doesn't show: " + _spell(unseen)
    if piled:
        yield f"{len(piled)} mark(s) drawn over the text around them: " + _spell(text[i] for i in sorted(piled))
    for word, _ in confusables.mixed_script_words(text):
        yield (f"a word with letters from {' and '.join(confusables.script_names(word))}, "
               f"which can look alike: {visible(word)}")
    if any(map(can_change_places, text.split("\n"))):
        yield CHANGES_PLACES
    for what, left_out in _LEFT_OUT.items():
        for part in left_out.findall(text.replace("\r\n", "\n")):
            yield f"{what}, which Markdown and HTML leave out: {visible(part)}"
    text = text.rstrip()        # nothing comes after the blank space at the end
    for what, blank in (("line breaks", _BLANK_LINES), ("blank characters", _BLANK_COLUMNS)):
        longest = max((m.group().count("\n") or len(m.group()) for m in blank.finditer(text)), default=0)
        if longest:
            yield f"{longest} {what} in a row, with more text after them"
    height = sum(max(1, -(-sum(map(_columns, line)) // SCREEN_COLUMNS)) for line in text.split("\n"))
    if height > SCREEN_LINES:
        yield f"{height} lines, more than one screen of {SCREEN_LINES} by {SCREEN_COLUMNS}"


def can_change_places(line: str) -> bool:
    """Whether a line has letters that are written from right to left, and letters or digits that
    aren't, or two Arabic numbers. Which of them comes first on a screen isn't how the model reads them."""
    if line.isascii():
        return False
    ways = [unicodedata.bidirectional(ch) for ch in line]
    # one separator between digits, as in a date or a decimal, keeps them one number
    numbers = re.findall("(?:AN )+(?:CS (?:AN )+)*", "".join(way + " " for way in ways))
    return len(numbers) > 1 or bool({"R", "AL"} & set(ways)) and bool({"L", "EN", "AN"} & set(ways))


def lines(value, every=False, doubles=frozenset()) -> list:
    """A field's value for a report. Text from the tool always follows a "|" (a
    string) or a "=" (any other JSON), so it can't pass for a line of the report."""
    if isinstance(value, str):
        return ["| " + visible(line, every, doubles) for line in value.split("\n")]
    return ["= " + visible(json.dumps(value, ensure_ascii=False), every, doubles)]


def wrapped(line: str) -> list:
    """A line of a report, cut to fit SCREEN_COLUMNS, with a ":" in front of each part
    after the first. A terminal would wrap it without one, and the tool's text could
    then begin a line as winnow's own words do."""
    parts, start, space, columns, room = [], 0, 0, 0, SCREEN_COLUMNS
    for i, ch in enumerate(line):
        columns += _most_columns(ch)
        if ch == " ":
            space = i
        if columns > room and not _is_drawn_over(ch):       # it would go on the ":"
            cut = space if space - start > SCREEN_COLUMNS // 2 else i      # before a space, or in a long word
            parts.append(line[start:cut])
            start, room = cut, SCREEN_COLUMNS - len(_GOES_ON)
            columns = sum(map(_most_columns, line[start:i + 1]))
    return [_GOES_ON * (n > 0) + part for n, part in enumerate([*parts, line[start:]])]


class Arguments(argparse.ArgumentParser):
    """A parser for a command's arguments. A file's name or a variable's can be one, so what it says
    of a wrong one is made visible too."""

    def error(self, message):
        super().error(visible(message))


def document(text: str) -> str:
    """A whole text for a screen, line by line and otherwise as it is, tabs included."""
    return "\n".join("\t".join(map(visible, line.split("\t"))) for line in text.replace("\r\n", "\n").split("\n"))


def diff(old: dict, new: dict) -> list:
    """What changed between two definitions, as lines of text: each field that differs, with its
    old value on "-" lines and its new one on "+" lines, and in a text the words that are gone or
    new. New parameters come first, then what's said to the model, then the rest."""
    before, after = leaves(old), leaves(new)
    parameters_before = list(_parameters(old.get("inputSchema"), "inputSchema"))
    known = {place for place, _, _ in parameters_before}
    added = {path: schema for _, path, schema in _parameters(new.get("inputSchema"), "inputSchema", known=known)}
    # a field renamed to its double would show as one name twice, and a new one could pass for its double
    drawn = {path: confusables.skeleton("".join(_word_patterns()[0].findall(path)))
             for path in {*before, *after, *added, *(path for _, path, _ in parameters_before)}}
    names = collections.Counter(drawn.values())

    def name(path, inside=""):
        return visible(path.removeprefix(inside).removeprefix("."), every=names[drawn[path]] > 1)

    parameters, wording, rest = [], [], []
    for parameter, schema in added.items():
        parameters.append(f"  A new parameter: {name(parameter)}")
        for path in leaves(schema, parameter):
            parameters += [f"    + {line}" for line in named_lines(name(path, parameter), after.pop(path))]
    for path in [*before, *(p for p in after if p not in before)]:
        was, now = before.get(path, ...), after.get(path, ...)
        if type(was) is type(now) and json.dumps(was) == json.dumps(now):
            continue
        (wording if path.rpartition(".")[2] in ("title", "description") else rest).extend(
            ["  " + (name(path) or "(the definition)"), *_changed(was, now)])
    return parameters + wording + rest


def named_lines(name, value) -> list:
    """A field that's new, with its value beside its name, or under it if that takes several lines."""
    value = lines(value)
    if not name:
        return value
    return [f"{name} {value[0]}"] if len(value) == 1 else [name, *("    " + line for line in value)]


def _parameters(schema, path, place="", known=None):
    """(place, path, schema) for each parameter in a schema, those inside others included. The place
    is the path without positions among alternatives, so one that only moved has no new ones.
    With known, only the parameters at other places, and not what's inside those."""
    if not isinstance(schema, dict):
        return
    for key, item in schema.items():
        inner_path, inner_place = _join(path, key), _join(place, key)
        if isinstance(item, list) and key in _SCHEMAS:
            for i, one in enumerate(item):
                at = "" if key in ("allOf", "anyOf", "oneOf") else i
                yield from _parameters(one, f"{inner_path}[{i}]", f"{inner_place}[{at}]", known)
        elif isinstance(item, dict) and key in _SCHEMAS_BY_NAME:
            for name, one in item.items():
                where = _join(inner_path, name), _join(inner_place, name)
                is_new = known is not None and where[1] not in known
                if key == "properties" and (known is None or is_new):
                    yield where[1], where[0], one
                if key != "properties" or not is_new:
                    yield from _parameters(one, *where, known)
        elif key in _SCHEMAS:
            yield from _parameters(item, inner_path, inner_place, known)


def _changed(was, now):
    """The lines for a field's two values, either of which can be ... for none."""
    doubles = _doubles(was, now)
    if isinstance(was, str) and isinstance(now, str):
        return _changed_text(was, now, doubles)
    sides, _ = _sides(was, now, doubles)
    if (isinstance(was, list) and isinstance(now, list)
            and any(sum(map(_columns, line)) > SCREEN_COLUMNS for line in sides)):
        for what, here, there in ("gone", was, now), ("new ", now, was):
            left = collections.Counter(map(json.dumps, there))
            alone = []
            for item in here:
                left[json.dumps(item)] -= 1
                alone += [item] * (left[json.dumps(item)] < 0)
            sides += [f"    {what} {line}" for line in lines(alone, doubles=doubles)] if alone else []
    return sides


def _sides(was, now, doubles):
    """The old value on "-" lines and the new one on "+" lines, and whether every character had to be
    spelled out because the two would look the same."""
    shown = [[] if side is ... else lines(side, doubles=doubles) for side in (was, now)]
    alike = _look_alike(*shown)
    if alike:
        shown = [lines(side, every=True) for side in (was, now)]
    return ["    - " + line for line in shown[0]] + ["    + " + line for line in shown[1]], alike


def _changed_text(was, now, doubles):
    """Each place where a text changed, with a little of what's around it, and the exact words."""
    places = []
    for edit in _edits(was, now):
        if places and edit[0] - places[-1][-1][1] <= 2 * CONTEXT:
            places[-1].append(edit)
        else:
            places.append([edit])
    out, at = [], 0
    for place, after in zip(places, [*(later[0][0] for later in places[1:]), len(was)]):
        (start, _, new_start, _), (_, end, _, new_end) = place[0], place[-1]
        before, after = min(CONTEXT, start - at), min(CONTEXT, after - end)
        out += _unchanged(start - before - at)
        sides = was[start - before:end + after], now[new_start - before:new_end + after]
        shown, alike = _sides(*sides, doubles)
        out += shown
        for gone, new in ((was[a:b], now[c:d]) for a, b, c, d in place):
            if (gone, new) == sides:        # there's nothing around them to tell them from
                continue
            every = alike or _look_alike([visible(gone)], [visible(new)])
            out += [f"    {what} {line}" for what, words in (("gone", gone), ("new ", new)) if words
                    for line in lines(words if every else words.strip() or words, every, doubles)]
        at = end + after
    return out + _unchanged(len(was) - at)


def _unchanged(count):
    return [f"    ({count} unchanged character(s))"] if count else []


_IN_A_WORD = re.compile(r"[^\s.,;:!?]{2}")
# Chinese and Japanese have no spaces between words, so there each character is compared by itself.
_CJK = r"\u3041-\u3096\u30a1-\u30fa\u3400-\u9fff\uf900-\ufaff\U00020000-\U0003ffff"
_PIECE = re.compile(rf"""
    (?: [{_CJK}] [\u3099\u309a\ufe00-\ufe0f\U000e0100-\U000e01ef]*      # with the marks that belong to it
      | [.,;:!?] (?=\s|\Z)                                             # what comes after a word
      | (?: (?![.,;:!?] (?:\s|\Z)) [^\s{_CJK}] )+ ) \s*                # a word
    | \s+""", re.VERBOSE)


def _edits(was, now):
    """Where the words of two texts differ: [(start, end, start in now, end in now)]."""
    start, end, new_start, new_end = _narrowed(was, now, 0, len(was), 0, len(now))
    pieces = [_PIECE.findall(text) for text in (was[start:end], now[new_start:new_end])]
    ends = [list(itertools.accumulate(map(len, side), initial=at)) for side, at in zip(pieces, (start, new_start))]
    edits, i, j = [], 0, 0
    for a, b in [*_in_both(*pieces), tuple(map(len, pieces))]:
        if a > i or b > j:
            edit = ends[0][i], ends[0][a], ends[1][j], ends[1][b]
            # a short word that stayed, between others that didn't, tells a reader nothing
            if edits and sum(map(_columns, was[edits[-1][1]:edit[0]].strip())) < LEAST_BETWEEN:
                last = edits.pop()
                edit = last[0], edit[1], last[2], edit[3]
            edits.append(edit)
        i, j = a + 1, b + 1
    return [_narrowed(was, now, *edit) for edit in edits]


def _narrowed(was, now, start, end, new_start, new_end):
    """The same change without the words that both sides begin or end with."""
    one, other = was[start:end], now[new_start:new_end]
    ahead = _alike_in_whole_words(one, other)
    behind = _alike_in_whole_words(one[ahead:][::-1], other[ahead:][::-1])
    return start + ahead, end - behind, new_start + ahead, new_end - behind


def _alike_in_whole_words(one, other):
    """How many characters two texts begin with alike. It's up to the last whole word, unless
    that's far back, as in a text without spaces."""
    alike = _alike_at_the_start(one, other)
    return next((n for n in range(alike, max(alike - CONTEXT, 0) - 1, -1)
                 if _between_words(one, n) and _between_words(other, n)), alike)


def _between_words(text, i):
    return i in (0, len(text)) or not _IN_A_WORD.match(text, i - 1)


def _alike_at_the_start(one, other):
    return next((i for i, (a, b) in enumerate(zip(one, other)) if a != b), min(len(one), len(other)))


def _in_both(was, now):
    """The places (i, j) of the items that are in both lists in the same order, as many as there can be.

    It's the usual table for a longest common subsequence, with a bit for each column. So a row
    takes a few operations on one long number (Hyyrö's method), and two long texts take no time. A bit
    is 0 where the best count goes up by one."""
    if max(len(was), len(now)) > MOST_COMPARED:
        return []
    columns = {}
    for j, item in enumerate(now):
        columns[item] = columns.get(item, 0) | 1 << j
    row = full = (1 << len(now)) - 1
    rows = [row]
    for item in was:
        hits = row & columns.get(item, 0)
        row = ((row + hits) | (row - hits)) & full
        rows.append(row)
    found, i, j = [], len(was), len(now)
    while i and j:
        bit = 1 << (j - 1)
        if rows[i] & bit:
            j -= 1
        elif rows[i - 1] & bit:
            found.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        else:
            i -= 1
    return found[::-1]


def _words(text):
    """The words in a text, as matches, by each way to tell where one ends."""
    return itertools.chain.from_iterable(kind.finditer(text) for kind in _word_patterns())


@functools.cache
def _word_patterns():
    """A symbol can stand in for a letter (an APL rho for the p in co\u2374y) or only sit next
    to a word (\u00a1hola), and some do both. So a word is a run of letters and of the symbols
    that look like one: all of them, none, those that aren't punctuation, and those that
    look like a plain a to z or 0 to 9, with and without the ones at its ends. It's also all
    there is between two spaces or quotes: other hyphens look like the one in "read-only"."""
    alike = {ch: double for ch, double in confusables._prototypes().items()
             if not ch.isascii() and double[0].isalnum()}
    signs = [ch for ch in alike if unicodedata.category(ch)[0] != "P"]
    plain = [ch for ch, double in alike.items() if double.isascii() and double.isalnum()]
    runs = ["\\w" + re.escape("".join(symbols)) for symbols in (alike, (), signs, plain)]
    return ([re.compile(f"[{run}]+") for run in runs] + [re.compile(rf"\w(?:[{runs[-1]}]*\w)?")]
            + [re.compile(r"""(?: (?! [.,;:!?] (?: [\s"] | \Z ) ) [^\s"] )+""", re.VERBOSE)])


def _doubles(was, now):
    """The words on one side that look like another word on the other side."""
    texts = ("" if side is ... else side if isinstance(side, str) else json.dumps(side, ensure_ascii=False)
             for side in (was, now))
    old, new = ({m[0] for m in _words(text)} for text in texts)
    old_looks, new_looks = (set(map(confusables.skeleton, words)) for words in (old, new))
    return ({word for word in old - new if confusables.skeleton(word) in new_looks}
            | {word for word in new - old if confusables.skeleton(word) in old_looks})


def _look_alike(was, now):
    """True if a reader could take the two sides for the same text."""
    was, now = (" ".join(confusables.skeleton("\n".join(side)).split()) for side in (was, now))
    return was == now
