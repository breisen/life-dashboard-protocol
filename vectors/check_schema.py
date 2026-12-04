#!/usr/bin/env python3
"""Validates every request body in vectors/payloads.json that is a JSON object against the schema.

    pip install -r vectors/requirements.txt
    python3 vectors/check_schema.py [path/to/payload.schema.json]

The default schema is schema/payload.schema.json. Bodies a receiver refuses with 400 (not a JSON
object, or a later major version) are not 1.x payloads and are skipped. rfc3339-validator makes
the date-time formats count.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from jsonschema import Draft7Validator

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    schema_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "schema" / "payload.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft7Validator.check_schema(schema)
    validator = Draft7Validator(schema, format_checker=Draft7Validator.FORMAT_CHECKER)
    vectors = json.loads((ROOT / "vectors" / "payloads.json").read_text(encoding="utf-8"))

    checked, failures = 0, 0
    for case in vectors["cases"]:
        for index, request in enumerate(case["requests"]):
            if request["expect"]["status"] == 400:
                continue
            body = json.loads(request["body"])
            checked += 1
            for error in validator.iter_errors(body):
                failures += 1
                where = "/".join(str(p) for p in error.absolute_path) or "(top level)"
                print(f"{case['name']} request {index}: {where}: {error.message}")
    print(f"{checked} bodies checked against {schema_path.name}, {failures} errors.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
