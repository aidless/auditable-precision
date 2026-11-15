#!/usr/bin/env python3
"""Static inventory of statistics functions whose *name* promises exactness.

The premise: a function called `*_exact` is read by its callers as a contract.
This script finds every such callable reachable from a set of installed
packages, records its signature and source, and flags the ones whose body
contains a branch that abandons exact computation above some threshold.

It only reads. Nothing here executes the audited function on data; the
adversarial comparison lives in compare.py and runs separately.

Usage:
    python3 inventory.py                # scan default package set
    python3 inventory.py --json out.json
    python3 inventory.py --packages scipy statsmodels
"""
from __future__ import annotations

import argparse
import ast
import importlib
import inspect
import json
import pkgutil
import re
import sys
import types

DEFAULT_PACKAGES = ["scipy", "statsmodels", "sklearn"]

# A name promises exactness if it carries one of these tokens as a whole word.
EXACT_TOKENS = ("exact", "exactness")
# Names that merely *mention* exactness without promising it (documentation
# helpers, deprecation shims) are excluded, or the inventory fills with noise.
NAME_DENY = re.compile(r"(doc|test|example|_help|deprecat)", re.I)
NAME_PROMISE = re.compile(r"(^|_)(exact|exactness)($|_)", re.I)

# Signals that the body leaves exact computation. These are *candidates*, not
# verdicts: a branch on n may still be exact (e.g. a closed form), so every hit
# is printed with the matching line for a human to read.
APPROX_SIGNALS = [
    (re.compile(r"\bn\s*[<>]=?\s*\d+"), "threshold on n"),
    (re.compile(r"\b(normal|gaussian|asymptotic|approx|continuity)\w*", re.I), "approximation keyword"),
    (re.compile(r"\bz\s*=|norm\.(cdf|ppf|sf)"), "normal-theory computation"),
    (re.compile(r"\bchi2|chi_square\b"), "chi-square computation"),
]


# Submodule name fragments worth importing. Walking every submodule of scipy
# imports the whole scientific stack (slow, and sometimes fails on optional
# backends); the statistics surface lives under these names.
MODULE_HINTS = ("stats", "test", "metric", "hypothes", "contingen", "nonparam")
UNIMPORTABLE: list[str] = []


def _candidate_modules(pkg_name: str):
    """Import and yield submodules whose name suggests a statistics surface."""
    try:
        root = importlib.import_module(pkg_name)
    except Exception as exc:  # a missing optional package is not an audit failure
        print(f"  skip {pkg_name}: {type(exc).__name__}", file=sys.stderr)
        return
    yield root
    try:
        found = list(pkgutil.walk_packages(root.__path__, prefix=root.__name__ + "."))
    except Exception as exc:  # a silent empty walk would read as "nothing to audit"
        print(f"  walk failed for {pkg_name}: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
    for info in found:
        tail = info.name.rsplit(".", 1)[-1]
        # Test modules pull in pytest fixtures (importorskip raises when an
        # optional dep is absent) and contain no shipped statistics surface.
        if ".tests." in info.name or tail.startswith("test_"):
            continue
        if not any(h in tail.lower() for h in MODULE_HINTS):
            continue
        try:
            yield importlib.import_module(info.name)
        except Exception as exc:
            # One unimportable submodule must not end the scan, but silence
            # would read as "nothing found" — count it and report at the end.
            UNIMPORTABLE.append(f"{info.name}: {type(exc).__name__}")


def iter_callables(pkg_name: str):
    """Yield (qualname, obj) for every callable exported from a stats submodule."""
    seen = set()
    for mod in _candidate_modules(pkg_name):
        for name, obj in list(vars(mod).items()):
            if not callable(obj) or isinstance(obj, types.ModuleType):
                continue
            modname = getattr(obj, "__module__", "") or mod.__name__
            if not modname.startswith(pkg_name):
                continue
            key = (modname, name)
            if key in seen:
                continue
            seen.add(key)
            yield f"{modname}.{name}", obj


def scan_one(qualname: str, obj) -> dict | None:
    name = qualname.rsplit(".", 1)[-1]
    if not NAME_PROMISE.search(name) or NAME_DENY.search(name):
        return None
    try:
        src = inspect.getsource(obj)
    except (OSError, TypeError):
        src = ""
    try:
        sig = str(inspect.signature(obj))
    except (ValueError, TypeError):
        sig = "(?)"
    # Only the implemented body counts. Scanning raw source lets docstrings fool
    # the detector: scipy's barnard_exact mentions `chi2_contingency` in a
    # "See Also" block and the word "approximately" in prose, neither of which
    # is a branch in the code. Strip the docstring before matching.
    lines = src.splitlines()
    body_start, body_end = 1, len(lines)
    try:
        node = ast.parse(inspect.cleandoc(src) if src.startswith(" ") else src)
        fn = next((n for n in ast.walk(node)
                   if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))), None)
        if fn is not None:
            body = fn.body
            if body and isinstance(body[0], ast.Expr) and isinstance(
                    getattr(body[0], "value", None), ast.Constant) and isinstance(
                    body[0].value.value, str):
                body = body[1:]          # first statement is the docstring
            if body:
                body_start = min(n.lineno for n in body)
                body_end = max(getattr(n, "end_lineno", n.lineno) for n in body)
    except SyntaxError:
        pass                             # keep the whole source; flagged stays coarse
    hits = []
    for lineno, line in enumerate(lines, 1):
        if not (body_start <= lineno <= body_end):
            continue
        for pat, label in APPROX_SIGNALS:
            if pat.search(line):
                hits.append({"line": lineno, "why": label, "text": line.strip()[:160]})
                break
    return {
        "qualname": qualname,
        "signature": sig,
        "source_lines": src.count("\n") + 1 if src else 0,
        "body_span": [body_start, body_end],
        "approx_signals": hits,
        # "flagged" is deliberately coarse: it only means the body needs reading.
        "flagged": bool(hits),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--packages", nargs="*", default=DEFAULT_PACKAGES)
    ap.add_argument("--json")
    ap.add_argument("--selftest", action="store_true",
                    help="assert the scanner actually finds known cases")
    args = ap.parse_args()

    rows = []
    for pkg in args.packages:
        for qualname, obj in iter_callables(pkg):
            row = scan_one(qualname, obj)
            if row:
                rows.append(row)
    rows.sort(key=lambda r: (r["qualname"]))

    if args.selftest:
        # The scanner once returned 0 rows because a missing import was swallowed
        # by a bare except; a zero-row result read as "nothing to audit". These
        # assertions make that failure mode loud.
        names = {r["qualname"] for r in rows}
        by_name = {r["qualname"]: r for r in rows}

        def why(qual: str) -> set[str]:
            r = next((v for k, v in by_name.items() if k.endswith(qual)), None)
            return {h["why"] for h in r["approx_signals"]} if r else set()

        checks = []
        checks.append(("finds scipy fisher_exact", len(by_name) > 0 and
                       any(k.endswith("fisher_exact") for k in by_name)))
        checks.append(("found more than zero promises", len(rows) > 0))
        # Positive control: _kendall_p_exact really branches on a size threshold
        # (`n < 171`), so a detector that misses it is broken.
        checks.append(("positive control _kendall_p_exact flagged on n threshold",
                       "threshold on n" in why("_kendall_p_exact")))
        # Negative control: barnard_exact's body contains no chi-square call; the
        # only occurrence is the "See Also" docstring. Flagging it was the bug
        # this guard exists to catch — re-run the original false positive.
        checks.append(("negative control barnard_exact not flagged for chi-square",
                       "chi-square computation" not in why("barnard_exact")))
        bad = [c for c, ok in checks if not ok]
        for c, ok in checks:
            print(f"  {'ok  ' if ok else 'FAIL'}  {c}")
        if bad:
            print(f"SELFTEST FAILED: {bad}")
            return 1
        print("SELFTEST PASSED")
        return 0

    flagged = [r for r in rows if r["flagged"]]
    print(f"scanned packages: {' '.join(args.packages)}")
    print(f"functions with an exactness promise in the name: {len(rows)}")
    print(f"  of which the body contains an approximation signal: {len(flagged)}")
    for r in rows:
        mark = "FLAG" if r["flagged"] else "    "
        print(f"  [{mark}] {r['qualname']}{r['signature'][:60]}")
        for h in r["approx_signals"][:3]:
            print(f"         L{h['line']:<4d} {h['why']:<26s} {h['text']}")

    if UNIMPORTABLE:
        print(f"  unimportable submodules skipped: {len(UNIMPORTABLE)} "
              f"(first: {UNIMPORTABLE[0]})")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"packages": args.packages, "rows": rows}, fh, indent=1)
        print(f"\nwrote {args.json}")
    # Exit 0 always: this is an inventory, not a gate. compare.py decides.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
