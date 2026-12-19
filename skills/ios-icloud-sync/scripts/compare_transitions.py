#!/usr/bin/env python3
"""Compare ordered synthetic traces without exposing any user-supplied values."""
import argparse
from decimal import InvalidOperation
import json
from pathlib import Path
import sys

from compare_snapshots import equal, name, read_json, require


FIELDS = ("actor", "event", "state", "pending")


def read_trace(path):
    doc = read_json(path)
    require(isinstance(doc, dict) and set(doc) == {"complete", "steps"})
    require(doc["complete"] is True)
    steps = doc["steps"]
    require(isinstance(steps, list) and len(steps) >= 2)
    for step in steps:
        require(isinstance(step, dict) and set(step) == set(FIELDS))
        require(name(step["actor"]) and name(step["event"]))
        require(isinstance(step["state"], dict))
        pending = step["pending"]
        if pending is not None:
            require(isinstance(pending, list) and all(name(item) for item in pending))
            require(len(pending) == len(set(pending)))
    return steps


def first_difference(expected, actual):
    for number, (before, after) in enumerate(zip(expected, actual), 1):
        changed = [field for field in FIELDS if not equal(before[field], after[field])]
        if changed:
            return {"step": number, "fields": changed}
    if len(expected) != len(actual):
        return {"step": min(len(expected), len(actual)) + 1, "fields": ["length"]}
    return None


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("expected", type=Path)
    cli.add_argument("actual", type=Path, nargs="+")
    args = cli.parse_args()
    seen = set()
    result = 0
    for index, path in enumerate([args.expected] + args.actual):
        try:
            info = path.stat()
            identity = info.st_dev, info.st_ino
            require(path.is_file() and identity not in seen)
            seen.add(identity)
            steps = read_trace(path)
            if index == 0:
                expected = steps
                continue
            difference = first_difference(expected, steps)
            print(json.dumps({
                "input": index,
                "match": difference is None,
                "first_difference": difference,
                "expected_steps": len(expected),
                "actual_steps": len(steps),
                "pending_observed_steps": sum(s["pending"] is not None for s in steps),
            }))
            if difference is not None:
                result = 1
        except (ValueError, OSError, RecursionError, InvalidOperation):
            print("Invalid, incomplete or repeated input #{} (0 = expected).".format(index),
                  file=sys.stderr)
            return 2
    return result


if __name__ == "__main__":
    sys.exit(main())
