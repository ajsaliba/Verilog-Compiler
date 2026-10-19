"""Print the release notes for one version from CHANGELOG.md.

Used for the annotated tag message and the GitHub release body:

    python scripts/release_notes.py 0.1.0            # notes for 0.1.0
    python scripts/release_notes.py v0.1.0 -o notes.md
    git tag -a v0.1.0 -F notes.md
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEADING = re.compile(r"^## \[(?P<version>[^\]]+)\](?: - (?P<date>\S+))?\s*$")
LINK_REF = re.compile(r"^\[[^\]]+\]: ")


def extract(changelog: str, version: str) -> str:
    """The body of the ``## [version]`` section (without its heading)."""
    version = version.removeprefix("v")
    lines = changelog.splitlines()
    start = next(
        (
            i + 1
            for i, ln in enumerate(lines)
            if (m := HEADING.match(ln)) and m["version"] == version
        ),
        None,
    )
    if start is None:
        raise KeyError(f"version {version} not found in CHANGELOG.md")
    end = len(lines)
    for i in range(start, len(lines)):
        # The next version heading or the link-reference block ends the section.
        if HEADING.match(lines[i]) or LINK_REF.match(lines[i]):
            end = i
            break
    return "\n".join(lines[start:end]).strip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version", help="e.g. 0.1.0 or v0.1.0")
    parser.add_argument("-o", "--output", help="write to a file instead of stdout")
    parser.add_argument("--changelog", default=str(ROOT / "CHANGELOG.md"))
    args = parser.parse_args(argv)
    try:
        notes = extract(Path(args.changelog).read_text(encoding="utf-8"), args.version)
    except KeyError as exc:
        print(f"error: {exc.args[0]}", file=sys.stderr)
        return 1
    if not notes.strip():
        print(f"error: the section for {args.version} is empty", file=sys.stderr)
        return 1
    if args.output:
        Path(args.output).write_text(notes, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(notes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
