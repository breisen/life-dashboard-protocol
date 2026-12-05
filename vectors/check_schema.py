#!/usr/bin/env python3
"""Validates every request body in vectors/payloads.json that a sender may write against the schema.

    pip install -r vectors/requirements.txt
    python3 vectors/check_schema.py [path/to/payload.schema.json]

The default schema is schema/payload.schema.json. Left out: bodies a receiver refuses with 400 (not
JSON, not an object, or a later major version), and requests marked "valid": false, which no
conforming sender writes. A case names the specification it needs in "since"; when that is later
than the schema's own version, a body the schema refuses is listed and not counted as an error.
rfc3339-validator makes the date-time formats count.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from jsonschema import Draft7Validator

ROOT = Path(__file__).resolve().parent.parent


def version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", text))


def main() -> int:
    schema_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "schema" / "payload.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft7Validator.check_schema(schema)
    validator = Draft7Validator(schema, format_checker=Draft7Validator.FORMAT_CHECKER)
    found = re.search(r"/(\d+\.\d+\.\d+)/schema/", schema.get("$id", ""))
    schema_version = found[1] if found else "0"
    vectors = json.loads((ROOT / "vectors" / "payloads.json").read_text(encoding="utf-8"))

    checked, failures, ahead = 0, 0, 0
    for case in vectors["cases"]:
        later = version(case.get("since", "0")) > version(schema_version)
        for index, request in enumerate(case["requests"]):
            if request["expect"]["status"] == 400 or request.get("valid") is False:
                continue
            errors = list(validator.iter_errors(json.loads(request["body"])))
            checked += 1
            if errors and later:
                ahead += 1
                print(f"{case['name']} request {index}: needs specification {case['since']}, the schema is "
                      f"{schema_version}: {errors[0].message[:120]}")
                continue
            for error in errors:
                failures += 1
                where = "/".join(str(p) for p in error.absolute_path) or "(top level)"
                print(f"{case['name']} request {index}: {where}: {error.message}")
    print(f"{checked} bodies checked against {schema_path.name}, {failures} errors"
          + (f", {ahead} left to a later schema." if ahead else "."))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
