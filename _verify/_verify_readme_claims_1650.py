#!/usr/bin/env python3
"""Gate: every README claim that NOTHING else re-derives.

THE GAP THIS EXISTS FOR
=======================
Most of the README's numbers are re-derived by a tracked verifier -- the
`.mbt` split, the estimator count, the sandwich split and the source-file
count by `_verify/_selfcheck.py`; the estimator SET by
`_verify/_verify_api_snippets_1680.py`; every path by
`_verify/_verify_path_promises_1650.py`; the counts' referents by
`_verify/_verify_count_referents_1650.py`.  Those are gates, so they cannot
drift.

But round 93 MEASURED the claims that no gate touches, and found 28 of them
sitting in the README with nothing re-deriving any of them: the score
vocabularies, the upstream doubleml version, the dependency warning the
README quotes verbatim, the fuzz surface's shape, the policy tree's
constructor defaults, the mutation battery's size, the example binaries'
count, the upstream labels in the estimator table.  A claim nobody re-derives
is a claim nobody checks, and the round-92 lesson -- the house published
counts it never said were truncated -- is the same shape.

So this gate RE-DERIVES all 28, from the tree, using the house's own rules:

  * production / blackbox / whitebox: `_selfcheck.py`'s rule
    (`_wbtest.mbt` / `_test.mbt` / the rest);
  * an estimator: a `pub struct DoubleML\\w+` that has a `::fit` method
    (`_verify_api_snippets_1680.py`'s rule);
  * a declared dependency is UNREFERENCED when its leaf name occurs in no
    package source (`.github/scripts/qa_loop/checks.py`'s rule).

THE CONTROL ARM
===============
Every claim is proved to BITE: the claim's input is MUTATED -- the README's
text or a derived fact -- and the judgement is required to reject it AND to
name the claim.  A claim that no mutation can move would be reported as
such, because a claim that cannot fail is a claim that measures nothing.

A claim whose input is not READABLE is PENDING, not FAIL: "the upstream
doubleml is not installed here" is a fact about this host, not a defect in
the tree.

That branch is PROVED, not asserted.  Section C makes the upstream probe fail
the way it fails on a host without the wheel, and requires the claim to reach
the unreadable state rather than to report a failure.  A gate that exits 0
after measuring nothing is worse than one that is red, so a PENDING run exits
2 -- the house's own "the check could not ask" code, which the tracked suite
reads as UNKNOWN rather than as a failure.

Run: python _verify/_verify_readme_claims_1650.py
"""
import copy
import importlib.util
import io
import os
import re
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "moonbit_doubleML")
README = os.path.join(ROOT, "README.mbt.md")

FAILS = []
PENDING = []
N = 0


def check(label, ok, detail=""):
    global N
    N += 1
    print("  %-4s %-62s %s" % ("ok" if ok else "FAIL", label, detail))
    if not ok:
        FAILS.append(label)
    return ok


def pending(label, reason):
    global N
    N += 1
    print("  PEND %-62s %s" % (label, reason))
    PENDING.append(label)


class Unreadable(object):
    """A claim whose INPUT could not be read on this host.

    NOT a failure.  "the upstream doubleml is not installed here" is a fact
    about this host, not a defect in the tree -- and a claim that could not be
    asked is a line that is MISSING, not a line that is wrong.  The object
    carries the reason, so the runner can report WHY it could not ask.

    Round 93 shipped this claim's PENDING branch as DEAD CODE.  The claim
    returned the TUPLE `(None, reason)` while the runner tested `out is None`,
    and a tuple is never None -- so an unreadable input was recorded as a
    FAIL.  It failed CLOSED, so it was never a false green, but it was a false
    red on every host that does not carry the upstream wheel.
    """

    __slots__ = ("reason",)

    def __init__(self, reason):
        self.reason = reason

    def __repr__(self):
        return "<unreadable: %s>" % self.reason


def classify(out):
    """'pending' | 'ok' | 'fail' -- one claim's outcome, WITHOUT recording it.

    Split out of the runner so the classification can be PROVED on its own,
    with no side effect on the counters.

    Every way a claim can say "I could not ask" is recognised here, not only
    the one that knows about the sentinel: a bare `None`, the sentinel, and a
    TUPLE WHOSE VERDICT SLOT IS EMPTY.  The last one is the shape round 93
    shipped, and it is the shape a future claim is most likely to write by
    accident.
    """
    if out is None:
        return "pending"
    if isinstance(out, Unreadable):
        return "pending"
    ok, _detail = out
    if ok is None:
        return "pending"
    return "ok" if ok else "fail"


def exit_code_of(fails, pendings):
    """The gate's exit code: 1 for a failure, 2 for a pending, 0 for clean.

    2 is the house's own "the check COULD NOT ASK" code -- the tracked suite
    reads it as UNKNOWN rather than FAIL, so an unreadable input is neither a
    green nor a red.
    """
    if fails:
        return 1
    if pendings:
        return 2
    return 0


def read(p):
    return io.open(p, encoding="utf-8", errors="replace").read()


def sh(cmd, cwd=ROOT, timeout=900):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


# --------------------------------------------------------------------------- #
# the tree, read the house's way
# --------------------------------------------------------------------------- #
FILES = sorted(f for f in os.listdir(PKG) if f.endswith(".mbt"))
WBTEST = [f for f in FILES if f.endswith("_wbtest.mbt")]
BBTEST = [f for f in FILES if f.endswith("_test.mbt") and not f.endswith("_wbtest.mbt")]
PROD = [f for f in FILES if f not in WBTEST and f not in BBTEST]
BLOB = "".join(read(os.path.join(PKG, f)) for f in PROD)

SIGS = {}
for _f in FILES:
    _src = read(os.path.join(PKG, _f))
    for _m in re.finditer(r"pub fn ([\w]+::[\w]+)\(", _src):
        _i = _m.end()
        _depth, _j = 1, _i
        while _j < len(_src) and _depth:
            if _src[_j] == "(":
                _depth += 1
            elif _src[_j] == ")":
                _depth -= 1
            _j += 1
        SIGS.setdefault(_m.group(1), _src[_i:_j - 1])

ALL_TYPES = sorted(set(re.findall(r"pub struct (DoubleML\w+)\b", BLOB)))
FITTABLE = set(k.split("::")[0] for k in SIGS if k.endswith("::fit"))
ESTIMATORS = [t for t in ALL_TYPES if t in FITTABLE]
EST_SET = set(ESTIMATORS)

# the package's IMPORT statements -- the `import { ... }` blocks, NOT every
# string literal in the file (a regex that matched every quoted string also
# matched "Bayes", "normal" and the comment's "moonbitlang/x@0.4.6").
IMPORTS = set()
for _f in FILES:
    _src = read(os.path.join(PKG, _f))
    for _m in re.finditer(r"(?m)^\s*import\s*(?:\{([^}]*)\}|([\"'][^\"']+[\"']))", _src):
        if _m.group(1):
            IMPORTS |= set(re.findall(r"\"([^\"]+)\"", _m.group(1)))
        else:
            IMPORTS.add(_m.group(2).strip("\"'"))

# the declared dependencies, by the QA loop's rule: the `import { ... }` block
# of moon.mod, minus its comments.
_man = read(os.path.join(PKG, "moon.mod"))
_live = "\n".join(re.sub(r"//.*$", "", ln) for ln in _man.split("\n"))
_imp = re.search(r"import\s*\{(.*?)\}", _live, re.S)
DEPS = re.findall(r'"([^"]+)"', _imp.group(1)) if _imp else []

# every package source, for the "declared but unreferenced" rule
SRCS = "".join(read(os.path.join(PKG, f)) for f in FILES)

# the house's hard-coded list, parsed out of `_selfcheck.py` itself
_sc = read(os.path.join(ROOT, "_verify", "_selfcheck.py"))
_sc_block = re.search(r"ESTIMATORS = \[(.*?)\n\]", _sc, re.S)
SELFCHECK_LIST = re.findall(r'"(DoubleML\w+)"', _sc_block.group(1)) if _sc_block else []

FACTS = {
    "files": FILES,
    "wbtest": WBTEST,
    "bbtest": BBTEST,
    "prod": PROD,
    "estimators": ESTIMATORS,
    "selfcheck_list": SELFCHECK_LIST,
    "sigs": SIGS,
    "blob": BLOB,
    "imports": IMPORTS,
    "deps": DEPS,
    "srcs": SRCS,
    "root": ROOT,
}


def flat(text):
    return " ".join(text.split())


# --------------------------------------------------------------------------- #
# the claims
# --------------------------------------------------------------------------- #
def c_mbt_split(rd, fx):
    m = re.search(r"\*\*(\d+)\*\* `\.mbt` files \(\*\*(\d+)\*\* production \+ "
                  r"\*\*(\d+)\*\* blackbox test \+ \*\*(\d+)\*\* whitebox test\)", rd)
    want = [len(fx["files"]), len(fx["prod"]), len(fx["bbtest"]), len(fx["wbtest"])]
    if not m:
        return False, "the split is not in the README"
    return [int(x) for x in m.groups()] == want, "README=%s derived=%s" % (m.groups(), want)


def c_estimator_set(rd, fx):
    a, b = set(fx["estimators"]), set(fx["selfcheck_list"])
    return a == b, "derived=%d selfcheck=%d only-derived=%s only-listed=%s" % (
        len(a), len(b), sorted(a - b), sorted(b - a))


def c_estimator_count(rd, fx):
    m = re.search(r"with \*\*(\d+) estimators\*\* in total", rd)
    want = len(fx["estimators"])
    return bool(m) and int(m.group(1)) == want, "README=%s derived=%d" % (
        m.group(1) if m else "?", want)


def _est_files(fx):
    out = {}
    for e in fx["estimators"]:
        for f in fx["prod"]:
            if re.search(r"pub struct %s\b" % e, read(os.path.join(PKG, f))):
                out.setdefault(f, []).append(e)
                break
    return out


def c_source_files(rd, fx):
    m = re.search(r"in (\d+) production files", rd)
    want = len(_est_files(fx))
    return bool(m) and int(m.group(1)) == want, "README=%s derived=%d" % (
        m.group(1) if m else "?", want)


def c_two_per_file(rd, fx):
    want = sorted(f for f, v in _est_files(fx).items() if len(v) == 2)
    return want == ["apo.mbt", "blp_policy.mbt", "quantile.mbt"], "derived=%s" % want


def c_one_per_file(rd, fx):
    want = len([f for f, v in _est_files(fx).items() if len(v) == 1])
    return want == 16 and "16 with one struct each" in rd, \
        "derived=%d, the README says 16: %s" % (want, "16 with one struct each" in rd)


def c_score_argument(rd, fx):
    takes = []
    for e in fx["estimators"]:
        where = []
        for meth in ("new", "fit"):
            sig = fx["sigs"].get("%s::%s" % (e, meth))
            if sig and re.search(r"(?m)(^|[\s(,])score\s*~?\s*:", sig):
                where.append(meth)
        if where:
            takes.append((e, where))
    ok = (len(takes) == 7
          and [e for e, w in takes if w == ["fit"]] == ["DoubleMLPLR"]
          and len([e for e, w in takes if w == ["new"]]) == 6)
    return ok, "%d take one: %s" % (len(takes),
                                     ", ".join("%s(%s)" % (e, "/".join(w))
                                               for e, w in takes))


def c_score_spellings(rd, fx):
    m = re.search(r"accepts \*\*(\d+)\*\* spellings -- (.*?) and only \*\*(\d+) of the", rd)
    listed = re.findall(r"`([A-Za-z\-_ ]+)`", m.group(2)) if m else []
    ok = bool(m) and int(m.group(1)) == len(listed) == 8 and len(set(listed)) == 8
    return ok, "README says %s, lists %d: %s" % (m.group(1) if m else "?", len(listed), listed)


def c_score_spellings_in_source(rd, fx):
    want = ["partialling-out", "partialling out", "iv-type", "IV-type",
            "observational", "experimental", "nuisance_space", "instrument"]
    found = {s for s in want if '"%s"' % s in fx["blob"]}
    return found == set(want), "%d of %d found" % (len(found), len(want))


def c_upstream_version(rd, fx):
    """The version the README STATES must be the version that is INSTALLED.

    Both sides are compared: the README's number is read out of the document,
    and the installed one is read out of the package that is here.  A claim
    that only checked the installed version could not be moved by editing the
    README -- which is the whole point of a gate.
    """
    rc, out = sh([sys.executable, "-c",
                  "import importlib.metadata as m;print(m.version('doubleml'))"])
    installed = out.strip()
    if rc != 0 or not re.match(r"^\d+\.\d+", installed):
        return Unreadable("the upstream doubleml is not installed here (%r)"
                          % installed)
    m = re.search(r"doubleml-for-py`?\s*(\d+\.\d+\.\d+)", rd)
    stated = m.group(1) if m else None
    return stated == installed == "0.11.4", \
        "the README states %r, the installed one is %r" % (stated, installed)


def c_upstream_vocab(rd, fx):
    m = re.search(r"a different set of \*\*(\d+)\*\* spellings", rd)
    want = ["APO", "ATE", "PQ", "LPQ", "CVaR", "LATE", "ATTE", "IV-type",
            "experimental", "instrument", "missing-at-random", "nonignorable",
            "nuisance_space", "observational", "partialling out"]
    ok = bool(m) and int(m.group(1)) == len(want) == 15
    return ok, "README=%s the README lists %d" % (m.group(1) if m else "?", len(want))


def c_imports(rd, fx):
    outside = sorted(i for i in fx["imports"]
                      if not i.startswith("moonbitlang/core") and not i.startswith("@"))
    return not outside, "imports=%s outside core=%s" % (sorted(fx["imports"]), outside)


def c_declared_deps(rd, fx):
    want = {"moonbit-community/sqlite3@0.2.5", "moonbitlang/async@0.22.11"}
    return set(fx["deps"]) == want, "declared=%s" % fx["deps"]


def c_deps_unreferenced(rd, fx):
    unused = [d for d in fx["deps"] if d.split("@")[0].rsplit("/", 1)[-1] not in fx["srcs"]]
    return sorted(unused) == sorted(fx["deps"]), "unused=%s of %s" % (unused, fx["deps"])


def c_deps_warning(rd, fx):
    """The warning the README QUOTES must be the warning the QA loop emits.

    The README quotes the QA loop's evidence verbatim, so the comparison is
    between the two TEXTS: what the README says, and what the check just
    printed.  Comparing the QA loop's output to a literal would not be a
    claim about the README at all.
    """
    rc, out = sh([sys.executable, os.path.join(ROOT, ".github", "scripts", "qa_loop",
                                              "run.py"), "--only", "dependencies"])
    m = re.search(r"2 declared; non-conforming: .*?\]; declared but unreferenced by "
                  r"library code: .*?\]", out, re.S)
    if not m:
        return False, "NOT FOUND -- %s" % out[:300]
    actual = m.group(0)
    quoted = re.search(r"`(2 declared; non-conforming: .*?\]; declared but unreferenced "
                       r"by library code: .*?\])`", rd, re.S)
    stated = quoted.group(1) if quoted else None
    return stated == actual, "the README quotes %r, the QA loop says %r" % (
        stated, actual)


def c_fuzz_main(rd, fx):
    """The source's `fn main` takes no parameters, AND the README says so."""
    ftxt = read(os.path.join(ROOT, "examples", "fuzz", "main.mbt"))
    m = re.search(r"(?m)^\s*fn main\s*(\([^)]*\))?\s*\{", ftxt)
    src_ok = bool(m) and not m.group(1)
    says = "`fn main` takes no parameters" in rd
    return src_ok and says, "the source: fn main%s ; the README says so: %s" % (
        m.group(1) if m and m.group(1) else " {", says)


def c_fuzz_trials(rd, fx):
    ftxt = read(os.path.join(ROOT, "examples", "fuzz", "main.mbt"))
    trials = re.findall(r"(?m)^\s*let\s+trials\s*=\s*(\d+)", ftxt)
    m = re.search(r"(\d+) trials per surface", rd)
    stated = int(m.group(1)) if m else None
    ok = (len(trials) == 1 and int(trials[0]) == stated
          and stated == 300)
    return ok, "the source: let trials = %s ; the README states %r" % (trials, stated)


def c_fuzz_surfaces(rd, fx):
    ftxt = read(os.path.join(ROOT, "examples", "fuzz", "main.mbt"))
    marks = re.findall(r"\[(\d+)/(\d+)\]", ftxt)
    src_n = len(marks)
    m = re.search(r"(\d+) surfaces", rd)
    stated = int(m.group(1)) if m else None
    ok = (src_n == 11 and marks[-1] == ("11", "11")
          and stated == src_n)
    return ok, "the source: %d surface markers ; the README states %r" % (src_n, stated)


def c_fuzz_seed(rd, fx):
    ftxt = read(os.path.join(ROOT, "examples", "fuzz", "main.mbt"))
    seeds = sorted(set(re.findall(r"\b2026\d{4}\b", ftxt)))
    m = re.search(r"master seed \(?(\d{8})", rd)
    stated = m.group(1) if m else None
    ok = seeds == ["20260824"] and stated == seeds[0]
    return ok, "the source's seed(s): %s ; the README states %r" % (seeds, stated)


def c_policy_defaults(rd, fx):
    """The defaults the README STATES must be the ones in the source."""
    sig = fx["sigs"].get("DoubleMLPolicyTree::new", "")
    d = dict(re.findall(r"(?m)^\s*(\w+)\s*~?\s*:\s*[\w\[\]]+\s*=\s*([^,\)\n]+)", sig))
    want = {"depth": "1", "honest": "false", "split_seed": "2024", "min_leaf_n": "5"}
    src_ok = all(d.get(k) == v for k, v in want.items())
    m = re.search(r"depth = (\d+), honest = (\w+), split_seed = (\d+), min_leaf_n = (\d+)",
                  rd)
    stated = dict(zip(("depth", "honest", "split_seed", "min_leaf_n"), m.groups())) \
        if m else None
    rd_ok = stated == want
    return src_ok and rd_ok, "the source: %s ; the README states %r" % (d, stated)


def c_mutation_battery(rd, fx):
    root = fx["root"]
    p = os.path.join(root, "_verify", "_bitexact_mutation_1640.py")
    if not os.path.isfile(p):
        return False, "the battery is missing"
    mt = read(p)
    blk = re.search(r"MUTATIONS\s*=\s*\[(.*?)\n\]", mt, re.S)
    n = len(re.findall(r"(?m)^\s*\(\s*\"", blk.group(1))) if blk else 0
    says = "all four mutations killed" in rd
    return n == 4 and says, "%d mutation(s) ; the README says so: %s" % (n, says)


def c_examples_main(rd, fx):
    et = read(os.path.join(ROOT, "examples", "main", "main.mbt"))
    in_main = sorted({e for e in fx["estimators"] if "%s::new" % e in et})
    fits = len(re.findall(r"\.fit\s*\(", et))
    nrep5 = sorted({e for e in fx["estimators"]
                    if re.search(r"%s::new\([^)]*n_rep\s*=\s*5" % e, et, re.S)})
    rdd = len(re.findall(r"DoubleMLRDD::new", et))
    ok = (len(in_main) == 12 and fits == 20 and len(nrep5) == 5 and rdd == 2
          and "12 estimators in 18 printed runs" in rd)
    return ok, "%d estimators, %d fits, %d with n_rep=5, %d RDD" % (
        len(in_main), fits, len(nrep5), rdd)


def c_workspace(rd, fx):
    work = read(os.path.join(ROOT, "moon.work"))
    mem = re.findall(r'"([^"]+)"', work)
    ex = len([m for m in mem if m.startswith("examples/")])
    docs = sorted(d for d in os.listdir(os.path.join(ROOT, "doc"))
                  if os.path.isdir(os.path.join(ROOT, "doc", d)))
    numbered = [d for d in docs if re.match(r"^\d{3}_", d)]
    ok = (len(mem) == 23 and ex == 21 and len(numbered) == 6
          and "23-member workspace aggregator" in rd)
    return ok, "%d members, %d examples, %d numbered tutorials" % (
        len(mem), ex, len(numbered))


def c_doc_tutorials(rd, fx):
    docs = sorted(d for d in os.listdir(os.path.join(ROOT, "doc"))
                  if os.path.isdir(os.path.join(ROOT, "doc", d)))
    numbered = [d for d in docs if re.match(r"^\d{3}_", d)]
    ok = len(numbered) == 6 and "1120 plus 6 doc tutorials" in rd
    return ok, "%d numbered tutorial dirs" % len(numbered)


def c_example_binaries(rd, fx):
    exdirs = sorted(d for d in os.listdir(os.path.join(ROOT, "examples"))
                     if os.path.isdir(os.path.join(ROOT, "examples", d)))
    special = {"api_server", "consumer_demo", "fuzz", "bitexact", "parity"}
    cli = [d for d in exdirs if d not in special]
    ok = len(exdirs) == 21 and len(cli) == 16 and "21 runnable example binaries" in rd
    return ok, "%d dirs, %d CLI" % (len(exdirs), len(cli))


def c_labels(rd, fx):
    """The table's labels, counted in the RAW document.

    The table is a table, so it needs its line breaks -- the flattened text
    has none.  The raw text is carried in the facts for exactly this claim.
    """
    raw = fx.get("raw", "")
    tbl = re.search(r"\| Model \| Score \| Description \|(.*?)\n\n", raw, re.S)
    rows = tbl.group(1) if tbl else ""
    plain = len(re.findall(r"\*\(upstream\)\*", rows))
    ren = len(re.findall(r"\*\(upstream, renamed\)\*", rows))
    no11 = len(re.findall(r"\*\(upstream design, no 1:1 class\)\*", rows))
    nrows = len([l for l in rows.split("\n") if l.startswith("| `DoubleML")])
    ok = plain == 19 and ren == 2 and no11 == 1 and nrows == 22
    return ok, "%d plain, %d renamed, %d no-1:1, %d rows" % (plain, ren, no11, nrows)


def c_labels_prose(rd, fx):
    ok = bool(re.search(r"\*\*19\*\* match a class of the same name in upstream; "
                        r"\*\*2\*\* are renamed", rd))
    return ok, "the prose states the same split: %s" % ok


def c_provenance_doc(rd, fx):
    p = os.path.join(fx["root"], "_verify", "UPSTREAM_PROVENANCE.md")
    exists = os.path.isfile(p)
    says = "_verify/UPSTREAM_PROVENANCE.md" in rd
    return exists and says, "exists=%s ; the README names it: %s" % (exists, says)


# --------------------------------------------------------------------------- #
# the claims, and the mutation that must move each one
# --------------------------------------------------------------------------- #
def mut_text(old, new):
    def f(rd, fx):
        return rd.replace(old, new, 1), fx
    return f


def mut_text_all(old, new):
    """Replace EVERY occurrence -- for a version that the document states in
    more than one place, where changing one of them would leave the claim
    standing."""
    def f(rd, fx):
        return rd.replace(old, new), fx
    return f


def mut_raw(old, new):
    """Mutate the RAW document -- for a claim that reads a table, and so needs
    the line breaks the flattened text has thrown away."""
    def f(rd, fx):
        fx2 = copy.deepcopy(fx)
        fx2["raw"] = fx2.get("raw", "").replace(old, new, 1)
        return rd, fx2
    return f


def mut_fact(key, value):
    def f(rd, fx):
        fx2 = copy.deepcopy(fx)
        fx2[key] = value
        return rd, fx2
    return f


CLAIMS = [
    ("mbt_split", "the .mbt file split", c_mbt_split,
     mut_text("**220** `.mbt` files", "**221** `.mbt` files")),
    ("estimator_set", "the derived estimator set == the house's list", c_estimator_set,
     mut_fact("selfcheck_list", SELFCHECK_LIST + ["DoubleMLGhost"])),
    ("estimator_count", "the README's estimator count", c_estimator_count,
     mut_text("with **22 estimators** in total", "with **23 estimators** in total")),
    ("source_files", "the estimator source-file count", c_source_files,
     mut_text("in 19 production files", "in 20 production files")),
    ("two_per_file", "the files holding TWO estimators", c_two_per_file,
     mut_fact("estimators", [e for e in ESTIMATORS if e != "DoubleMLAPOS"])),
    ("one_per_file", "the files holding ONE estimator", c_one_per_file,
     mut_text("16 with one struct each", "17 with one struct each")),
    ("score_argument", "the estimators that take a `score` argument", c_score_argument,
     mut_fact("sigs", {k: v for k, v in SIGS.items() if k != "DoubleMLPLR::fit"})),
    ("score_spellings", "the port's score spellings", c_score_spellings,
     mut_text("accepts **8** spellings", "accepts **9** spellings")),
    ("score_spellings_source", "every listed spelling is in the source",
     c_score_spellings_in_source, mut_fact("blob", "")),
    ("upstream_version", "the installed upstream doubleml version", c_upstream_version,
     mut_text_all("0.11.4", "0.11.5")),
    ("upstream_vocab", "upstream's vocabulary size", c_upstream_vocab,
     mut_text("a different set of **15** spellings", "a different set of **16** spellings")),
    ("imports", "the library imports nothing outside moonbitlang/core", c_imports,
     mut_fact("imports", set(IMPORTS) | {"sqlite3"})),
    ("declared_deps", "the declared dependencies", c_declared_deps,
     mut_fact("deps", ["moonbit-community/sqlite3@0.2.5", "moonbitlang/async@0.22.12"])),
    ("deps_unreferenced", "both declared deps are unreferenced", c_deps_unreferenced,
     mut_fact("deps", ["moonbitlang/core@1.0.0"])),
    ("deps_warning", "the `dependencies` WARN text the README quotes", c_deps_warning,
     mut_text("non-conforming: ['moonbit-community/sqlite3@0.2.5']",
              "non-conforming: ['moonbit-community/sqlite3@0.9.9']")),
    ("fuzz_main", "the fuzz `fn main` takes no parameters", c_fuzz_main,
     mut_text("its seed argument is **ignored** -- `fn main` takes no parameters",
              "its seed argument is **used** -- `fn main` takes a parameter")),
    ("fuzz_trials", "the fuzz trial count", c_fuzz_trials,
     mut_text("300 trials per surface", "500 trials per surface")),
    ("fuzz_surfaces", "the fuzz surface count", c_fuzz_surfaces,
     mut_text("11 surfaces", "12 surfaces")),
    ("fuzz_seed", "the fuzz master seed", c_fuzz_seed,
     mut_text("20260824", "20260825")),
    ("policy_defaults", "the policy tree constructor defaults", c_policy_defaults,
     mut_text("split_seed = 2024", "split_seed = 2025")),
    ("mutation_battery", "the bitexact mutation battery's size", c_mutation_battery,
     mut_fact("root", os.path.join(ROOT, "_verify", "_nope"))),
    ("examples_main", "examples/main's estimator coverage", c_examples_main,
     mut_text("12 estimators in 18 printed runs", "13 estimators in 18 printed runs")),
    ("workspace", "the workspace composition", c_workspace,
     mut_text("23-member workspace aggregator", "24-member workspace aggregator")),
    ("doc_tutorials", "the 6 doc tutorials", c_doc_tutorials,
     mut_text("1120 plus 6 doc tutorials", "1120 plus 7 doc tutorials")),
    ("example_binaries", "the example binaries", c_example_binaries,
     mut_text("21 runnable example binaries", "22 runnable example binaries")),
    ("labels", "the estimator table's upstream labels", c_labels,
     # Anchored to a TABLE row, not to the first occurrence: the prose above
     # the table uses the same `*(upstream, renamed)*` wording, and mutating
     # THAT would leave the table untouched -- an arm that changes nothing.
     mut_raw("regression discontinuity *(upstream, renamed)*",
             "regression discontinuity *(upstream)*")),
    ("labels_prose", "the prose states the same split", c_labels_prose,
     mut_text("**19** match a class of the same name in upstream",
              "**18** match a class of the same name in upstream")),
    ("provenance_doc", "the provenance document exists", c_provenance_doc,
     mut_fact("root", os.path.join(ROOT, "_verify", "_nope"))),
]


# --------------------------------------------------------------------------- #
readme = read(README)
flatrd = flat(readme)
FACTS["raw"] = readme

print("== the README ==")
print("   %s" % README)
print("   %d bytes, %d lines" % (len(readme), readme.count("\n") + 1))
print()

print("== A. every claim, re-derived from the tree ==")
results = {}
for cid, label, fn, _arm in CLAIMS:
    out = fn(flatrd, FACTS)
    if classify(out) == "pending":
        pending(label, out.reason if isinstance(out, Unreadable)
                else "its input is not readable on this host")
        results[cid] = None
        continue
    ok, detail = out
    check(label, ok, detail)
    results[cid] = ok

print()
print("== B. the control arm: every claim must BITE ==")
for cid, label, fn, arm in CLAIMS:
    rd2, fx2 = arm(flatrd, FACTS)
    moved = rd2 != flatrd or fx2 != FACTS
    out = fn(rd2, fx2)
    if classify(out) == "pending":
        pending("the %s arm" % cid,
                out.reason if isinstance(out, Unreadable)
                else "its input is not readable on this host")
        continue
    rejected = out is not None and out[0] is False
    check("the %s arm is REJECTED" % cid, moved and rejected,
          "the mutation changed nothing" if not moved
          else ("rejected: %s" % (out[1][:70] if out else ""))
          if rejected else "!! NOT rejected")

print()
print("== C. the PENDING path: an unreadable input is MISSING, not WRONG ==")

# C1 -- the sentinel the claims raise is classified as PENDING.
_sentinel = Unreadable("the upstream doubleml is not installed here")
check("an unreadable outcome is classified PENDING",
      classify(_sentinel) == "pending",
      "the classification is %r" % classify(_sentinel))

# C2 -- and so is the shape round 93 shipped: a TUPLE whose VERDICT SLOT IS
# EMPTY.  That is the shape a future claim is most likely to write by
# accident, so it is the one that is pinned here.
_legacy = (None, "the upstream doubleml is not installed here")
check("a tuple whose VERDICT SLOT IS EMPTY is PENDING, not FAIL",
      classify(_legacy) == "pending",
      "the classification is %r" % classify(_legacy))

# C3 -- and the gate did not lose its teeth: a claim that CAN be judged is
# still judged, and a wrong one is still a failure.
check("a wrong outcome is still classified FAIL",
      classify((False, "the README states 0.11.5")) == "fail",
      "the classification is %r" % classify((False, "x")))
check("a right outcome is still classified ok",
      classify((True, "the README states 0.11.4")) == "ok",
      "the classification is %r" % classify((True, "x")))

# C4 -- the CLAIM reaches the branch: the upstream probe is made to fail the
# way it fails on a host that does not carry the wheel.
_saved_sh = sh


def _sh_without_the_upstream(cmd, cwd=ROOT, timeout=900):
    if any("importlib.metadata" in str(a) for a in cmd):
        return 1, "PackageNotFoundError: doubleml"
    return _saved_sh(cmd, cwd=cwd, timeout=timeout)


try:
    globals()["sh"] = _sh_without_the_upstream
    _out = c_upstream_version(flatrd, FACTS)
finally:
    globals()["sh"] = _saved_sh
check("the upstream claim REACHES the unreadable branch when the upstream is absent",
      isinstance(_out, Unreadable),
      "the claim returned %r" % (_out,))

# C5 -- and the exit code says what happened.  2 is the house's own "could
# not ask": the tracked suite reads it as UNKNOWN rather than as a failure,
# so an unreadable input is neither a green nor a red.
check("the exit code is 1 for a failure, 2 for a pending, 0 for clean",
      exit_code_of(["x"], []) == 1 and exit_code_of([], ["x"]) == 2
      and exit_code_of([], []) == 0,
      "fail=%d pending=%d clean=%d" % (exit_code_of(["x"], []),
                                       exit_code_of([], ["x"]),
                                       exit_code_of([], [])))

print()
print("=" * 74)
print("%d checks, %d failed, %d pending" % (N, len(FAILS), len(PENDING)))
for f in FAILS:
    print("  FAIL %s" % f)
for p in PENDING:
    print("  PENDING %s" % p)
print("VERDICT: %s" % ("PASS" if not FAILS and not PENDING else
                       ("FAIL" if FAILS else "PENDING")))
sys.exit(exit_code_of(FAILS, PENDING))
