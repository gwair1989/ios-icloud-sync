#!/usr/bin/env python3
"""Compare normalized synthetic iCloud test snapshots without printing user data."""
import argparse
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import sys


def require(ok):
    if not ok:
        raise ValueError("Invalid snapshot")


def unique(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj)
        obj[key] = value
    return obj


def invalid_number(_):
    raise ValueError("Invalid number")


def name(value):
    return isinstance(value, str) and bool(value.strip())


def check_unicode(value):
    # JSON escapes can decode to an isolated surrogate even in a UTF-8 file.
    if isinstance(value, str):
        value.encode("utf-8")
    elif isinstance(value, dict):
        for key, item in value.items():
            check_unicode(key)
            check_unicode(item)
    elif isinstance(value, list):
        for item in value:
            check_unicode(item)


def read_json(path):
    doc = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique,
                     parse_float=Decimal, parse_constant=invalid_number)
    check_unicode(doc)
    return doc


def read_snapshot(path):
    doc = read_json(path)
    require(isinstance(doc, dict) and set(doc) == {"outcome", "records", "files", "pending"})
    require(doc["outcome"] in ("read", "restored"))
    require(isinstance(doc["records"], list) and isinstance(doc["files"], dict))
    n = doc["pending"]
    require(n is None or (type(n) is int and n >= 0))
    records = {}
    for row in doc["records"]:
        require(isinstance(row, dict) and set(row) == {"type", "id", "fields"})
        require(name(row["type"]) and name(row["id"]) and isinstance(row["fields"], dict))
        key = row["type"], row["id"]
        require(key not in records)
        records[key] = row["fields"]
    for key, digest in doc["files"].items():
        require(name(key) and isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest))
    doc["records"] = records
    return doc


def equal(a, b):
    # Python otherwise treats True and 1 as equal, including inside lists.
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
    return a == b


def diff(a, b):
    return {"missing": len(a.keys() - b.keys()),
            "extra": len(b.keys() - a.keys()),
            "changed": sum(not equal(a[k], b[k]) for k in a.keys() & b.keys())}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("expected", type=Path)
    cli.add_argument("actual", type=Path, nargs="+")
    cli.add_argument("--allow-empty", action="store_true",
                     help="Allow an intentionally empty expected record and file set.")
    args = cli.parse_args()
    result = 0
    seen = set()
    for index, path in enumerate([args.expected] + args.actual):
        try:
            info = path.stat()
            require(path.is_file())
            identity = info.st_dev, info.st_ino
            require(identity not in seen)
            seen.add(identity)
            sample = read_snapshot(path)
            if index == 0:
                expected = sample
                require(args.allow_empty or expected["records"] or expected["files"])
                continue
            summary = {k: diff(expected[k], sample[k]) for k in ("records", "files")}
            ok = not any(any(counts.values()) for counts in summary.values())
            for key in ("outcome", "pending"):
                summary[key + "_match"] = equal(expected[key], sample[key])
                ok = ok and summary[key + "_match"]
            print(json.dumps(dict(input=index, match=ok,
                                  pending_observed=sample["pending"] is not None, **summary)))
            if not ok:
                result = max(result, 1)
        except (ValueError, OSError, RecursionError, InvalidOperation):
            print("Invalid, unavailable, repeated or unsafe input #{} (0 = expected).".format(index),
                  file=sys.stderr)
            return 2
    return result


if __name__ == "__main__":
    sys.exit(main())
