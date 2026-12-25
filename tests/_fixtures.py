"""_fixtures.py -- machine-specific inputs for the integration tests (smoke.py, test_isolated.py).

The tests run against a COPY of your own team-memory data tree, so they need to know which of your
projects have data in it. That list lives in tests/local_fixtures.json, which is gitignored; copy
tests/local_fixtures.example.json to start one.

A missing or incomplete file is a FAILURE, never a skip: an empty project list would let the deploy
gate pass while testing nothing.
"""
import json
import os
import sys

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "local_fixtures.json")


def _die(msg):
    print("FAIL  %s" % msg)
    print("      copy tests/local_fixtures.example.json to %s and point it at your own projects" % PATH)
    sys.exit(1)


def load():
    """-> dict with project_dir (str), resolver_dirs (list), board_checks (list). Exits 1 if unusable."""
    if not os.path.isfile(PATH):
        _die("missing %s" % PATH)
    try:
        d = json.load(open(PATH, encoding="utf-8-sig"))
    except ValueError as e:
        _die("%s is not valid JSON: %s" % (PATH, e))
    if not os.path.isdir(d.get("project_dir") or ""):
        _die("project_dir %r is not an existing folder" % d.get("project_dir"))
    if not d.get("resolver_dirs"):
        _die("resolver_dirs is empty")
    checks = d.get("board_checks") or []
    if not checks or not all(c.get("dir") and c.get("expect") for c in checks):
        _die("board_checks must be non-empty and every entry needs dir and expect")
    return d
