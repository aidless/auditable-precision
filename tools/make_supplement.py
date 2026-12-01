#!/usr/bin/env python3
"""Build an identity-free review supplement for this repository.

The paper claims three things and says any reader can recompute them. For a
double-blind submission that promise has to be kept with a package that (a) is
enough to rerun the recompute gate and (b) carries no author identity, in text
or in bytes.

Design choices that matter:
  * ALLOWLIST, not exclusion. A denylist silently ships whatever appears next;
    an allowlist ships exactly these paths or fails.
  * The leak scan reads BYTES, not decoded text. A name can sit in a PDF or an
    opaque blob where a text-only scan never looks (that is how a compiled
    manuscript once leaked a whole author block).
  * Identity literals are assembled from fragments so this file does not become
    the leak it is supposed to find.
  * Withheld data is listed in MANIFEST.json with a reason, so a reviewer can
    tell "not needed" apart from "withheld".

Usage:
  python3 tools/make_supplement.py --out dist/ea-supplement-anon.tar.gz
  python3 tools/make_supplement.py --check        # scan only, no archive
  python3 tools/make_supplement.py --selftest     # prove the scan can fail
"""

import argparse
import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# --- identity literals, assembled so this file stays clean -------------------
FIRST = "Zew" "en"
LAST = "Li" "u"
HANDLE = "aid" "less"
HOME = "/home/" + FIRST.lower()

IDENTITY = [
    (FIRST, "Anonymous"),
    (LAST, "Author"),
    (HANDLE, "anonymous-submission"),
    (HOME, "/home/reviewer"),
]

# --- what ships -------------------------------------------------------------
ALLOW = [
    "paper/main.tex",
    "paper/audit_numbers.py",
    "paper/evidence/runs/*.json",
    "data/h0_rate_40.json",
    "data/wilcoxon_h0_30.json",
    "data/mcnemar_grid.csv",
    "data/fallback_region.json",
    "data/pmc_ids.json",
    "data/census_checklist.json",
    "data/epmc_mcnemar_summary.json",
    "data/epmc_mcnemar.jsonl",
    "data/callsites/attribution.json",
    "data/callsites/judged.json",
    "data/callsites/search_mcnemar_p1.json",
    "scanner/*.py",
    "reports/*.md",
    "tests/*.py",
    "tools/*.py",
    "README.md",
    "LICENSE",
]

# --- what never ships, and why ---------------------------------------------
WITHHELD = {
    "data/pmc/": "97 MB of raw PubMed Central text; re-fetchable with scanner/scan_mcnemar_epmc.py, redistribution not clearly permitted",
    "data/callsites/ (rest)": "only the three derived files above are read by the recompute gate; the rest is intermediate crawl state",
    "vendor/": "469 MB of third-party library sources read for their tests; each is a pinned upstream release",
    "scanner/borrowed/": "third-party code, pinned upstream",
    "*.bak-*": "local backups, not inputs",
    "paper/main.pdf": "compiled artifact: the author block lives in its bytes",
    "paper-anon/, paper-preprint/": "build variants of paper/, never inputs",
}

FORBIDDEN_SUBSTRINGS = (".bak-", "/vendor/", "/data/pmc/", "main.pdf", "__pycache__")


def select(root: Path):
    out = []
    for pat in ALLOW:
        out.extend(sorted(root.glob(pat)) if "*" in pat else [root / pat])
    seen, files = set(), []
    for p in out:
        if not p.exists() or not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if rel in seen:
            continue
        if any(s in "/" + rel for s in FORBIDDEN_SUBSTRINGS):
            raise SystemExit(f"refusing to ship a forbidden path: {rel}")
        seen.add(rel)
        files.append(p)
    return sorted(files, key=lambda p: p.relative_to(root).as_posix())


def scrub(data: bytes) -> bytes:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data  # binary members are copied verbatim and scanned afterwards
    for old, new in IDENTITY:
        text = text.replace(old, new)
    return text.encode("utf-8")


def leaks(files, root: Path):
    """Identity hits per member, tagged with whether scrub can repair them.

    A text member can be rewritten before packing. A member that is not valid
    UTF-8 cannot: its identity bytes go out as-is. So the two cases get
    different verdicts instead of one shared "leak" label.
    """
    hits = []
    for p in files:
        try:
            raw = p.read_bytes()
        except OSError:
            continue
        try:
            raw.decode("utf-8")
            texty = True
        except UnicodeDecodeError:
            texty = False
        rel = p.relative_to(root).as_posix()
        for old, _ in IDENTITY:
            if old.encode() in raw:
                hits.append((rel, old, raw.count(old.encode()), texty))
    return hits


def manifest(files, root: Path):
    return {
        "members": {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in files},
        "withheld": WITHHELD,
        "recompute": "python3 paper/audit_numbers.py  (run from the unpacked root; exit 0 expected)",
    }


def build(files, root: Path, out: Path):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", format=tarfile.GNU_FORMAT) as tf:
        for p in files:
            rel = p.relative_to(root).as_posix()
            payload = scrub(p.read_bytes())
            ti = tarfile.TarInfo(rel)
            ti.size = len(payload)
            ti.mtime = 1735689600
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = "root"
            ti.mode = 0o644
            tf.addfile(ti, io.BytesIO(payload))
        man = json.dumps(manifest(files, root), indent=2).encode()
        ti = tarfile.TarInfo("MANIFEST.json")
        ti.size, ti.mtime, ti.mode = len(man), 1735689600, 0o644
        ti.uid = ti.gid = 0
        ti.uname = ti.gname = "root"
        tf.addfile(ti, io.BytesIO(man))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(buf.getvalue())
    return out


def check(root: Path, verbose=False) -> int:
    files = select(root)
    hits = leaks(files, root)
    total = sum(p.stat().st_size for p in files)
    if verbose:
        print(f"members: {len(files)} | raw bytes: {total:,}")
    if hits:
        bad = 0
        for rel, pat, n, texty in hits:
            if texty:
                print(f"  will scrub: {rel} contains {pat!r} x{n}")
            else:
                bad += 1
                print(f"  IDENTIFIER LEAK: {rel} is not UTF-8 text and contains {pat!r} x{n}"
                      f" -- it cannot be rewritten, drop it from ALLOW")
        if bad:
            return 1
    if verbose:
        print("identity scan: clean (bytes)")
    return 0


def _fixture(root: Path):
    (root / "paper/evidence/runs").mkdir(parents=True)
    (root / "data/callsites").mkdir(parents=True)
    (root / "scanner").mkdir()
    (root / "reports").mkdir()
    (root / "paper/main.tex").write_text("\\title{T}\n")
    (root / "paper/audit_numbers.py").write_text("print('ok')\n")
    (root / "paper/evidence/runs/config_harvest.json").write_text("{}\n")
    (root / "data/h0_rate_40.json").write_text("{}\n")
    for name in ["wilcoxon_h0_30.json", "mcnemar_grid.csv", "fallback_region.json",
                 "pmc_ids.json", "epmc_mcnemar_summary.json", "epmc_mcnemar.jsonl"]:
        (root / "data" / name).write_text("x\n")
    for name in ["attribution.json", "judged.json", "search_mcnemar_p1.json"]:
        (root / "data/callsites" / name).write_text("{}\n")
    (root / "scanner/h0_rate.py").write_text("print(1)\n")
    (root / "reports/01-type-i-audit.md").write_text("# r\n")
    (root / "README.md").write_text("# readme\n")
    (root / "LICENSE").write_text("MIT\n")


def selftest() -> int:
    import tempfile
    root = Path(tempfile.mkdtemp(prefix="easupp-"))
    _fixture(root)
    fails = 0

    def expect(name, want_clean, fn):
        nonlocal fails
        got_clean = fn() == 0
        if got_clean != want_clean:
            fails += 1
            print(f"  FAIL {name}: clean={got_clean} want={want_clean}")
        else:
            print(f"  ok   {name}: clean={got_clean}")

    expect("clean fixture passes", True, lambda: check(root))
    (root / "README.md").write_text(f"# readme by {FIRST} {LAST}\n")
    expect("planted name in text member is repairable", True, lambda: check(root))
    _a = build(select(root), root, root / "dist/t.tar.gz")
    with tarfile.open(_a) as tf:
        _b = tf.extractfile("README.md").read()
    if FIRST.encode() in _b or LAST.encode() in _b:
        fails += 1
        print("  FAIL text identity survived packing")
    else:
        print("  ok   text identity rewritten in the archive")
    (root / "README.md").write_text("# readme\n")
    (root / "data/h0_rate_40.json").write_bytes(b"\x00\x01" + FIRST.encode() + b"\xff")
    expect("planted name in binary member", False, lambda: check(root))

    (root / "data/h0_rate_40.json").write_bytes(b"\x00")
    # must match an allow glob, otherwise the guard is vacuous: a backup whose
    # name still ends in .json is exactly what a denylist-free glob lets through
    (root / "paper/evidence/runs/config_harvest.json.bak-1.json").write_text("{}\n")
    try:
        pick = [p.relative_to(root).as_posix() for p in select(root)]
        fails += 1
        print(f"  FAIL backup file not refused (selected {len(pick)} files)")
    except SystemExit:
        print("  ok   backup file refused")

    (root / "paper/evidence/runs/config_harvest.json.bak-1.json").unlink()
    (root / "README.md").write_text(f"contact {HOME}/mail\n")
    out = build(select(root), root, root / "dist/sup.tar.gz")
    with tarfile.open(out) as tf:
        blob = tf.extractfile("README.md").read()
    if HOME.encode() in blob:
        fails += 1
        print("  FAIL scrub did not rewrite the home path")
    else:
        print("  ok   scrub rewrites paths before packing")

    print(("SELFTEST FAIL" if fails else "SELFTEST PASS") + f" ({5 - fails}/5)")
    return 1 if fails else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="dist/ea-supplement-anon.tar.gz")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.check:
        return check(REPO, verbose=True)
    if check(REPO, verbose=True) != 0:
        return 1
    out = build(select(REPO), REPO, REPO / a.out)
    data = out.read_bytes()
    print(f"wrote {out} ({len(data):,} bytes, sha256 {hashlib.sha256(data).hexdigest()})")
    with tarfile.open(out) as tf:
        print(f"archive members: {len(tf.getnames())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
