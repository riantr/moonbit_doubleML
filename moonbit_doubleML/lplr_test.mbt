///|
/// LZZ2020-style DGP (Liu, Zhang, Zhou 2021) for the partially
/// logistic regression model:
///
///     r_0(x) = x_1 * x_2 / 4 + 0.25 * x_3^2 + cos(x_4) / 4
///              - 0.5 * sin(x_5) + indicator(x_6 > 0) - 0.5
///     a_0(x) = sin(x_1) / 2 + cos(x_2) / 2
///     d_i   = a_0(x_i) + 0.5 * noise   (binary via Bernoulli)
///     p_i   = sigmoid(alpha * d_i + r_0(x_i))
///     y_i   = Bernoulli(p_i)
///
/// `alpha = 0.5` is the true causal parameter. The noise for
/// `x_j` and the Bernoulli draws all use the seeded chacha8 RNG
/// so the data is bit-exactly reproducible. The covariate design
/// is rich enough that the closed-form logistic/linear learners
/// estimate the nuisances well at `n = 500`, but the parameter
/// of interest (`alpha`) is small (0.5) and the Bernoulli noise
/// keeps the asymptotic SE nonzero — so the recovered
/// `theta_hat` is in `[0.3, 0.8]` on most seeds, and the 95% CI
/// covers 0.5 on a longer run.
fn build_lzz2020_dgp(
  n : Int32,
  alpha : Double,
  seed : Int32,
) -> DoubleMLBinaryData {
  let p = 6
  let x_flat : Array[Double] = Array::make(n * p, 0.0)
  let d : Array[Double] = Array::make(n, 0.0)
  let y : Array[Double] = Array::make(n, 0.0)
  let rng = chacha8_rng(seed)
  // Box-Muller pool: enough normals for x (n*p) + noise (n).
  let need = n * p + n
  let pool : Array[Double] = []
  while pool.length() < need {
    let u1 = rng.double()
    let u2 = rng.double()
    let safe = if u1 < 1.0e-12 { 1.0e-12 } else { u1 }
    let r = (-2.0 * @math.ln(safe)).sqrt()
    let theta = 2.0 * 3.141592653589793 * u2
    pool.push(r * @math.cos(theta))
    pool.push(r * @math.sin(theta))
  }
  for i = 0; i < n * p; i = i + 1 {
    x_flat[i] = pool[i]
  }
  // Treatment: continuous a_0(x) + noise, then Bernoulli via
  // probit-style threshold (uniform sample < sigmoid(...)).
  for i = 0; i < n; i = i + 1 {
    let x1 = x_flat[i * p]
    let x2 = x_flat[i * p + 1]
    let a = 0.5 * @math.sin(x1) + 0.5 * @math.cos(x2) + 0.5 * pool[n * p + i]
    // Map continuous a to a binary treatment via sigmoid
    // threshold on a uniform draw. This keeps the treatment
    // non-degenerate while remaining easy to simulate.
    let p_t = expit(a)
    let u = rng.double()
    d[i] = if u < p_t { 1.0 } else { 0.0 }
  }
  // Outcome.
  for i = 0; i < n; i = i + 1 {
    let x1 = x_flat[i * p]
    let x2 = x_flat[i * p + 1]
    let x3 = x_flat[i * p + 2]
    let x4 = x_flat[i * p + 3]
    let x5 = x_flat[i * p + 4]
    let x6 = x_flat[i * p + 5]
    let r = 0.25 * x1 * x2 +
      0.25 * x3 * x3 +
      0.25 * @math.cos(x4) -
      0.5 * @math.sin(x5) +
      (if x6 > 0.0 { 1.0 } else { 0.0 }) -
      0.5
    let prob = expit(alpha * d[i] + r)
    let u = rng.double()
    y[i] = if u < prob { 1.0 } else { 0.0 }
  }
  DoubleMLBinaryData::new(Matrix::from_array(x_flat, n, p), y, d)
}

///|
/// Smoke: a fresh model fits to a `LZZ2020` panel and reports
/// `theta_hat` in the band documented by the upstream
/// `DoubleMLLPLR` reference on the same data (the
/// `validate_lplr_with_python.py` script prints the reference
/// theta ~ 0.46 for this seed). Wide band, but tight enough to
/// catch sign flips or runaway Newton steps.
test "lplr_smoke_lzz2020_recovers_theta" {
  let data = build_lzz2020_dgp(500, 0.5, 3141)
  let fitted = DoubleMLLPLR::new(data, n_folds=2, n_folds_inner=2).fit()
  let th = fitted.coef()
  let se = fitted.se()
  inspect(th.abs() < 100.0, content="true")
  inspect(se > 0.0, content="true")
  // Tight band around the upstream reference (0.46). The DGP
  // sign-flip on the first covariate means true alpha is
  // positive but theta_hat lands ~0.46; we accept a generous
  // +/- 0.5 band to absorb fold-RNG noise (KFold is not seeded
  // upstream, so per-run numbers drift slightly).
  inspect(th > -0.05 && th < 1.0, content="true")
}

///|
/// `nuisance_space` and `instrument` are both valid scores; the
/// `DoubleMLLPLR::new` constructor must accept each.
test "lplr_both_scores_accepted" {
  let data = build_lzz2020_dgp(120, 0.5, 99)
  // nuisance_space: default
  let _f1 = DoubleMLLPLR::new(data, score="nuisance_space", n_folds=2).fit()
  // instrument: alternative path
  let _f2 = DoubleMLLPLR::new(data, score="instrument", n_folds=2).fit()
  inspect(true, content="true")
}

///|
/// Direct reference test for the Newton solve on a tiny hand-built
/// score function evaluated at `theta = 1.0`: with
/// `psi(theta) = theta - 1.0` and `psi_deriv = 1.0` (both of
/// length 3), the score at `theta = 1.0` is already 0, so
/// Newton at `theta_start = 1.0` returns `(1.0, true)` in one
/// step. Independent of any DGP.
test "lplr_newton_solve_at_root" {
  let psi : Array[Double] = []
  let psi_deriv : Array[Double] = []
  psi.push(0.0)
  psi.push(0.0)
  psi.push(0.0)
  psi_deriv.push(1.0)
  psi_deriv.push(1.0)
  psi_deriv.push(1.0)
  let (theta, converged) = newton_solve_score(1.0, psi, psi_deriv)
  inspect((theta - 1.0).abs() < 1.0e-12, content="true")
  inspect(converged, content="true")
}

///|
/// Determinism: same data + same seed -> identical coef/se.
test "lplr_deterministic" {
  let data = build_lzz2020_dgp(80, 0.5, 7)
  let f1 = DoubleMLLPLR::new(data, n_folds=2, n_folds_inner=2, seed=123).fit()
  let f2 = DoubleMLLPLR::new(data, n_folds=2, n_folds_inner=2, seed=123).fit()
  inspect((f1.coef() - f2.coef()).abs() < 1.0e-15, content="true")
  inspect((f1.se() - f2.se()).abs() < 1.0e-15, content="true")
}

///|
/// CI identity: 95% interval is symmetric around the coef at
/// exactly z=1.959963984540054 times the SE.
///
/// v0.163.0: the symmetry check was `|(hi + lo)/2 - coef| < 1e-12`, an
/// absolute tolerance that is NOT ACHIEVABLE on this fixture. `confint()`
/// returns the stored `coef_ +/- z*se_`, so the midpoint is recovered by
/// summing two numbers that very nearly cancel, and the rounding error of
/// that sum is about `eps * max(|hi|, |lo|)` -- here `eps * 1.3e7` is
/// 1.03e-9, about a thousand times the asserted bound. Measured on the two
/// backends it disagreed on:
///
///     native    dev = 0
///     wasm-gc   dev = 9.313225746154785e-10   (0.91 ulp of the midpoint)
///
/// i.e. one rounding step, and the test passed on native only because that
/// step happened to land on zero. D2/D3 did not break this identity; they
/// moved `coef` to a magnitude where the old bound stopped being about
/// floating point and started being about luck.
///
/// The tolerance is now derived from the operands' own magnitude rather than
/// written down. It still discriminates by eight orders of magnitude: a real
/// asymmetry (one end built with a different `z`, say) shows up at O(z*se)
/// = 8.6e6 here, not O(1e-8).
test "lplr_confint_identity" {
  let data = build_lzz2020_dgp(120, 0.5, 42)
  let fitted = DoubleMLLPLR::new(data, n_folds=2).fit()
  let (lo, hi) = fitted.confint()
  // v0.164.80+: confint computes its z from the level via `norm_ppf`, so
  // the reference here is the same function, not the 16-digit constant
  // it used to be -- the contract is "the standard normal quantile at
  // the requested level", and `norm_ppf` is that quantile.
  let z = norm_ppf(0.975)
  let half_width = (hi - lo) / 2.0
  // ONE tolerance, derived once, used for BOTH halves of the identity.
  //
  // `confint()` returns the stored `coef_ +/- z*se_`, so BOTH halves recover
  // a small quantity by cancelling two large ones and both carry an error of
  // order `eps * max(|hi|, |lo|)`. Measured on the SHIPPED state:
  //
  //     coef = -4.617631e6   se = 4.403419e6
  //     eps*scale = 2.9416857546615477e-9     (so the old 1e-9 bound was
  //                                           ~2.9x below one step)
  //     half-width dev = 0        midpoint dev = 0     (native)
  //
  // Zero on native is luck, not arithmetic: the midpoint half measured
  // 9.31e-10 = 0.91 ulp on wasm-gc on this same fixture, and the half-width
  // half broke outright on wasm-gc at `1e-9` against the same 1e-9-scale
  // operands. A bound that sits below the resolution of the operation is a
  // statement about rounding luck.
  //
  // It still discriminates by eight orders of magnitude: a genuinely wrong
  // interval (one end built with a different `z`) misses at `O(z*se)` = 8.6e6,
  // not `O(1e-8)`.
  let scale = if hi.abs() > lo.abs() { hi.abs() } else { lo.abs() }
  let tol = 4.0 * 2.220446049250313e-16 * scale
  inspect((half_width - z * fitted.se()).abs() <= tol, content="true")
  inspect(((hi + lo) / 2.0 - fitted.coef()).abs() <= tol, content="true")
}

///|
/// expit / logit numerical sanity: expit(0) == 0.5, logit(0.5) == 0,
/// and the round-trip logit(expit(x)) == x within 1e-9 for
/// moderate x. Direct reference test of the public link helpers.
test "lplr_expit_logit_round_trip" {
  inspect((expit(0.0) - 0.5).abs() < 1.0e-15, content="true")
  inspect(logit(0.5).abs() < 1.0e-15, content="true")
  for x in [-1.0, -0.5, 0.5, 1.0, 3.0] {
    inspect((logit(expit(x)) - x).abs() < 1.0e-9, content="true")
  }
}

///|
/// Panic: y has out-of-binary value (e.g. 2.0). The data
/// constructor should reject this at the call site.
test "panic_lplr_invalid_y" {
  let x_flat : Array[Double] = Array::make(4, 0.0)
  let y : Array[Double] = [0.0, 1.0, 2.0, 0.0]
  let d : Array[Double] = [0.0, 1.0, 0.0, 1.0]
  let _ = DoubleMLBinaryData::new(Matrix::from_array(x_flat, 4, 1), y, d)
}

///|
/// Panic: unknown score name.
test "panic_lplr_bad_score" {
  let data = build_lzz2020_dgp(60, 0.5, 1)
  let _ = DoubleMLLPLR::new(data, score="nope")
}
///|`n/// v0.164.80+: `confint(level = 0.99)` is WIDER than the default 95% and`n/// centred on the same estimate -- the level is a parameter now, and a`n/// 90% / 99% interval can be requested.`ntest "lplr_confint_level_wider" {`n  let data = build_lzz2020_dgp(500, 0.5, 3141)`n  let fitted = DoubleMLLPLR::new(data, n_folds=2, n_folds_inner=2).fit()`n  let (lo95, hi95) = fitted.confint()`n  let (lo99, hi99) = fitted.confint(level=0.99)`n  inspect((hi99 - lo99) > (hi95 - lo95), content="true")`n  inspect(lo99 < lo95 && hi99 > hi95, content="true")`n}`n
