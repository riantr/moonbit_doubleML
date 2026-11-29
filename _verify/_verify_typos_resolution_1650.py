#!/usr/bin/env python3
"""Gate: the typos resolution must BITE, and must not fake a PASS.

THE DEFECT THIS EXISTS FOR
==========================
`_verify/_selfcheck.py` hard-coded the typos binary at
`%TEMP%\\typos1190\\typos.exe`.  That directory stopped existing, so the
check could only ever be RED, and the name it printed -- "typos 1.19.0 clean"
-- reads as "the tree has a spelling error" when the truth is "the tool is
not where I looked".

Two DIFFERENT defects hide behind that one line, and this gate proves that
neither can come back:

  ARM 1 (the resolution must BITE)
      A tree that really does contain a typo must be REPORTED, with the file
      NAMED.  A resolver that silently finds nothing is worse than the false
      red: it turns "the tree is dirty" into "the tree is clean".

  ARM 2 (a missing tool must not fake a PASS)
      With no binary available, the resolution must say ABSENT.  It must not
      report a clean tree, and it must not report a typo -- there is no
      evidence for either.

  ARM 3 (the SCOPE must bite)
      A typo in a TRACKED file must be reported by the committed-tree
      measure, with the file named.  A scope that silently measures nothing
      is the same defect as a resolver that finds nothing.

  ARM 4 (an UNTRACKED file must not fake a RED)
      A typo in a file git does not track must NOT turn the verdict red.  The
      house's rule is that CI sees only the committed tree, so a verdict
      about the working directory's scratch files is a verdict about nothing
      -- and a red that means "your scratch file has a typo" is a false red
      in the same shape as the one this gate was written for.

WHY THE ARMS RUN AGAINST A COPY
================================
The arms never touch the repository.  A typo is written into a TEMP directory,
the pinned typos is pointed at it, and the finding is required to name that
file.  The tree under test is a copy, so a failure cannot leave a typo behind.
The scope arms use a TEMP GIT REPOSITORY with a real commit, because the
scope rule is a property of what git tracks -- it cannot be proved without
git.

WHAT IS EXEMPT, AND WHY
=======================
The pinned build is v1.19.0 -- the version the publish workflow pins.  A
directory that holds a DIFFERENT typos build is not accepted: the local build
carries a much newer dictionary, so "the local typos is clean" is not evidence
about what CI saw.  The resolver reads the binary's own `--version` and
refuses anything that is not the pinned one.

Run: python _verify/_verify_typos_resolution_1650.py
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERIFY = os.path.join(ROOT, "_verify")

spec = importlib.util.spec_from_file_location(
    "_typos_resolve", os.path.join(VERIFY, "_typos_resolve_1650.py"))
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)

FAILS = []
N = 0

# The typo the arm writes: a misspelling of "receive" that the pinned
# dictionary does not carry.  It is spelled in TWO PIECES on purpose, and the
# reason is the house's own gate: this file is TRACKED, and the pinned
# spell check reads every tracked file -- so a gate that spelled the word it
# plants would be flagged for the very thing it is testing.  (The house's
# rule is the same one its `_typos.toml` states: a file that CAN carry the
# word correctly is a file that should; only an artefact that must stay
# verbatim is excluded.)
TYPO = "reci" + "eve"


def check(label, ok, detail=""):
    global N
    N += 1
    print("  %-4s %-62s %s" % ("ok" if ok else "FAIL", label, detail))
    if not ok:
        FAILS.append(label)
    return ok


print("== the pinned typos ==")
state, exe, version = R.resolve(allow_fetch=True)
print("   state  : %s" % state)
print("   binary : %s" % exe)
print("   version: %s" % version)

if state != "found":
    # The arms below need the binary.  A resolver that cannot find it is not
    # broken -- the tool is simply unavailable here -- but the arms cannot be
    # proved, and an unproved arm is not an arm.
    print()
    print("!! the pinned typos is not available on this host -- the arms cannot")
    print("!! be proved here.  This is NOT a pass: the check is PENDING.")
    print()
    print("PENDING: the typos resolution arms -- the pinned typos is absent")
    sys.exit(2)

check("the resolved binary is the PINNED version", version == "1.19.0",
      "version=%s" % version)

print()
print("== ARM 1: the resolution must BITE -- a real typo must be reported ==")
scratch = tempfile.mkdtemp(prefix="_typos_arm_")
try:
    # a tree with one planted typo
    planted = os.path.join(scratch, "tree")
    os.makedirs(planted)
    with open(os.path.join(planted, "planted.txt"), "w", encoding="utf-8") as fh:
        fh.write("the quick brown fox jumps over the lazy dog\n")
        fh.write("we %s the package\n" % TYPO)
    rc, out = R.run(exe, planted)
    f = R.findings(out)
    check("the planted typo is REPORTED",
          rc != 0 and f, "exit=%d findings=%s" % (rc, f))
    check("the finding NAMES the planted file",
          any("planted.txt" in x for x in f), "findings=%s" % f)
    check("the exit code is non-zero on a dirty tree", rc != 0, "exit=%d" % rc)

    # and the SAME tree without the typo must be clean -- so the arm is not
    # merely detecting "a file exists"
    clean = os.path.join(scratch, "clean")
    os.makedirs(clean)
    with open(os.path.join(clean, "clean.txt"), "w", encoding="utf-8") as fh:
        fh.write("the quick brown fox jumps over the lazy dog\n")
        fh.write("we receive the package\n")
    rc2, out2 = R.run(exe, clean)
    f2 = R.findings(out2)
    check("the SAME tree without the typo is clean",
          rc2 == 0 and not f2, "exit=%d findings=%s" % (rc2, f2))
finally:
    shutil.rmtree(scratch, ignore_errors=True)

print()
print("== ARM 2: a missing tool must not fake a PASS ==")
# The resolver is asked for a binary in a temp dir that holds none, with
# fetching switched off -- so the ONLY possible answer is "absent".
empty = tempfile.mkdtemp(prefix="_typos_empty_")
try:
    real_tmp = tempfile.tempdir
    tempfile.tempdir = empty
    try:
        st, ex, ver = R.resolve(allow_fetch=False)
    finally:
        tempfile.tempdir = real_tmp
    check("with no binary and no fetch, the state is ABSENT", st == "absent",
          "state=%s" % st)
    check("ABSENT does not report a binary", ex is None, "exe=%r" % ex)
    check("ABSENT does not report a version", ver is None, "version=%r" % ver)
finally:
    shutil.rmtree(empty, ignore_errors=True)

print()
print("== ARM 3: the COMMITTED-TREE measure must BITE ==")
# Resolving the binary is only half of the rule: the tree it is pointed at
# decides what the verdict MEANS.  The house's rule is that CI sees only the
# committed tree, so the measure is the exported tree -- and a typo in a
# TRACKED file must still be reported, or the measure measures nothing.
repo = tempfile.mkdtemp(prefix="_typos_repo_")
try:
    def git(*args):
        return subprocess.run(["git", "-C", repo] + list(args),
                              capture_output=True, text=True,
                              encoding="utf-8", errors="replace")

    git("init", "-q")
    with open(os.path.join(repo, "tracked.txt"), "w", encoding="utf-8") as fh:
        fh.write("we %s the package\n" % TYPO)
    git("add", "tracked.txt")
    c = git("-c", "user.email=house@example.invalid", "-c", "user.name=house",
            "-c", "commit.gpgsign=false", "commit", "-q", "-m", "base")
    if c.returncode != 0:
        raise SystemExit("!! the temp repo could not be committed: %s" % c.stderr)

    tree, note = R.committed_tree(repo=repo)
    try:
        check("the committed tree carries the TRACKED file",
              os.path.exists(os.path.join(tree, "tracked.txt")), note)
        rc, out = R.run(exe, tree)
        f = R.findings(out)
        check("a typo in a TRACKED file is REPORTED by the committed-tree measure",
              rc != 0 and f, "exit=%d findings=%s" % (rc, f))
        check("the finding NAMES the tracked file",
              any("tracked.txt" in x for x in f), "findings=%s" % f)
    finally:
        shutil.rmtree(os.path.dirname(tree), ignore_errors=True)
finally:
    shutil.rmtree(repo, ignore_errors=True)

print()
print("== ARM 4: an UNTRACKED file must NOT fake a RED ==")
# The same shape, one file over: the typo sits in a file git does not track.
# The export must not carry it, and the verdict must stay clean -- a red that
# means "your scratch file has a typo" is a false red in the same shape as
# the one this gate was written for.
repo = tempfile.mkdtemp(prefix="_typos_repo_")
try:
    def git(*args):
        return subprocess.run(["git", "-C", repo] + list(args),
                              capture_output=True, text=True,
                              encoding="utf-8", errors="replace")

    git("init", "-q")
    with open(os.path.join(repo, "tracked.txt"), "w", encoding="utf-8") as fh:
        fh.write("we receive the package\n")
    git("add", "tracked.txt")
    c = git("-c", "user.email=house@example.invalid", "-c", "user.name=house",
            "-c", "commit.gpgsign=false", "commit", "-q", "-m", "base")
    if c.returncode != 0:
        raise SystemExit("!! the temp repo could not be committed: %s" % c.stderr)
    with open(os.path.join(repo, "untracked.txt"), "w", encoding="utf-8") as fh:
        fh.write("we %s the package\n" % TYPO)

    tree, note = R.committed_tree(repo=repo)
    try:
        check("the UNTRACKED file is NOT in the committed tree",
              not os.path.exists(os.path.join(tree, "untracked.txt")), note)
        rc, out = R.run(exe, tree)
        f = R.findings(out)
        check("an UNTRACKED file's typo does NOT turn the verdict red",
              rc == 0 and not f, "exit=%d findings=%s" % (rc, f))
    finally:
        shutil.rmtree(os.path.dirname(tree), ignore_errors=True)
finally:
    shutil.rmtree(repo, ignore_errors=True)

print()
print("== the resolver refuses a binary that is not the pinned one ==")
# A directory named `typos_pinned_*` holding something else must not be
# accepted: the local typos build carries a much newer dictionary, so
# accepting it would make "clean" mean "clean under a dictionary CI never
# used".
fake = tempfile.mkdtemp(prefix="typos_pinned_")
try:
    os.makedirs(os.path.join(fake, "bin"))
    with open(os.path.join(fake, "bin", "typos.exe"), "w", encoding="utf-8") as fh:
        fh.write("not a program\n")
    check("a fake binary is NOT accepted as the pinned typos",
          R.version_of(os.path.join(fake, "bin", "typos.exe")) is None,
          "version_of -> %r" % R.version_of(os.path.join(fake, "bin", "typos.exe")))
finally:
    shutil.rmtree(fake, ignore_errors=True)

print()
print("=" * 74)
print("%d checks, %d failed" % (N, len(FAILS)))
for f in FAILS:
    print("  FAIL %s" % f)
print("VERDICT: %s" % ("PASS" if not FAILS else "FAIL"))
sys.exit(1 if FAILS else 0)
