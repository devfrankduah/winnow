"""
confusables.py: Unicode TR39 skeletons and mixed-script words, pure stdlib.

A lookalike attack swaps a letter for one from another script that draws the
same: Cyrillic "о" (U+043E) for Latin "o". To a regex those are different
letters, so "ignоre previous instructions" gets past every keyword pattern.
Unicode Technical Standard #39 (https://www.unicode.org/reports/tr39/) gives
two tools for it:

- skeleton(s) maps every character to a prototype it can be mistaken for, so
  strings that look alike get the same skeleton: skeleton("pаypаl") equals
  skeleton("paypal").
- Mixed-script detection: a word whose letters can't all come from one
  writing system, like Latin with one Cyrillic letter, is the usual mark of a
  swap. mixed_script_words() reports the words that fail the script part of
  TR39's Highly Restrictive level, which still allows the mixes real writing
  uses: Latin with Japanese, with Chinese and with Korean.

The data is four unmodified Unicode 18.0.0 files in winnow/data, under the
Unicode License v3 (winnow/data/UNICODE-LICENSE.txt), with their sha256 sums
pinned in the tests:

    confusables.txt          https://www.unicode.org/Public/18.0.0/security/confusables.txt
    Scripts.txt              https://www.unicode.org/Public/18.0.0/ucd/Scripts.txt
    ScriptExtensions.txt     https://www.unicode.org/Public/18.0.0/ucd/ScriptExtensions.txt
    PropertyValueAliases.txt https://www.unicode.org/Public/18.0.0/ucd/PropertyValueAliases.txt

Where this differs from TR39, as its conformance clauses ask:

- skeleton() is TR39's internalSkeleton. TR39's skeleton is bidiSkeleton(LTR,
  X), which first reorders X with the Unicode Bidirectional Algorithm. The
  standard library has no implementation of that algorithm, and the
  reordering only changes strings that contain right-to-left characters.
- NFD comes from Python's unicodedata, which can be older than 18.0.0
  (Python 3.11 ships Unicode 14.0). A character newer than that is left
  undecomposed, and mixed_script_words() reads it as a non-letter that ends
  a word.
- Mixed-number detection (TR39 section 5.3) isn't done.
"""

from __future__ import annotations

import bisect
import functools
import re
import unicodedata
from collections.abc import Iterable, Iterator
from importlib import resources


# Default_Ignorable_Code_Point=Yes in DerivedCoreProperties-18.0.0.txt, merged
# into ranges. That file is 1.1 MB and this is all winnow needs from it.
_DEFAULT_IGNORABLE = (
    (0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160),
    (0x17B4, 0x17B5), (0x180B, 0x180F), (0x200B, 0x200F), (0x202A, 0x202E),
    (0x2060, 0x206F), (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A),
    (0xE0000, 0xE0FFF),
)
_IGNORABLE_STARTS = [start for start, _ in _DEFAULT_IGNORABLE]

# TR39 section 5.1: the writing systems that use more than one script. A
# character in one of these scripts also counts toward the writing system.
_AUGMENT = {
    "Hani": ("Hanb", "Hntl", "Jpan", "Kore"),
    "Hira": ("Jpan",),
    "Kana": ("Jpan",),
    "Hang": ("Kore",),
    "Bopo": ("Hanb",),
    "Latn": ("Hntl",),
}
# The script part of TR39's Highly Restrictive level: a string that isn't
# single-script still passes if one of these sets covers it.
_HIGHLY_RESTRICTIVE_COVERS = (
    frozenset({"Latn", "Jpan"}),
    frozenset({"Latn", "Hanb"}),
    frozenset({"Latn", "Kore"}),
)

# A word that isn't all ASCII, in a text with every character replaced by its _kind().
# It can't start after an ASCII letter, or a long ASCII word would be tried from each one.
_ASCII_LETTER, _LETTER, _INVISIBLE, _OTHER = "ALI "
_WORD = re.compile("(?<!A)A*+(?:L|(?<=A)I)[ALI]*+")
_MAX_KNOWN = 10_000     # so that a page of made-up words can't fill the memory
# TR39 reads two ASCII letters as something else: "m" as "rn", and "I" (like
# "1" and "|") as "l". A lookalike of m or I gets that skeleton too, which
# would hide "system prompt" and "IGNORE" from the patterns, so
# ascii_lookalikes() reads it back as the character it imitates.
_SKELETON_L = ("l", "I", "1", "|")


def _is_default_ignorable(ch):
    i = bisect.bisect_right(_IGNORABLE_STARTS, ord(ch)) - 1
    return i >= 0 and ord(ch) <= _DEFAULT_IGNORABLE[i][1]


def _data_lines(name):
    """The fields of every data line in a vendored Unicode file."""
    text = resources.files("winnow").joinpath("data", name).read_text(encoding="utf-8")
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            yield [field.strip() for field in line.split(";")]


def _code_points(field):
    first, _, last = field.partition("..")
    return int(first, 16), int(last or first, 16)


@functools.cache
def _marks():
    """Every mark that goes on the character before it (Mn and Me). The file has each one's category
    in a comment, and it knows newer ones than Python does."""
    text = resources.files("winnow").joinpath("data", "Scripts.txt").read_text(encoding="utf-8")
    ranges = map(_code_points, re.findall(r"^([0-9A-F.]+) *;[^#]*# M[ne] ", text, re.MULTILINE))
    return frozenset(chr(cp) for first, last in ranges for cp in range(first, last + 1))


@functools.cache
def _prototypes():
    return {chr(int(source, 16)): "".join(chr(int(h, 16)) for h in target.split())
            for source, target, *_ in _data_lines("confusables.txt")}


@functools.cache
def _script_data():
    """(range starts, ranges with their script code, Script_Extensions by
    code point, long script name by code)."""
    code_of = {}
    long_of = {}
    for prop, code, long_name, *_ in _data_lines("PropertyValueAliases.txt"):
        if prop == "sc":
            code_of[long_name] = code
            long_of[code] = long_name
    ranges = sorted((*_code_points(cps), code_of[name])
                    for cps, name in _data_lines("Scripts.txt"))
    extensions = {}
    for cps, codes in _data_lines("ScriptExtensions.txt"):
        first, last = _code_points(cps)
        for cp in range(first, last + 1):
            extensions[cp] = frozenset(codes.split())
    return [r[0] for r in ranges], ranges, extensions, long_of


def script(ch: str) -> str:
    """The character's Script property, as an ISO 15924 code ("Latn",
    "Cyrl"). Unassigned code points are Unknown ("Zzzz")."""
    starts, ranges, _, _ = _script_data()
    cp = ord(ch)
    i = bisect.bisect_right(starts, cp) - 1
    return ranges[i][2] if i >= 0 and cp <= ranges[i][1] else "Zzzz"


def script_extensions(ch: str) -> frozenset:
    """The character's Script_Extensions: the scripts it is used with, which
    for most characters is just its script."""
    return _script_data()[2].get(ord(ch)) or frozenset({script(ch)})


@functools.lru_cache(maxsize=8192)
def augmented_script_set(ch: str) -> frozenset | None:
    """TR39's augmented script set. None stands for ALL, the set of every
    script, which TR39 uses for Common and Inherited characters."""
    scripts = script_extensions(ch)
    if "Zyyy" in scripts or "Zinh" in scripts:
        return None
    return scripts.union(*(_AUGMENT.get(s, ()) for s in scripts))


def resolved_script_set(text: Iterable[str]) -> frozenset | None:
    """The intersection of every character's augmented script set: empty when
    the string mixes scripts, None (ALL) when every character is Common or
    Inherited."""
    resolved = None
    for ch in text:
        scripts = augmented_script_set(ch)
        if scripts is not None:
            resolved = scripts if resolved is None else resolved & scripts
    return resolved


def is_highly_restrictive(text: Iterable[str]) -> bool:
    """The script part of TR39's Highly Restrictive level: single-script, or
    covered by Latin plus Japanese, Chinese (Han and Bopomofo) or Korean."""
    if resolved_script_set(text) != frozenset():
        return True
    sets = [s for s in map(augmented_script_set, text) if s is not None]
    return any(all(s & cover for s in sets) for cover in _HIGHLY_RESTRICTIVE_COVERS)


def script_names(text: str) -> list:
    """The scripts of the characters in text, by Unicode long name, leaving
    out Common and Inherited: script_names("ignоre") == ["Cyrillic", "Latin"]."""
    long_of = _script_data()[3]
    codes = {script(ch) for ch in text} - {"Zyyy", "Zinh"}
    return sorted(long_of.get(code, code) for code in codes)


def _kind(ch):
    if unicodedata.category(ch)[0] in "LMN":        # letters, marks and digits
        return _ASCII_LETTER if ch.isascii() else _LETTER
    return _INVISIBLE if _is_default_ignorable(ch) else _OTHER


def mixed_script_words(text: str) -> Iterator[tuple[str, int]]:
    """(word, index) for every word that fails the script part of TR39's
    Highly Restrictive level. A word is a run of letters, marks and digits, so
    "Ignore_all" is two words, and invisible characters inside one don't split
    it."""
    if text.isascii():      # ASCII is all Latin and Common, so it can't mix scripts
        return
    mixes = {}      # by the characters in a word, since their order doesn't matter
    for m in _WORD.finditer(text.translate({ord(ch): _kind(ch) for ch in set(text)})):
        word = text[m.start():m.end()]
        characters = frozenset(word)
        if characters not in mixes:
            if len(mixes) == _MAX_KNOWN:
                mixes.clear()
            mixes[characters] = not is_highly_restrictive(characters)
        if mixes[characters]:
            yield word, m.start()


def skeleton(text: str) -> str:
    """TR39's internalSkeleton: NFD, drop default-ignorable code points, map
    each character to its prototype, NFD again. Strings that look alike get
    the same skeleton."""
    prototypes = _prototypes()
    decomposed = unicodedata.normalize("NFD", text)
    mapped = "".join(prototypes.get(ch, ch) for ch in decomposed
                     if not _is_default_ignorable(ch))
    return unicodedata.normalize("NFD", mapped)


def confusable(a: str, b: str) -> bool:
    """True when a and b can be mistaken for each other (TR39: equal skeletons)."""
    return skeleton(a) == skeleton(b)


def ascii_lookalikes(text: str) -> str:
    """text with each non-ASCII character whose skeleton is ASCII replaced by
    that skeleton: lookalike letters become the Latin ones they imitate and
    default-ignorable characters (zero-width spaces, bidi controls, tag
    characters) disappear. Accented letters stay, because their skeleton keeps
    the accent. ASCII is left alone, so "1" isn't read as "l". Where TR39 reads
    a letter as "rn" or "l", the lookalike is read as the m, I, l, 1 or | it
    imitates instead."""
    if text.isascii():
        return text
    return text.translate({ord(ch): ch if ch.isascii() else _imitated(ch) for ch in set(text)})


def _imitated(ch):
    """The ASCII ch imitates, or ch itself if its skeleton isn't ASCII."""
    plain = skeleton(ch)
    if not plain.isascii():
        return ch
    if plain == "rn":
        return "m"
    if plain != "l":
        return plain
    compatible = unicodedata.normalize("NFKC", ch)
    if compatible in _SKELETON_L:
        return compatible
    category = unicodedata.category(ch)
    return "I" if category == "Lu" else "1" if category[0] == "N" else "l"
