#!/usr/bin/env python3
"""Measure the house's ANALYSER EVIDENCE on the PACKAGE -- the artefact the
registry serves -- and write the record the release publishes.

WHY THIS EXISTS
===============
Round 92 measured the house's own analyser runs and read the report's own
table:

    | Functions entered | 1137 | ... | its own budget | spent |

The tool's module-wide STEP BUDGET (100,000 by default) stopped the dynamic
layer after 274 of the package's 1411 analysed functions, and the house had
been publishing the resulting counts as if the scan had covered the package.
The house raised the CFG layer's caps (`--max-cfg-functions`, `--max-cfg`) and
never raised this one, and the run was called "the full view".

Because the budget is spent in FILE ORDER, the truncation point depends on
what ELSE is in the scanned directory: the repository view and the package
view disagree about the same library file.  So the scope has to be the
ARTEFACT, and the coverage has to travel with the counts.

WHAT IT DOES
============
  1. DERIVES the package directory: the workspace member (`moon.work`) whose
     `moon.mod` declares the package NAME.  Nothing here is a hand-kept path.
  2. COPIES that directory to a scratch tree outside the repository, so the
     measurement cannot see -- or leave -- anything the working tree holds.
  3. RUNS the analyser on the copy, with the flags in `ANALYSER_FLAGS`.
  4. READS the tool's OWN report: the ingestion table and the per-package
     table say how many functions were entered and how many were SKIPPED.
  5. WRITES the record: the scope, the coverage, the counts, and a digest of
     the package's bytes so a later reader can tell that the evidence is
     about THIS package.

The budget is given EXPLICITLY, not left at the tool's default: a default
that moves under the house would move the evidence silently.  The TOOL
VERSION is pinned for the same reason, and it is pinned HERE, in the tracked
script: a version resolved at run time is a version that can move between the
run and the record -- and between the record and the release that publishes
it.  The registry's `latest` moved TWICE while the release that introduced
this pin was being written (0.1.42 -> 0.1.43 -> 0.1.44), so a run that
resolved `latest` would have named a version the release could not have
published.  At round 97 the pin moved to **0.1.50**, measured on the same
package: the tree delta is zero and the tool delta is 3530 -> 3542 findings.

TO MOVE THE PIN: run this script with `--resolve` to read the registry's
latest, measure that version against the pinned one on the same clone (the
house's protocol: one clone, every arm, compared record by record), and then
change the ONE line below.  The move is a visible act in the diff, and the
release that makes it publishes the delta it measured.

And the tool's table is read by WHAT its cells are, not by their names: the
budget column has been renamed by the tool between versions, and a report
whose budget cell cannot be read is REFUSED rather than read as a verdict.

Run: python _verify/_measure_analyser_package_1650.py [--out <record.json>]
     python _verify/_measure_analyser_package_1650.py --resolve
"""
import glob
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERIFY = os.path.join(ROOT, "_verify")

# The package this house ships.  Its NAME is an identity, not a count; its
# DIRECTORY is derived from the tree (see `package_dir`).
PACKAGE_NAME = "riantr/moonbit_doubleML"

# The analyser coordinate, and the flags the measurement runs with.  The
# verifier reads `ANALYSER_FLAGS` from HERE, so the two cannot drift.
ANALYSER = "riantr/LunaFlow"
ANALYSER_FLAGS = ["--funnel", "--max-cfg-functions", "3000", "--max-cfg", "12",
                  "--max-total-steps", "100000"]

# The analyser's VERSION, PINNED.  It was the registry's `latest` when this
# release resolved it, and it is named here so the evidence cannot move under
# the house: the run, the record and the release that publishes the record
# all name this version, and they cannot disagree.
#
# Round 97 moved it from 0.1.44 to 0.1.50: the registry's `latest` at
# 2026-12-17T14:25Z.  The SAME package (the digest did not move) reports 3542
# findings at 0.1.50 against 3530 at 0.1.44, and 0.1.44 re-measured on this
# tree reproduces round 95's record byte for byte -- so the delta is the tool.
ANALYSER_VERSION = "0.1.50"


# --------------------------------------------------------------------------- #
# the tree: the package directory, derived
# --------------------------------------------------------------------------- #
def package_dir():
    """The workspace member whose `moon.mod` declares the package NAME."""
    work = io.open(os.path.join(ROOT, "moon.work"), encoding="utf-8").read()
    members = re.findall(r'"([^"]+)"', work)
    for m in members:
        mod = os.path.join(ROOT, m.replace("/", os.sep), "moon.mod")
        if not os.path.isfile(mod):
            continue
        txt = io.open(mod, encoding="utf-8").read()
        name = re.search(r'(?m)^name\s*=\s*"([^"]+)"', txt)
        if name and name.group(1) == PACKAGE_NAME:
            return m.replace("/", os.sep), name.group(1)
    raise SystemExit("!! no workspace member declares the name %r" % PACKAGE_NAME)


def mbt_files(d):
    return sorted(f for f in os.listdir(d) if f.endswith(".mbt"))


def package_digest(d, files):
    """A digest over the package's SOURCE bytes -- the analyser's input.

    `moon.mod` is deliberately NOT in it: the version bump moves it, and the
    analyser's result does not depend on it.
    """
    h = hashlib.sha256()
    for f in files:
        h.update(f.encode("utf-8"))
        h.update(b"\0")
        with open(os.path.join(d, f), "rb") as fh:
            h.update(fh.read())
    return "sha256:" + h.hexdigest()


# --------------------------------------------------------------------------- #
# the tool's version, from the registry
# --------------------------------------------------------------------------- #
def resolve_latest(module, attempts=3):
    """The registry's latest version of this module.

    This is the re-pin procedure's helper -- it is how the house finds out
    that the pin has moved -- and it is the ONLY thing in this script that
    reads the network.  The release path is offline by design.

    A read that fails is retried, and a read that keeps failing STOPS the
    procedure: the pin must never be moved to a version nobody could read.
    """
    url = "https://mooncakes.io/api/v0/modules/%s" % module
    last = None
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "mavis-qa"})
            raw = urllib.request.urlopen(req, timeout=60).read().decode("utf-8")
            data = json.loads(raw)
            entries = data if isinstance(data, list) else data.get("versions", [])
            vs = []
            for e in entries:
                if isinstance(e, dict) and e.get("version"):
                    vs.append(e["version"])
                elif isinstance(e, str):
                    vs.append(e)
            if not vs:
                raise SystemExit("!! the registry lists no version of %s" % module)
            vs.sort(key=lambda v: tuple(int(p) for p in v.split(".")))
            return vs[-1]
        except SystemExit:
            raise
        except Exception as exc:                       # noqa: BLE001
            last = exc
            print("   (registry read failed: %s -- attempt %d of %d)"
                  % (exc, attempt, attempts))
    raise SystemExit("!! the registry read failed %d times: %s" % (attempts, last))


# --------------------------------------------------------------------------- #
# the report: the tool's OWN numbers
# --------------------------------------------------------------------------- #
def cell(txt, label):
    m = re.search(r"(?m)^\|\s*%s\s*\|\s*([^|]+?)\s*\|" % re.escape(label), txt)
    return m.group(1).strip() if m else None


def need_cell(txt, label):
    """A cell the measurement cannot do without: absent means REFUSED.

    A missing cell used to reach the record as `None`, and a `None` turned
    into a number is a number nobody measured.
    """
    v = cell(txt, label)
    if v is None:
        raise SystemExit("!! the report has no %r cell -- refusing to measure it"
                         % label)
    return v


def packages_table(txt):
    """The per-package table: entered / skipped / steps / events / findings /
    budget.  The column order comes from the table's own header row."""
    m = re.search(r"(?s)### 2\.1 The packages(.*?)(?:\n## |\Z)", txt)
    if not m:
        return None
    rows = [l.strip() for l in m.group(1).split("\n")
            if l.strip().startswith("|")]
    rows = [r for r in rows if not re.match(r"^\|[\s|:-]+\|$", r)]
    if len(rows) < 2:
        return None
    head = [c.strip() for c in rows[0].strip("|").split("|")]
    data = [c.strip() for c in rows[1].strip("|").split("|")]
    return dict(zip(head, data))


def budget_column(head):
    """The packages table's budget column -- found by WHAT it is.

    The tool renames this column between versions -- "Its own budget" at
    0.1.40, "Its own package step budget" at 0.1.43 -- so the column is found
    by its SHAPE.  A report with no such column, or with more than one, is
    REFUSED: reading a missing cell as "the budget was not spent" is how a
    measurement publishes a verdict the tool's own report contradicts.
    """
    hits = [h for h in head if "budget" in h.lower()]
    if len(hits) != 1:
        raise SystemExit("!! the packages table has %d budget columns (%r) -- "
                         "refusing to read a budget cell" % (len(hits), head))
    return hits[0]


# The cell's vocabulary is the tool's.  An unknown word is REFUSED: a
# measurement that cannot read the cell must not publish a verdict about it.
BUDGET_SPENT = ("spent",)
BUDGET_NOT_SPENT = ("not spent", "unused", "available", "not exhausted")


def budget_verdict(cell_text):
    """The verdict the tool's own budget cell carries."""
    v = (cell_text or "").strip().lower()
    if v in BUDGET_SPENT:
        return True
    if v in BUDGET_NOT_SPENT:
        return False
    raise SystemExit("!! the budget cell says %r, which is not a verdict this "
                     "house knows -- refusing to publish one"
                     % (cell_text or "").strip())


def need_column(pk, label):
    if label not in pk:
        raise SystemExit("!! the packages table has no %r column (%r) -- "
                         "refusing to measure it" % (label, sorted(pk.keys())))
    return pk[label]


def parse_report(md):
    txt = io.open(md, encoding="utf-8", errors="replace").read()
    pk = packages_table(txt) or {}
    out = {
        "files": need_cell(txt, "Source files parsed"),
        "functions_extracted": need_cell(txt, "Functions extracted"),
        "cfg_functions": need_cell(txt, "CFG functions"),
        "observed_functions": need_cell(txt, "Observed functions"),
        "steps": need_cell(txt, "Interpreted steps"),
    }
    out["functions_entered"] = need_column(pk, "Functions entered")
    out["functions_skipped"] = need_column(pk, "Functions skipped")
    col = budget_column(list(pk.keys()))
    out["budget_column"] = col
    out["budget_cell"] = (pk.get(col) or "").strip()
    out["budget_spent"] = budget_verdict(pk.get(col))
    return out


def parse_findings(jsonl):
    fam = {}
    sites = []
    n = 0
    with io.open(jsonl, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            n += 1
            fam[r.get("rule")] = fam.get(r.get("rule"), 0) + 1
            if r.get("rule") == "BUDGET-EXCEEDED":
                sites.append("%s:%s %s" % (r.get("file"), r.get("line"),
                                           r.get("fn")))
    return n, fam, sorted(sites)


# --------------------------------------------------------------------------- #
# the run
# --------------------------------------------------------------------------- #
def run_analyzer(pkg_copy, out_dir, version):
    """The analyser, run at the EXACT version that was resolved.

    The coordinate is pinned rather than `@latest`: the record names the
    version that ran, and a pinned coordinate is the only way that name can
    be true of the run that produced the numbers beside it.
    """
    cmd = ["moonx", "%s@%s" % (ANALYSER, version), "analyze", "--dir", ".",
           "--out", out_dir] + ANALYSER_FLAGS
    print("   $ " + " ".join(cmd))
    p = subprocess.run(cmd, cwd=pkg_copy, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=3600)
    if p.returncode != 0:
        print((p.stdout or "") + (p.stderr or ""))
        raise SystemExit("!! the analyser exited %d" % p.returncode)
    return p.stdout or ""


def main():
    out_path = os.path.join(VERIFY, "ANALYSER_EVIDENCE.json")
    argv = sys.argv[1:]
    if argv and argv[0] == "--resolve":
        # The re-pin procedure's first step: what does the registry say NOW?
        # The release path never reads the network -- a measurement whose
        # version can move under it is a measurement that can lie.
        print(resolve_latest(ANALYSER))
        return
    if argv and argv[0] == "--out":
        out_path = argv[1]

    rel, name = package_dir()
    src = os.path.join(ROOT, rel)
    files = mbt_files(src)
    print("== the package, derived from the tree ==")
    print("   workspace member : %s" % rel)
    print("   declared name    : %s" % name)
    print("   .mbt files       : %d" % len(files))
    digest = package_digest(src, files)
    print("   source digest    : %s" % digest)

    scratch = tempfile.mkdtemp(prefix="_analyser_evidence_")
    try:
        copy = os.path.join(scratch, "pkg")
        shutil.copytree(src, copy)
        # the copy must BE the package: digest it again, here
        if package_digest(copy, mbt_files(copy)) != digest:
            raise SystemExit("!! the copy is not the package")
        out = os.path.join(scratch, "reports")
        print()
        print("== the analyser ==")
        version = ANALYSER_VERSION
        print("   the pinned version: %s@%s (the pin is in this script)"
              % (ANALYSER, version))
        stdout = run_analyzer(copy, out, version)
        mds = glob.glob(os.path.join(out, "*.md"))
        jsls = glob.glob(os.path.join(out, "*_findings.jsonl"))
        if not mds or not jsls:
            raise SystemExit("!! the analyser wrote no report")
        rep = parse_report(mds[0])
        n, fam, sites = parse_findings(jsls[0])
        summary = glob.glob(os.path.join(out, "*_summary.json"))
        s = json.load(io.open(summary[0], encoding="utf-8")) if summary else {}

        print()
        print("== the tool's own report ==")
        for k in ("files", "functions_extracted", "cfg_functions",
                  "observed_functions", "functions_entered",
                  "functions_skipped", "steps"):
            print("   %-22s %s" % (k, rep.get(k)))
        print("   %-22s %s" % ("budget column", rep.get("budget_column")))
        print("   %-22s %s" % ("budget cell", rep.get("budget_cell")))
        print("   %-22s %s" % ("budget_spent", rep.get("budget_spent")))
        print("   findings             %d" % n)
        print("   BUDGET-EXCEEDED      %d" % len(sites))
        for x in sites:
            print("      - %s" % x)

        record = {
            "tool": ANALYSER,
            "tool_version": version,
            "tool_coordinate": "%s@%s" % (ANALYSER, version),
            "scope": "package",
            "scope_name": name,
            "scope_dir": rel.replace(os.sep, "/"),
            "package_digest": digest,
            "flags": ANALYSER_FLAGS,
            "files": int(rep["files"]),
            "functions_extracted": int(rep["functions_extracted"]),
            "cfg_functions": int(str(rep["cfg_functions"]).split()[0]),
            "functions_entered": int(rep["functions_entered"]),
            "functions_skipped": int(rep["functions_skipped"]),
            "step_budget": int(ANALYSER_FLAGS[ANALYSER_FLAGS.index(
                "--max-total-steps") + 1]),
            "budget_column": rep["budget_column"],
            "budget_cell": rep["budget_cell"],
            "budget_spent": bool(rep["budget_spent"]),
            "steps": int(rep["steps"]),
            "findings": n,
            "budget_exceeded": len(sites),
            "budget_exceeded_sites": sites,
            "families": dict(sorted(fam.items(), key=lambda kv: -kv[1])),
        }
        with io.open(out_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(record, indent=2, sort_keys=True) + "\n")
        print()
        print("wrote %s" % out_path)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    main()
