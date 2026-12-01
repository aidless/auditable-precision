"""The supplement tool has to be able to fail before it may say "clean".

Two kinds of test: the tool's own injected-counterevidence selftest, and tests
of the artifact it actually produces from this repository.
"""

import ast
import importlib.util
import json
import pathlib
import tarfile

REPO = pathlib.Path(__file__).resolve().parent.parent


def _tool():
    spec = importlib.util.spec_from_file_location("make_supplement", REPO / "tools/make_supplement.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _gate_inputs():
    """Files the recompute gate names, resolved to real paths on disk.

    Directory prefixes are dropped: only files that exist count as inputs.
    """
    src = (REPO / "paper/audit_numbers.py").read_text()
    found = set()
    for node in ast.walk(ast.parse(src)):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        v = node.value
        if len(v) > 120 or "\n" in v:  # prose constants are not paths
            continue
        for cand in (v, f"data/{v}", f"paper/{v}", f"paper/evidence/runs/{v}"):
            try:
                if (REPO / cand).is_file():
                    found.add(cand)
            except OSError:  # "File name too long": not a path at all
                pass
    return found


def test_selftest_passes():
    assert _tool().selftest() == 0


def test_allowlist_refuses_backups_and_compiled_manuscripts():
    mod = _tool()
    names = [p.relative_to(REPO).as_posix() for p in mod.select(REPO)]
    assert names, "allowlist selected nothing"
    for bad in (".bak-", "/vendor/", "/data/pmc/", "main.pdf", "__pycache__"):
        assert not [n for n in names if bad in "/" + n], f"selected a {bad} path"


def test_selected_set_covers_every_file_the_gate_reads():
    """The first build shipped without data/census_checklist.json and the
    unpacked run died with FileNotFoundError; this is that defect as a test."""
    mod = _tool()
    selected = {p.relative_to(REPO).as_posix() for p in mod.select(REPO)}
    needed = {p for p in _gate_inputs() if p.startswith(("data/", "paper/"))}
    missing = sorted(needed - selected)
    assert not missing, f"package omits inputs the gate reads: {missing}"


def test_archive_never_ships_bytecode():
    """A .pyc folds `"Zew" "en"` back into one literal.

    Splicing the identifier in source keeps the source clean but CPython
    constant-folds adjacent string literals at compile time, so any shipped
    __pycache__ would carry the name in plain bytes. Verified on this machine:
    tools/__pycache__/make_supplement.cpython-312.pyc contains the full name.
    """
    mod = _tool()
    assert not [p for p in mod.select(REPO) if p.suffix == ".pyc" or "__pycache__" in p.parts]
    assert "__pycache__" in mod.FORBIDDEN_SUBSTRINGS


def test_built_archive_is_identity_free_and_complete(tmp_path):
    mod = _tool()
    out = mod.build(mod.select(REPO), REPO, tmp_path / "sup.tar.gz")
    with tarfile.open(out) as tf:
        names = tf.getnames()
        assert "MANIFEST.json" in names
        man = json.load(tf.extractfile("MANIFEST.json"))
        assert set(man["members"]) == set(names) - {"MANIFEST.json"}
        assert "data/pmc/" in man["withheld"]
        assert not [n for n in names if n.endswith("main.pdf")]
        for name in names:
            blob = tf.extractfile(name).read()
            for old, _ in mod.IDENTITY:
                assert old.encode() not in blob, f"{name} still contains {old!r}"
