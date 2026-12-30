# Installation

## As a MoonBit library dependency

`riantr/moonbit_doubleML` is published to [mooncakes.io](https://mooncakes.io).

In your project's `moon.mod`:

```toml
import {
  "riantr/moonbit_doubleML@0.164.74",
}
```

Or via the CLI:

```console
$ moon add riantr/moonbit_doubleML
```

`moon add` always resolves the newest published version; the
pinned form above tracks the current release.

## From source (gitee / github)

```console
$ git clone https://gitee.com/ren-yongxiang/moonbit_doubleml.git
$ cd moonbit_doubleml
$ moon test --target native
```

The repo's three platforms (gitee, github, mooncakes.io) carry the
same commit graph — pick whichever has the lowest latency to your
machine.

## Toolchain requirements

- A toolchain whose stdlib core carries `moonbitlang/core/async` —
  measured working on `moon 0.1.20261218` (`moonc 1.0.0-rc3+59b6157b9`).
  The HTTP service builds on `moonbitlang/core/async`, which ships in the
  stdlib core (`moonbitlang/core@0.1.20261223+59b6157b9`); an older
  toolchain cannot resolve that import at all. CI installs the `latest`
  channel build.
- Any backend in `native / wasm / wasm-gc / js` — all 4 supported.
- For the Python cross-check scripts: Python 3.10+ (CI runs them
  on 3.12), and the `doubleml`, `numpy`, `pandas`, `statsmodels`
  and `scikit-learn` packages -- `scipy` is required too, and
  arrives transitively. The upstream-comparison steps additionally
  need `rdrobust`, **pinned `>=2,<3`**: its bias-corrected estimator
  is a dense linear-algebra port, so a version bump can move `tau.bc`
  in the last few digits and turn the machine-precision RDD gate red
  for no real reason.

## Verification

The test suite ships in the **repository**, not in the published package:
the package carries the library and no test files, so `moon test` in a
project that installed it reports `Total tests: 0, passed: 0, failed: 0.`

To run the suite, clone the repository (see above) and run it from the
repository root:

```console
$ moon test --target native
Total tests: 1120, passed: 1120, failed: 0.
```

## Next

- See `003_quick_start` for a minimal end-to-end example.
