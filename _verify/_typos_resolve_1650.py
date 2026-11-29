#!/usr/bin/env python3
"""Resolve the PINNED `typos` binary -- the one CI runs.

WHY THIS EXISTS
===============
`_verify/_selfcheck.py` hard-coded the typos binary at

    %TEMP%\\typos1190\\typos.exe

That directory stopped existing, so the check could only ever be RED, and it
said `typos 1.19.0 clean` -- which reads as "the tree has a spelling error"
when the truth is "the tool is not where I looked".

The house already knows how to get the right binary, and does it TWO ways:

  * `_verify/_typos_pinned_1680.py` downloads the pinned build (v1.19.0) into
    a `typos_pinned_*` temp dir and runs it over the working tree;
  * `_r37_typos_tree_1650.py` globs `typos_pinned_*` for the same binary and
    runs it over the COMMITTED tree.

So the resolution rule is: glob the pinned dirs, take the newest, and -- if
there is none -- ask the fetcher for one.

THE RULE THIS FILE ENCODES
==========================
**A missing tool is not a verdict about the tree.** The resolver returns an
explicit `absent` state, and the caller reports that as "the tool is absent",
never as "the tree is clean" and never as "the tree has a typo". A check that
reports "clean" when it ran nothing is worse than the false red it replaces.

THE SCOPE RULE, WHICH IS A DIFFERENT RULE
=========================================
Resolving the binary is only half of it.  The tree the binary is pointed at
decides what the verdict MEANS, and the house already knows the answer twice
over:

  * `_r37_typos_tree_1650.py`: "`typos` in CI runs in a clean checkout, so CI
    sees ONLY the committed tree.  Running it in the working directory sees
    1500+ untracked scratch files, and the exit code then says nothing about
    what CI will see."
  * the QA loop's own check: "Naming a file bypasses `extend-exclude`" --
    so a run that names its paths reports findings the real gate never
    reports, and the named-file run exits 2 where the bare gate exits 0.

So the pinned typos is run BARE, with no path arguments, over the COMMITTED
tree, exported with `git archive HEAD`.  Not the working tree (thousands of
untracked scratch files, and a verdict about nothing), and not a named file
list (which bypasses `_typos.toml`'s `extend-exclude`).

The CI-pinned version is v1.19.0 -- the same version the publish workflow
pins -- because the local build's dictionary is much newer, so "local typos is
clean" is not evidence about what CI saw.

Run: python _verify/_typos_resolve_1650.py [--fetch]
"""
import glob
import io
import os
import re
import subprocess
import sys
import tarfile
import tempfile

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VER = "v1.19.0"


def pinned_dirs():
    """The `typos_pinned_*` temp dirs, newest first."""
    pat = os.path.join(tempfile.gettempdir(), "typos_pinned_*")
    dirs = [d for d in glob.glob(pat) if os.path.isdir(d)]
    dirs.sort(key=lambda d: os.path.getmtime(d), reverse=True)
    return dirs


def find_pinned():
    """The pinned typos.exe, or None.

    The binary is found by the glob the house's own scripts use, and the
    version is READ from the binary -- never assumed.  A directory that holds
    some other tool must not be reported as the pinned typos.
    """
    for d in pinned_dirs():
        for exe in sorted(glob.glob(os.path.join(d, "**", "typos.exe"), recursive=True)):
            if version_of(exe):
                return exe
    return None


def version_of(exe):
    """The binary's own `--version`, or None if it is not the pinned typos."""
    try:
        p = subprocess.run([exe, "--version"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
    except Exception:  # noqa: BLE001
        return None
    out = ((p.stdout or "") + (p.stderr or "")).strip()
    m = re.search(r"typos-cli\s+(\d+\.\d+\.\d+)", out)
    return m.group(1) if m else None


def fetch():
    """Ask the house's fetcher for the pinned build. Returns the exe or None."""
    fetcher = os.path.join(REPO, "_verify", "_typos_pinned_1680.py")
    if not os.path.isfile(fetcher):
        return None
    print("   the pinned typos is not cached -- running %s"
          % os.path.basename(fetcher))
    try:
        subprocess.run([sys.executable, fetcher], cwd=REPO, capture_output=True,
                       text=True, encoding="utf-8", errors="replace",
                       timeout=900)
    except Exception as exc:  # noqa: BLE001
        print("   the fetcher failed: %s" % exc)
        return None
    return find_pinned()


def committed_tree(repo=None):
    """(path, note) -- the COMMITTED tree, exported to a temp directory.

    `git archive HEAD` is the house's own recipe (`_r37_typos_tree_1650.py`):
    CI runs in a clean checkout, so CI sees ONLY the committed tree, and a
    verdict taken over the working directory is a verdict about thousands of
    untracked scratch files rather than about the release.

    The export is a COPY: the repository is not touched, and the typos is run
    inside the copy.
    """
    src = repo or REPO
    tmp = tempfile.mkdtemp(prefix="typos_committed_")
    tree = os.path.join(tmp, "tree")
    os.makedirs(tree, exist_ok=True)
    r = subprocess.run(["git", "-C", src, "archive", "--format=tar", "HEAD"],
                       capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("git archive failed: %s"
                           % r.stderr.decode("utf-8", "replace"))
    tarpath = os.path.join(tmp, "tree.tar")
    with io.open(tarpath, "wb") as fh:
        fh.write(r.stdout)
    with tarfile.open(tarpath) as tf:
        names = tf.getnames()
        try:
            tf.extractall(tree, filter="data")
        except TypeError:            # Python < 3.12 has no extraction filter
            tf.extractall(tree)
    os.remove(tarpath)
    return tree, "the committed tree (git archive HEAD, %d entries)" % len(names)


def resolve(allow_fetch=True):
    """(state, exe, version).

    state is one of:
      "found"   -- the pinned binary is here; exe and version are set;
      "absent"  -- it is not, and fetching did not help.
    """
    exe = find_pinned()
    if exe:
        return "found", exe, version_of(exe)
    if allow_fetch:
        exe = fetch()
        if exe:
            return "found", exe, version_of(exe)
    return "absent", None, None


def run(exe, cwd):
    """(exit code, output) of the pinned typos over `cwd`.

    BARE, with no path arguments -- naming a path bypasses `_typos.toml`'s
    `extend-exclude`, and a named-path run reports findings the real gate
    never reports (the house's own rule, from the QA loop's check).
    """
    p = subprocess.run([exe], cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=1800)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def findings(output):
    """The files the typos flagged, in the tool's own output format."""
    where = re.findall(r"^error:[^\n]*\n\s*-->\s*([^\n]+)", output, re.M)
    return sorted({w.strip().split(":")[0].replace("\\", "/").lstrip("./")
                   for w in where})


def main():
    allow_fetch = "--fetch" in sys.argv
    state, exe, version = resolve(allow_fetch=allow_fetch)
    if state != "found":
        print("the pinned typos (%s) is ABSENT -- no cached copy and %s"
              % (VER, "the fetch failed" if allow_fetch else "--fetch was not asked for"))
        return 3
    print("the pinned typos: %s" % exe)
    print("   version: %s" % version)
    tree, note = committed_tree()
    print("   scope: %s" % note)
    rc, out = run(exe, tree)
    print("   exit: %d" % rc)
    f = findings(out)
    print("   files with findings: %d %s" % (len(f), f))
    return 0 if (rc == 0 and not f) else 1


if __name__ == "__main__":
    sys.exit(main())
