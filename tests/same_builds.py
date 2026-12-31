"""Compares two folders with the wheel and the source archive of one version.

    python tests/same_builds.py FIRST SECOND

Every file in them has to be the same, with the same name and rights. It also says whether the
archives themselves are the same to the byte. The times in them can make those differ.
"""

import hashlib
import pathlib
import sys
import tarfile
import zipfile


def contents(archive):
    """{name in the archive: (rights, hash of what's in it)}, without the times."""
    if archive.suffix == ".whl":
        with zipfile.ZipFile(archive) as opened:
            return {each.filename: (each.external_attr >> 16, hashlib.sha256(opened.read(each)).hexdigest())
                    for each in opened.infolist()}
    with tarfile.open(archive) as opened:
        return {each.name: (each.mode, hashlib.sha256(opened.extractfile(each).read()).hexdigest() if each.isfile() else each.type)
                for each in opened.getmembers()}


def compare(first, second):
    """Prints a line for each archive. Returns whether what's in them is the same."""
    names = [sorted(each.name for each in pathlib.Path(folder).iterdir()) for folder in (first, second)]
    if names[0] != names[1] or [pathlib.Path(name).suffix for name in names[0]] != [".whl", ".gz"]:
        print(f"expected a wheel and a source archive in both, not {names}")
        return False
    same = True
    for name in names[0]:
        one, other = (pathlib.Path(folder, name) for folder in (first, second))
        a, b = contents(one), contents(other)
        differ = sorted(each for each in a.keys() | b.keys() if a.get(each) != b.get(each))
        same = same and not differ
        bytes_too = one.read_bytes() == other.read_bytes()
        print(f"{name}: {len(a)} files, " + (f"these differ: {', '.join(differ)}" if differ else "the same in both")
              + f". The archives are {'the same' if bytes_too else 'not the same'} to the byte.")
        for folder in one, other:
            print(f"  sha256 {hashlib.sha256(folder.read_bytes()).hexdigest()}")
    return same


if __name__ == "__main__":
    sys.exit(not compare(*sys.argv[1:]))
