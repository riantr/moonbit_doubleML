#!/usr/bin/env python3
"""Install the PINNED MoonBit toolchain, and PROVE that it is the pinned one.

WHAT THIS EXISTS FOR
====================
The round-95 release was committed, tagged and pushed to both remotes.  The
tag, the commit and both pushes were fine; the PUBLISH failed, because the
release path installed the toolchain by resolving it AT RUN TIME:

    curl -fsSL https://cli.moonbitlang.com/install/unix.sh | bash

`latest` had moved to `moon 0.1.20261207` / core `1.0.0-rc2+ca74ebe6d`, and on
that build 5 of the tree's 1120 tests fail -- all of them on the **wasm**
target, and all of them in the expected-failure tests.  The release was
therefore tagged and pushed and never published.

ROUND 89 CONCLUDED THAT NO PIN WAS POSSIBLE.  That conclusion was MEASURED in
the wrong version space:

  * the version space that answers is the **CORE** version
    (`1.0.0-rc1+3c0520448`), not the `moon` version (`0.1.20261126`) -- the
    `moon`-version paths answer 403;
  * the `+` in the core version must be URL-ENCODED as `%2B`.  With a literal
    `+` the path does not resolve; with `%2B` it answers 200.

Measured on 2026-12-11 (the round-96 pin):

    binaries/1.0.0-rc1%2B3c0520448/moonbit-linux-x86_64.tar.gz   200  103051227
    cores/core-1.0.0-rc1%2B3c0520448.tar.gz                      200    2954196
    binaries/0.1.20261126/moonbit-linux-x86_64.tar.gz           403
    cores/core-0.1.20261126.tar.gz                              403

The round-96 archive was opened and measured: `bin/moon` and `bin/moonrun`
carried `0.1.20261126`, `ccd306a` and `2026-11-26`, the core's own `moon.mod`
carried `1.0.0-rc1+3c0520448`, and NOTHING in it carried the failing build's
strings.

THE PIN MOVED, 2026-12-31
=========================
The certified toolchain is now moon 0.1.20261218 (6ec65ea, 2026-12-18) /
core 1.0.0-rc3+59b6157b9 (`moonc` reports its own build date, 2026-12-22).
Measured on 2026-12-31:

    binaries/1.0.0-rc3%2B59b6157b9/moonbit-linux-x86_64.tar.gz  200  104375418
    cores/core-1.0.0-rc3%2B59b6157b9.tar.gz                     200    3469808

The Linux archive was opened and measured on 2026-12-31: `bin/moon` and
`bin/moonrun` carry `0.1.20261218`, `6ec65ea` and `2026-12-18`; `bin/moonc`
carries `v1.0.0-rc3` and `59b6157b9` (2026-12-22); the core's own `moon.mod`
carries `1.0.0-rc3+59b6157b9`.  `--assert` re-checks the installed toolchain
from `moon version --all` in CI, which is where the pin is enforced.

THE PIN LIVES HERE, IN ONE PLACE
================================
The house's own doctrine -- recorded in `publish.yml` -- is that a fix made
per-workflow is a fix that will be made per-workflow again: the missing
`pip install` was fixed in `check.yml` and then shipped a second time in
`publish.yml`.  So the pin is ONE constant in THIS file, and every workflow
calls this file.  A sixth workflow that wants a toolchain gets the pin, not
the chance to float it.

THE PIN IS A CONTRACT, NOT A HOPE
=================================
Installing the right thing is not the same as knowing the right thing is
installed, so this script ASSERTS it: it reads `moon version --all` after the
install and AFTER `moon update`, and it refuses to continue if the toolchain
in effect is not the pinned one.  The assertion has a control arm -- it is
exercised against the failing build's own output in
`_verify/_verify_pinned_toolchain_1650.py`, where it must FAIL.

MODES
=====
    --install     install the pinned toolchain (the CI default)
    --assert      only check the toolchain that is already installed
    --dry-run     resolve the URLs and print the plan; install nothing

`--dry-run` and `--assert` both run on a developer machine with no network
dependency for the check itself, so the release path's gate is testable
offline.

The workflows call `--install` first and `--assert` AFTER their own
`moon update` step, so the assertion covers the toolchain that is in effect
when the tests run -- and not merely the one that was downloaded.
"""

import argparse
import os
import subprocess
import sys
import urllib.error
import urllib.request

# ---------------------------------------------------------------------------
# THE PIN.  One place, four facts, and they are the facts the house measured.
# ---------------------------------------------------------------------------

# The CORE version is the version space the vendor's server answers in.
PINNED_CORE_VERSION = "1.0.0-rc3+59b6157b9"

# What `moon version --all` must print for that core.
PINNED_MOON_VERSION = "0.1.20261218"
PINNED_MOON_COMMIT = "6ec65ea"
PINNED_BUILD_DATE = "2026-12-18"

# The build the publish actually failed on.  If any of these strings shows up
# in the installed toolchain, the pin did not hold.
FORBIDDEN_STRINGS = (
    "0.1.20261207",
    "454d7df",
    "1.0.0-rc2+ca74ebe6d",
    "ca74ebe6d",
)

CLI_BASE = "https://cli.moonbitlang.com"
INSTALLER_URL = CLI_BASE + "/install/unix.sh"

# The installer turns `+` into `%2B` itself (`version=${version//+/%2B}`), so
# the ARGUMENT it receives is the raw core version.  These are the URLs the
# install therefore resolves to -- the shape this release was measured on.
TOOLCHAIN_URL = (CLI_BASE + "/binaries/" + PINNED_CORE_VERSION.replace("+", "%2B")
                 + "/moonbit-linux-x86_64.tar.gz")
CORE_URL = CLI_BASE + "/cores/core-" + PINNED_CORE_VERSION.replace("+", "%2B") + ".tar.gz"


def pinned_urls():
    """The two URLs the pinned install resolves to."""
    return [TOOLCHAIN_URL, CORE_URL]


# ---------------------------------------------------------------------------
# THE ASSERTION.  A pure function, so it can be exercised without a toolchain.
# ---------------------------------------------------------------------------

def check_version_output(text):
    """Return the list of problems in `moon version --all` output.

    An empty list means the toolchain IS the pinned one.  Every problem names
    what was expected and what was found, because a gate that fails without
    saying why is a gate nobody can act on.
    """
    problems = []
    if text is None or not text.strip():
        return ["`moon version --all` produced NO OUTPUT -- the toolchain is not installed"]

    lines = [l.strip() for l in text.split("\n") if l.strip()]
    moon_line = None
    moonc_line = None
    for line in lines:
        head = line.split(" ", 1)[0]
        if head == "moon" and moon_line is None:
            moon_line = line
        elif head == "moonc" and moonc_line is None:
            moonc_line = line

    if moon_line is None:
        problems.append("no `moon` line in `moon version --all` output")
    else:
        if PINNED_MOON_VERSION not in moon_line:
            problems.append("moon is not the pinned version: expected %s, got %r"
                            % (PINNED_MOON_VERSION, moon_line))
        if PINNED_MOON_COMMIT not in moon_line:
            problems.append("moon is not the pinned build: expected commit %s, got %r"
                            % (PINNED_MOON_COMMIT, moon_line))

    if moonc_line is None:
        problems.append("no `moonc` line in `moon version --all` output")
    elif PINNED_CORE_VERSION not in moonc_line:
        problems.append("the core is not the pinned core: expected %s, got %r"
                        % (PINNED_CORE_VERSION, moonc_line))

    for bad in FORBIDDEN_STRINGS:
        if bad in text:
            problems.append("the installed toolchain carries the FAILED build's %r -- "
                            "the pin did not hold" % (bad,))

    return problems


# ---------------------------------------------------------------------------
# THE TOOLCHAIN ON DISK
# ---------------------------------------------------------------------------

def moon_home():
    home = os.environ.get("MOON_HOME")
    if home:
        return home
    return os.path.join(os.path.expanduser("~"), ".moon")


def moon_binary():
    """The `moon` this script installed, found without relying on PATH.

    The workflows add `$HOME/.moon/bin` to `$GITHUB_PATH`, but PATH is a
    property of the STEP, not of the job, and a gate that depends on a PATH
    entry another step owns is a gate that can be skipped by accident.
    """
    home = moon_home()
    for name in ("moon", "moon.exe"):
        p = os.path.join(home, "bin", name)
        if os.path.isfile(p):
            return p
    return None


def read_version_output(moon=None):
    """Run `moon version --all` and return its output (None if it could not run)."""
    moon = moon or moon_binary()
    if not moon:
        return None
    try:
        p = subprocess.run([moon, "version", "--all"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
    except OSError as exc:
        return None
    return (p.stdout or "") + (p.stderr or "")


def fetch(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "curl/8"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def head_status(url, timeout=45):
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "curl/8"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.headers.get("Content-Length")
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except Exception as exc:  # noqa: BLE001 -- the point is to REPORT it
        return None, "%s: %s" % (type(exc).__name__, exc)


def installer_script_text(raw):
    """The vendor's installer as TEXT, ready for a text-mode pipe.

    `fetch` returns BYTES.  `subprocess.run(..., text=True)` opens a TEXT
    pipe, and its writer calls `stdin.write(input)` -- which raises
    `TypeError: write() argument must be str, not bytes` on bytes.  The
    exception surfaces in subprocess's writer thread, not in the caller, so
    the step does not fail fast: the thread dies without closing stdin and
    `bash -s` waits for a script it never receives.  Measured in round 96 on
    a probe (2026-12-16): the install step HUNG until it was killed -- on
    ubuntu-latest that is a step that hangs until the job timeout, which is a
    publish that fails a SECOND time, after the tag.

    So the decode happens HERE, where a wrong type is a wrong type.
    """
    if isinstance(raw, str):
        return raw
    return raw.decode("utf-8", errors="replace")


def install():
    """Install the pinned toolchain with the vendor's own installer.

    The installer is the vendor's own script, with the pinned CORE version as
    its argument -- it turns the `+` into `%2B` itself, which is the whole
    reason the pin resolves at all.
    """
    print("== installing the PINNED toolchain (core %s)" % PINNED_CORE_VERSION,
          flush=True)
    for url in pinned_urls():
        print("   %s" % url, flush=True)
    script = installer_script_text(fetch(INSTALLER_URL))
    proc = subprocess.run(["bash", "-s", "--", PINNED_CORE_VERSION],
                          input=script, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout or "")
        sys.stderr.write(proc.stderr or "")
        raise SystemExit("!! the pinned install failed (exit %d)" % proc.returncode)
    print(proc.stdout.strip(), flush=True)


def assert_installed():
    """The gate.  Returns 0 when the installed toolchain IS the pinned one."""
    out = read_version_output()
    if out is not None:
        print(out.strip(), flush=True)
    problems = check_version_output(out)
    if problems:
        sys.stderr.write("!! the installed toolchain is NOT the pinned one:\n")
        for p in problems:
            sys.stderr.write("   - %s\n" % p)
        sys.stderr.write("   the pinned core is %s\n" % PINNED_CORE_VERSION)
        sys.stderr.write("   the pinned toolchain is %s (%s)\n"
                         % (TOOLCHAIN_URL, PINNED_MOON_VERSION))
        sys.stderr.write("   the pinned core is %s\n" % CORE_URL)
        return 1
    print("== PASS -- the toolchain is the pinned one: moon %s (%s), core %s"
          % (PINNED_MOON_VERSION, PINNED_MOON_COMMIT, PINNED_CORE_VERSION), flush=True)
    return 0


def dry_run():
    """Print the plan and check that the pinned URLs still answer.

    No install, no toolchain needed: this is the mode that runs on a
    developer machine.
    """
    print("installer      : %s" % INSTALLER_URL)
    print("pinned core    : %s" % PINNED_CORE_VERSION)
    print("pinned moon    : %s (%s, %s)"
          % (PINNED_MOON_VERSION, PINNED_MOON_COMMIT, PINNED_BUILD_DATE))
    ok = True
    for url in pinned_urls():
        status, length = head_status(url)
        print("  %-6s %-10s %s" % (status, length, url))
        if status != 200:
            ok = False
    print("VERDICT:", "PASS" if ok else "FAIL -- a pinned URL does not answer 200")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--install", action="store_true",
                    help="install the pinned toolchain (the default)")
    ap.add_argument("--assert", dest="assert_only", action="store_true",
                    help="only check the toolchain that is already installed")
    ap.add_argument("--dry-run", action="store_true",
                    help="resolve the URLs and print the plan; install nothing")
    args = ap.parse_args(argv)

    if args.dry_run:
        return dry_run()
    if args.assert_only:
        return assert_installed()

    install()
    return 0


if __name__ == "__main__":
    sys.exit(main())
