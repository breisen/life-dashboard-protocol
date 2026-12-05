#!/usr/bin/env python3
"""Checks the documents, which are the product here, the way CI checks the code.

    pip install -r vectors/requirements.txt
    python3 .github/scripts/check_docs.py

1. Links. Every relative link in every Markdown file points at a file that exists, and an
   #anchor at a heading in it (GitHub's slugs).
2. Examples. Every fenced json block in README.md and spec/ that is a payload validates against
   schema/payload.schema.json. A block that is not JSON is tried again inside { }, so a fragment
   such as "sleep": [...] counts. It is a payload when it is a JSON object with a record key (a
   top-level array of the schema, such as "steps" or "deleted_records"), when every key is a
   top-level key of the schema, or when the line before the fence is <!-- schema: payload -->. A
   fragment may leave out the required top-level keys. A body whose "protocol" is not 1.x is left
   out, and so is a block after <!-- schema: skip -->.
3. Version. README.md, spec/README.md, the schema, the vectors and CHANGELOG.md name one version,
   and on a tag push the tag is that version.
4. Cases. Every case of vectors/payloads.json has a row in the table of vectors/README.md, and the
   table names no case that does not exist.
5. Exercise types. The canonical names vectors/check_sender.py holds are the ones in the table of
   spec/exercise-types.md, once that page has the table. A name of the next version's text may be
   in the checker before the table has it: the text and the code land in two pull requests.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from pathlib import Path

from jsonschema import Draft7Validator

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__"}
# Canonical exercise names of the 1.4 text that vectors/check_sender.py holds already. Take a name
# out once the table of spec/exercise-types.md has it; the check passes either way.
AHEAD_OF_THE_TABLE = {"core_training"}
FENCE = re.compile(r"^(?:<!-- schema: (\w+) -->\n)?```json\n(.*?)^```", re.M | re.S)


def markdown_files() -> list[Path]:
    return sorted(p for p in ROOT.rglob("*.md") if not SKIP_DIRS & set(p.relative_to(ROOT).parts))


def without_code(text: str) -> str:
    return re.sub(r"^```.*?^```", "", text, flags=re.M | re.S)


def slug(heading: str) -> str:
    heading = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading.strip().lower().replace("`", ""))
    return re.sub(r"[^\w\- ]", "", heading).replace(" ", "-")


def anchors(path: Path) -> set[str]:
    found: set[str] = set()
    seen: dict[str, int] = {}
    for line in without_code(path.read_text(encoding="utf-8")).splitlines():
        heading = re.match(r"#{1,6}\s+(.*)$", line)
        for text in ([heading[1]] if heading else []) + re.findall(r"<h\d[^>]*>(.*?)</h\d>", line):
            name = slug(re.sub(r"<[^>]+>", "", text))
            count = seen.get(name, 0)
            seen[name] = count + 1
            found.add(name if count == 0 else f"{name}-{count}")
        found.update(re.findall(r'<a (?:name|id)="([^"]+)"', line))
    return found


def check_links() -> int:
    broken, count = 0, 0
    for path in markdown_files():
        text = without_code(path.read_text(encoding="utf-8"))
        for target in re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:href|src)="([^"]+)"', text):
            if re.match(r"[a-z]+:", target):
                continue  # https:, mailto: and the like
            count += 1
            file, _, anchor = target.partition("#")
            resolved = (path.parent / file).resolve() if file else path
            if not resolved.exists():
                print(f"{path.relative_to(ROOT)}: {target}: no such file")
                broken += 1
            elif anchor and resolved.suffix == ".md" and anchor not in anchors(resolved):
                print(f"{path.relative_to(ROOT)}: {target}: no such heading")
                broken += 1
    print(f"{count} relative links, {broken} broken.")
    return broken


def parse(code: str) -> object:
    for text in (code, "{" + code + "}"):
        try:
            return json.loads(text)
        except ValueError:
            pass
    return None


def check_examples() -> int:
    schema = json.loads((ROOT / "schema" / "payload.schema.json").read_text(encoding="utf-8"))
    validator = Draft7Validator(schema, format_checker=Draft7Validator.FORMAT_CHECKER)
    record_keys = {k for k, v in schema["properties"].items() if v.get("type") == "array"}
    failures, count = 0, 0
    for path in [ROOT / "README.md", *sorted((ROOT / "spec").glob("*.md"))]:
        text = path.read_text(encoding="utf-8")
        for match in FENCE.finditer(text):
            marker, code = match[1], match[2]
            line = text[: match.start(2)].count("\n") + 1
            example = parse(code)
            if example is None and marker == "payload":
                print(f"{path.relative_to(ROOT)}:{line}: marked as a payload but not JSON")
                failures += 1
            if marker == "skip" or not isinstance(example, dict):
                continue
            if str(example.get("protocol", "1")).split(".")[0] != "1":
                continue  # another major version: not a 1.x payload
            if marker != "payload" and not (record_keys & set(example) or set(example) <= set(schema["properties"])):
                continue
            count += 1
            for error in validator.iter_errors(example):
                if error.validator == "required" and not error.absolute_path:
                    continue  # a fragment may leave out timestamp, app_version and source
                where = "/".join(str(p) for p in error.absolute_path) or "(top level)"
                print(f"{path.relative_to(ROOT)}:{line}: {where}: {error.message}")
                failures += 1
    print(f"{count} payload examples checked against the schema, {failures} errors.")
    return failures


def check_version() -> int:
    def find(path: str, pattern: str) -> str | None:
        match = re.search(pattern, (ROOT / path).read_text(encoding="utf-8"), re.M)
        return match[1] if match else None

    semver = r"(\d+\.\d+\.\d+)"
    found = {
        "README.md badge": find("README.md", rf"badge/Spec-{semver}-"),
        "spec/README.md title": find("spec/README.md", rf"^# Life Dashboard Protocol {semver}$"),
        "schema title": find("schema/payload.schema.json", rf'"title": "Life Dashboard Protocol {semver}'),
        "schema $id": find("schema/payload.schema.json", rf'"\$id": "[^"]*/{semver}/schema/'),
        "vectors/payloads.json": find("vectors/payloads.json", rf'^  "spec": "{semver}"'),
        "CHANGELOG.md": find("CHANGELOG.md", rf"^## \[{semver}\]"),
    }
    if os.environ.get("GITHUB_REF_TYPE") == "tag":
        found["tag"] = os.environ.get("GITHUB_REF_NAME")
    for where, version in found.items():
        print(f"{where}: {version or 'not found'}")
    if None in found.values() or len(set(found.values())) != 1:
        print("The version differs between these places; RELEASING.md lists them.")
        return 1
    return 0


def check_cases() -> int:
    readme = (ROOT / "vectors" / "README.md").read_text(encoding="utf-8")
    table = readme[readme.index("\n### Cases\n"):readme.index("\n## Bodies no sender writes\n")]
    named = set(re.findall(r"`([a-z0-9]+(?:-[a-z0-9]+)*)`", "\n".join(line.split("|")[1] for line in table.splitlines()
                                                                      if line.startswith("| `"))))
    cases = {case["name"] for case in json.loads((ROOT / "vectors" / "payloads.json").read_text(encoding="utf-8"))["cases"]}
    for name in sorted(cases - named):
        print(f"vectors/README.md: the case {name} has no row in the table under Cases")
    for name in sorted(named - cases):
        print(f"vectors/README.md: the table under Cases names {name}, which is not a case")
    print(f"{len(cases)} cases, {len(cases - named)} without a row in vectors/README.md, {len(named - cases)} rows without a case.")
    return len(cases ^ named)


def check_exercise_types() -> int:
    page = (ROOT / "spec" / "exercise-types.md").read_text(encoding="utf-8")
    section = re.search(r"^## Canonical names\n(.*?)(?=^## )", page, re.M | re.S)
    if section is None:
        print("spec/exercise-types.md has no table of canonical names yet: not compared with check_sender.py.")
        return 0
    listed = set(re.findall(r"^\| `([a-z0-9_]+)` \|", section[1], re.M))
    spec = importlib.util.spec_from_file_location("check_sender", ROOT / "vectors" / "check_sender.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_sender"] = module  # its NamedTuple looks its module up by name
    spec.loader.exec_module(module)
    held = set(module.EXERCISE_TYPES)
    differ = (listed ^ held) - (AHEAD_OF_THE_TABLE - listed)
    for name in sorted(differ):
        print(f"{name}: in {'spec/exercise-types.md' if name in listed else 'vectors/check_sender.py'} only")
    print(f"{len(listed)} canonical exercise names in spec/exercise-types.md, {len(differ)} that differ from check_sender.py"
          + (f"; {len(AHEAD_OF_THE_TABLE - listed)} in the checker ahead of the table." if AHEAD_OF_THE_TABLE - listed else "."))
    return len(differ)


if __name__ == "__main__":
    sys.exit(1 if sum([check_links(), check_examples(), check_version(), check_cases(), check_exercise_types()]) else 0)
