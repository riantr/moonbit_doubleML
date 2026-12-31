#!/usr/bin/env python3
"""Round 96 verifier: the release path's toolchain is PINNED, and the pin is a
contract that can be checked, not a hope that can be forgotten.

WHAT THIS EXISTS FOR
====================
Round 95 shipped `v0.164.72`.  The commit, the tag and both pushes were right;
the PUBLISH was not.  The release path installed the toolchain by resolving it
AT RUN TIME::

    curl -fsSL https://cli.moonbitlang.com/install/unix.sh | bash

`latest` had moved to `moon 0.1.20261207` / core `1.0.0-rc2+ca74ebe6d`, and on
that build 5 of the tree's 1120 tests fail -- every one of them on the **wasm**
target, every one of them in the expected-failure tests.  The release was
tagged, pushed and never published; the registry's newest stayed at 0.164.71.

Round 89 had already concluded that no pin was possible ("every VERSIONED path
answers 403, so there is no version to pin the workflows to").  That was
MEASURED in the wrong version space: the space that answers is the **CORE**
version, and its `+` has to be URL-ENCODED as `%2B`.  Measured on 2026-12-11::

    binaries/1.0.0-rc1%2B3c0520448/moonbit-linux-x86_64.tar.gz   200  103051227
    cores/core-1.0.0-rc1%2B3c0520448.tar.gz                      200    2954196
    binaries/0.1.20261126/moonbit-linux-x86_64.tar.gz           403
    cores/core-0.1.20261126.tar.gz                              403

So the pin exists, and this repository now uses it.

RE-PINNED, 2026-12-31: the certified toolchain moved to moon 0.1.20261218
(6ec65ea, 2026-12-18) / core 1.0.0-rc3+59b6157b9 (moonc 2026-12-22).  The
URLs the new pin resolves to answer 200.  The rc1 table above is the round-96
record and is not rewritten.

THE CHECKS
==========
P1  the shared installer is TRACKED -- a pin in an untracked file is a pin no
    clone has.
P2  the pin in that file IS the certified toolchain: moon 0.1.20261218
    (6ec65ea, 2026-12-18) and core 1.0.0-rc3+59b6157b9.
P3  the URLs the pin resolves to are URL-ENCODED (`%2B`), because a literal
    `+` does not resolve.
P4  THE ASSERTION BITES.  The failing build's own `moon version --all` output
    must be REJECTED, and the certified one must be ACCEPTED.  A gate that
    cannot go red protects nothing, so the control arm is the check.
P5  NO TRACKED WORKFLOW FLOATS THE TOOLCHAIN.  Every call to the vendor's
    installer must carry a version.
P6  the release path installs through the SHARED script -- check.yml,
    publish.yml and copilot-setup-steps.yml carry no installer URL at all, so
    the pin cannot be applied to one of them and forgotten in the other two.
P7  the nightly canary runs the TEST SUITE, not only `moon check`.  The drift
    that broke the release was invisible to a canary that only compiles: it
    lives in the tests, and on the native target those tests are UNSUPPORTED.
P8  THE INSTALLER HANDS THE TEXT PIPE TEXT, NOT BYTES.  `fetch` returns bytes,
    and `subprocess.run(..., text=True)` writes with `str`: bytes raise
    `TypeError` in subprocess's WRITER THREAD and `bash -s` waits forever for
    a script it never receives.  `install()` must pass a str; control arm: a
    text stream rejects bytes.
"""

import importlib.util
import io
import os
import re
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

INSTALLER_REL = ".github/scripts/install_moonbit_pinned.py"
WORKFLOWS_REL = ".github/workflows"

CERTIFIED_MOON_VERSION = "0.1.20261218"
CERTIFIED_MOON_COMMIT = "6ec65ea"
CERTIFIED_BUILD_DATE = "2026-12-18"
CERTIFIED_CORE_VERSION = "1.0.0-rc3+59b6157b9"

# The build the publish failed on.
FAILED_MOON_VERSION = "0.1.20261207"
FAILED_CORE_VERSION = "1.0.0-rc2+ca74ebe6d"

# `moon version --all` as the failing build printed it, taken from the CI log
# of the v0.164.72 publish run (48382495462).
FAILED_VERSION_OUTPUT = (
    "moon 0.1.20261207 (454d7df 2026-12-07) /home/runner/.moon/bin/moon\n"
    "moonc v1.0.0-rc2+ca74ebe6d (2026-12-04) /home/runner/.moon/bin/moonc\n"
    "moonrun 0.1.20261207 (454d7df 2026-12-07) /home/runner/.moon/bin/moonrun\n"
)

# `moon version --all` as the certified build prints it.
CERTIFIED_VERSION_OUTPUT = (
    "moon 0.1.20261218 (6ec65ea 2026-12-18) /home/runner/.moon/bin/moon\n"
    "moonc v1.0.0-rc3+59b6157b9 (2026-12-22) /home/runner/.moon/bin/moonc\n"
    "moonrun 0.1.20261218 (6ec65ea 2026-12-18) /home/runner/.moon/bin/moonrun\n"
)

failures = []
notes = []


def fail(msg):
    failures.append(msg)
    print("FAIL:", msg)


def ok(msg):
    notes.append(msg)
    print("ok  :", msg)


def tracked_files(path_prefix):
    try:
        out = subprocess.run(["git", "ls-files", path_prefix], cwd=ROOT,
                             capture_output=True, text=True,
                             encoding="utf-8", errors="replace").stdout
    except Exception as exc:  # noqa: BLE001
        fail("could not read `git ls-files %s`: %s" % (path_prefix, exc))
        return set()
    return set(out.split())


# --- P1: the shared installer is tracked -------------------------------------
tracked = tracked_files(INSTALLER_REL)
if INSTALLER_REL in tracked:
    ok("the shared installer is TRACKED: %s" % INSTALLER_REL)
else:
    fail("the shared installer is not tracked: %s -- a pin in an untracked "
         "file is a pin no clone has" % INSTALLER_REL)

installer_path = os.path.join(ROOT, INSTALLER_REL)
if not os.path.isfile(installer_path):
    fail("the shared installer does not exist: %s" % INSTALLER_REL)
    print("VERDICT: FAIL -- %d problem(s)" % len(failures))
    sys.exit(1)

# --- load the script and read its pin (not its text) -------------------------
spec = importlib.util.spec_from_file_location("_install_moonbit_pinned",
                                              installer_path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

# --- P2: the pin IS the certified toolchain ----------------------------------
pin_moon = getattr(mod, "PINNED_MOON_VERSION", None)
pin_commit = getattr(mod, "PINNED_MOON_COMMIT", None)
pin_date = getattr(mod, "PINNED_BUILD_DATE", None)
pin_core = getattr(mod, "PINNED_CORE_VERSION", None)

if pin_moon == CERTIFIED_MOON_VERSION:
    ok("the pin names the certified moon: %s" % pin_moon)
else:
    fail("the pin names moon %r, not the certified %r"
         % (pin_moon, CERTIFIED_MOON_VERSION))

if pin_commit == CERTIFIED_MOON_COMMIT:
    ok("the pin names the certified moon commit: %s" % pin_commit)
else:
    fail("the pin names commit %r, not the certified %r"
         % (pin_commit, CERTIFIED_MOON_COMMIT))

if pin_date == CERTIFIED_BUILD_DATE:
    ok("the pin names the certified build date: %s" % pin_date)
else:
    fail("the pin names the build date %r, not the certified %r"
         % (pin_date, CERTIFIED_BUILD_DATE))

if pin_core == CERTIFIED_CORE_VERSION:
    ok("the pin names the certified core: %s" % pin_core)
else:
    fail("the pin names core %r, not the certified %r"
         % (pin_core, CERTIFIED_CORE_VERSION))

# The failing build must be in the forbidden set, or the assertion would not
# notice a toolchain that drifted back to the build that broke the publish.
forbidden = tuple(getattr(mod, "FORBIDDEN_STRINGS", ()))
if FAILED_MOON_VERSION in forbidden and FAILED_CORE_VERSION in forbidden:
    ok("the failing build is in the forbidden set: %s / %s"
       % (FAILED_MOON_VERSION, FAILED_CORE_VERSION))
else:
    fail("the forbidden set does not name the failing build (%r / %r): %r"
         % (FAILED_MOON_VERSION, FAILED_CORE_VERSION, forbidden))

# --- P3: the URLs are URL-ENCODED -------------------------------------------
urls = mod.pinned_urls()
for url in urls:
    if "%2B" in url:
        ok("the pinned URL is URL-ENCODED: %s" % url)
    else:
        fail("the pinned URL is not URL-ENCODED -- a literal '+' does not "
             "resolve: %s" % url)
    if re.search(r"[0-9A-Za-z]\+[0-9A-Za-z]", url):
        fail("the pinned URL carries a bare '+': %s" % url)
    if CERTIFIED_CORE_VERSION.replace("+", "%2B") not in url:
        fail("the pinned URL does not carry the certified core version: %s" % url)

# --- P4: the assertion BITES --------------------------------------------------
problems = mod.check_version_output(FAILED_VERSION_OUTPUT)
if problems:
    ok("the assertion REJECTS the failing build (%d problem(s)) -- the first "
       "is: %s" % (len(problems), problems[0]))
else:
    fail("the assertion ACCEPTS the failing build's own version output -- it "
         "cannot fail, so it protects nothing")

problems = mod.check_version_output(CERTIFIED_VERSION_OUTPUT)
if not problems:
    ok("the assertion ACCEPTS the certified build")
else:
    fail("the assertion REJECTS the certified build: %s" % "; ".join(problems))

problems = mod.check_version_output("")
if problems:
    ok("the assertion rejects EMPTY output (%d problem(s)) -- 'no output' is "
       "not 'the right toolchain'" % len(problems))
else:
    fail("the assertion accepts empty output -- a toolchain that is not "
         "installed would pass the pin")

# --- P5 + P6: no workflow floats the toolchain -------------------------------
wf_dir = os.path.join(ROOT, WORKFLOWS_REL)
workflow_files = sorted(f for f in os.listdir(wf_dir)
                        if f.endswith((".yml", ".yaml")))
RELEASE_PATH = ("check.yml", "publish.yml", "copilot-setup-steps.yml")

for fname in workflow_files:
    path = os.path.join(wf_dir, fname)
    text = io.open(path, encoding="utf-8").read()
    for i, line in enumerate(text.split("\n"), 1):
        if "install/unix.sh" not in line:
            continue
        if fname in RELEASE_PATH:
            fail("%s:%d still calls the vendor's installer directly -- the "
                 "release path installs through %s"
                 % (fname, i, INSTALLER_REL))
            continue
        # A version-pinned call: `bash -s <version>`.
        m = re.search(r"bash\s+-s\s+(\S+)", line)
        if not m or not m.group(1).strip():
            fail("%s:%d installs the toolchain WITHOUT a version -- a "
                 "floating toolchain is what broke the v0.164.72 publish"
                 % (fname, i))
        else:
            ok("%s:%d pins its toolchain to %r" % (fname, i, m.group(1)))

for fname in RELEASE_PATH:
    path = os.path.join(wf_dir, fname)
    if not os.path.isfile(path):
        fail("the release path is missing a workflow: %s" % fname)
        continue
    text = io.open(path, encoding="utf-8").read()
    if "install_moonbit_pinned.py" in text:
        ok("%s installs through the shared script" % fname)
    else:
        fail("%s does not install through the shared script -- the pin has to "
             "live in ONE place" % fname)

# --- P7: the canary runs the TESTS, not only the compile ---------------------
nightly_path = os.path.join(wf_dir, "nightly.yml")
if os.path.isfile(nightly_path):
    ntext = io.open(nightly_path, encoding="utf-8").read()
    if re.search(r"moon\s+test\b", ntext):
        ok("the nightly canary runs the test suite -- a canary that only "
           "compiles cannot see a drift that lives in the tests")
    else:
        fail("the nightly canary does not run the test suite -- the drift "
             "that broke the v0.164.72 publish was invisible to a canary "
             "that only runs `moon check`")
else:
    fail("the nightly canary workflow is missing")

# --- P8: the installer hands a TEXT pipe TEXT, not bytes ---------------------
# `fetch` returns BYTES, and `install()` passes the script to
# `subprocess.run(..., text=True)`.  A text pipe writes with `str` only: bytes
# raise `TypeError: write() argument must be str, not bytes` in subprocess's
# WRITER THREAD, so the caller sees no exception -- the thread dies without
# closing stdin and `bash -s` waits forever for a script it never receives.
# Measured on a probe in round 96 (2026-12-16): the install step HUNG until it
# was killed.  On ubuntu-latest that is a step that hangs until the job
# timeout -- a publish that fails AFTER the tag has been pushed.
#
# The check is BEHAVIOURAL: `install()` is called with `fetch` returning BYTES
# (what the real `fetch` returns) and a `subprocess.run` that RECORDS what it
# was handed.  The input must be a `str`.


def _text_pipe_accepts(kw):
    """The contract: text mode, and the input is a str."""
    return kw.get("text") is True and isinstance(kw.get("input"), str)


decoder = getattr(mod, "installer_script_text", None)
if decoder is None:
    fail("the installer has no `installer_script_text` -- `fetch` returns "
         "bytes, and bytes down a text pipe kill the writer thread")
else:
    _sample = b"#!/bin/sh\necho ok\n"
    try:
        _decoded = decoder(_sample)
    except Exception as exc:  # noqa: BLE001 -- the point is to REPORT it
        _decoded = None
        fail("installer_script_text raised %s: %s" % (type(exc).__name__, exc))
    if isinstance(_decoded, str) and _decoded == _sample.decode("utf-8"):
        ok("installer_script_text decodes the fetched BYTES to a str")
    elif _decoded is not None:
        fail("installer_script_text returned a %s, not the script text"
             % type(_decoded).__name__)

_seen = {}


class _FakeDone(object):
    returncode = 0
    stdout = "installed\n"
    stderr = ""


def _fake_run(argv, **kw):
    _seen["argv"] = list(argv)
    _seen["kw"] = dict(kw)
    return _FakeDone()


_real_fetch = mod.fetch
_real_subprocess = mod.subprocess


class _FakeSubprocess(object):
    run = staticmethod(_fake_run)


mod.fetch = lambda url, timeout=60: b"#!/bin/sh\necho ok\n"
mod.subprocess = _FakeSubprocess
_saved_stdout = sys.stdout
try:
    sys.stdout = io.StringIO()
    mod.install()
finally:
    sys.stdout = _saved_stdout
    mod.fetch = _real_fetch
    mod.subprocess = _real_subprocess

_kw = _seen.get("kw", {})
if not _seen:
    fail("install() never called subprocess.run -- the probe measured nothing")
elif _text_pipe_accepts(_kw):
    ok("install() hands `bash -s -- <core>` a str through a TEXT pipe "
       "(input is %s)" % type(_kw.get("input")).__name__)
else:
    fail("install() hands subprocess.run `input` of type %s with text=%r -- "
         "a text pipe writes with str only; bytes raise TypeError in the "
         "writer thread and `bash -s` then waits forever"
         % (type(_kw.get("input")).__name__, _kw.get("text")))

if _seen.get("argv") == ["bash", "-s", "--", CERTIFIED_CORE_VERSION]:
    ok("install() passes the CORE version as the one argument after `--`: %s"
       % CERTIFIED_CORE_VERSION)
else:
    fail("install() calls bash with %r -- expected ['bash', '-s', '--', %r]"
         % (_seen.get("argv"), CERTIFIED_CORE_VERSION))

# Control arm: the rule must BITE.  A text stream really does reject bytes --
# proved on the SAME operation subprocess's writer performs.
try:
    io.StringIO().write(b"x")
    _text_rejects_bytes = False
except TypeError:
    _text_rejects_bytes = True
if _text_rejects_bytes and not _text_pipe_accepts({"text": True, "input": b"x"}):
    ok("control arm: a text stream REJECTS bytes (TypeError) and the contract "
       "rejects a bytes input -- the check above is not decorative")
else:
    fail("control arm did not bite: a text stream accepted bytes")

print()
print("checks: %d ok, %d failed" % (len(notes), len(failures)))
for f in failures:
    print("  FAIL:", f)
if failures:
    print("VERDICT: FAIL -- the toolchain pin is not what it claims to be")
    sys.exit(1)
print("VERDICT: PASS -- the release path's toolchain is pinned, and the pin "
      "is a checked contract")
sys.exit(0)
