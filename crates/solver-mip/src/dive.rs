//! After the proof tree runs out of nodes without a point, try auxiliary
//! continuous LPs within the remaining pivot allowance. No node of the
//! proof tree is closed by this code and no auxiliary dual is exported.
use super::{cancellation_requested, update_incumbent, AtomicBool, Model, Rational, Search};
use solver_core::{
    parse_vector, solve_lp_with_limit_and_cancellation, validate_model, CanonicalModel,
};

pub(super) fn recover(
    model: &Model,
    search: &mut Search,
    max_pivots: usize,
    cancel: Option<&AtomicBool>,
) {
    let Some(root) = search.root_point.take() else {
        return;
    };
    let Ok(lp) = validate_model(model) else {
        return;
    };
    let mut remaining = max_pivots.saturating_sub(search.iterations).min(2000);
    let mut optimize = |trial: &Model| {
        if remaining == 0 || cancellation_requested(cancel) {
            return None;
        }
        let result = solve_lp_with_limit_and_cancellation(trial, remaining, cancel);
        search.iterations += result.iterations;
        remaining -= result.iterations;
        if result.status != "optimal_candidate" {
            return None;
        }
        parse_vector(&result.solution?).ok()
    };
    if let Some(candidate) = propose(model, &lp, &root, &mut optimize) {
        if !cancellation_requested(cancel) {
            let _ = update_incumbent(
                model,
                &lp.objective,
                candidate.iter().map(ToString::to_string).collect(),
                search,
            );
        }
    }
}

// In an equality with integral RHS and only integer unknowns, if a*x
// is the sole term with nonintegral coefficient, x must be a multiple
// of the denominator of reduced a. Use this to order fixings only.
fn lattice(model: &Model, lp: &CanonicalModel) -> Vec<i128> {
    let mut step = vec![1; model.variables.len()];
    let mut r = 0;
    for c in &model.constraints {
        if c.relation != "eq" {
            r += 1;
            continue;
        }
        let row = &lp.a[r];
        if lp.b[r].is_integer()
            && row
                .iter()
                .zip(&model.variables)
                .all(|(a, v)| a.is_zero() || v.kind != "continuous")
        {
            let mut fractions = row.iter().enumerate().filter(|(_, a)| !a.is_integer());
            if let (Some((j, a)), None) = (fractions.next(), fractions.next()) {
                step[j] = step[j].max(a.denominator());
            }
        }
        r += 2;
    }
    step
}

fn nearest(x: Rational, step: i128) -> Option<i128> {
    let y = x.checked_div(Rational::new(step, 1).ok()?).ok()?;
    let lo = y.floor().ok()?;
    let frac = y.checked_sub(Rational::new(lo, 1).ok()?).ok()?;
    lo.checked_add(i128::from(
        frac.numerator() >= frac.denominator() - frac.numerator(),
    ))?
    .checked_mul(step)
}

fn propose(
    model: &Model,
    lp: &CanonicalModel,
    root: &[Rational],
    optimize: &mut impl FnMut(&Model) -> Option<Vec<Rational>>,
) -> Option<Vec<Rational>> {
    let bits: Vec<_> = model
        .variables
        .iter()
        .enumerate()
        .filter(|(_, v)| v.kind != "continuous")
        .map(|(j, _)| j)
        .collect();
    let mut continuous = model.clone();
    for v in &mut continuous.variables {
        v.kind = "continuous".into();
    }
    let start = lp.b.len() - 2 * root.len();
    let steps = lattice(model, lp);
    let mut x = root.to_vec();
    let binary = bits
        .iter()
        .all(|&j| lp.b[start + 2 * j] == Rational::ONE && lp.b[start + 2 * j + 1].is_zero());
    let mut previous = None;
    for pass in 0..5 {
        // v14. First fix only the variables identified by equalities,
        // then alternate between rounding and continuous reoptimization.
        let partial = !binary && pass == 0 && steps.iter().any(|&d| d > 1);
        let mut fixed = continuous.clone();
        let mut target = Vec::new();
        for &j in &bits {
            let d = steps[j];
            if partial && d == 1 {
                continue;
            }
            let lo = lp.b[start + 2 * j + 1].checked_neg().ok()?.ceil().ok()?;
            let hi = lp.b[start + 2 * j].floor().ok()?;
            if hi < lo {
                return None;
            }
            let value = nearest(x[j], d)?.clamp(lo, hi);
            target.push(value);
            fixed.variables[j].lower = value.to_string();
            fixed.variables[j].upper = value.to_string();
        }
        if let Some(candidate) = optimize(&fixed) {
            if bits.iter().all(|&j| candidate[j].is_integer()) {
                return Some(candidate);
            }
            x = candidate;
            continue;
        }
        if !binary || pass == 4 {
            break;
        }
        // v18. For a binary target t, the variable part of |x-t|
        // on [0,1] is (1-2t)x. Perturb a repeated rounding target.
        if previous.as_ref() == Some(&target) {
            let j = pass % bits.len();
            target[j] = 1 - target[j];
        }
        let mut projection = continuous.clone();
        projection.sense = "min".into();
        projection.objective.fill("0".to_owned());
        for (&j, &value) in bits.iter().zip(&target) {
            projection.objective[j] = (1 - 2 * value).to_string();
        }
        previous = Some(target);
        x = optimize(&projection)?;
    }
    None
}

/// v19. A failed branch may leave work for a small neighborhood. Freeze
/// coordinates close to the relaxation and search the free coordinates
/// depth first. Auxiliary nodes and pivots count against the original
/// limits. Nothing learned here repairs or prunes the failed proof tree.
pub(super) fn neighborhood(
    model: &Model,
    search: &mut Search,
    options: &super::SolveOptions,
    cancel: Option<&AtomicBool>,
) -> Option<()> {
    let lp = validate_model(model).ok()?;
    let root = search.root_point.as_ref()?;
    let best = search.incumbent.as_ref()?;
    let point = parse_vector(best).ok()?;
    let mut order = model
        .variables
        .iter()
        .enumerate()
        .filter(|(_, v)| v.kind != "continuous")
        .map(|(j, _)| j)
        .collect::<Vec<_>>();
    // Only ordering uses approximate distances. Every proposed point is
    // checked with exact arithmetic on the original model.
    let number = |x: Rational| x.numerator() as f64 / x.denominator() as f64;
    let distance = |j: usize| (number(root[j]) - number(point[j])).abs();
    order.sort_by(|&a, &b| distance(b).total_cmp(&distance(a)));
    let mut bounds: super::Bounds = model
        .variables
        .iter()
        .map(|v| (v.lower.clone(), v.upper.clone()))
        .collect();
    for &j in order.iter().skip(8) {
        bounds[j] = (best[j].clone(), best[j].clone());
    }
    let mut stack = vec![bounds];
    let mut relax = model.prepare_relaxations().ok()?;
    let stop = options.iteration_limit.min(search.iterations + 3000);
    for _ in 0..100 {
        if search.nodes_explored >= options.node_limit
            || search.iterations >= stop
            || cancellation_requested(cancel)
        {
            break;
        }
        let bounds = stack.pop()?;
        let result = relax
            .solve_node(&bounds, stop - search.iterations, cancel)
            .ok()?;
        search.iterations += result.iterations;
        search.nodes_explored += 1;
        let Some(cert) = result.certificate else {
            continue;
        };
        let values = parse_vector(&cert.primal).ok()?;
        let bound = solver_core::dot(&lp.objective, &values).ok()?;
        if !bound.checked_cmp(search.incumbent_objective?).ok()?.is_gt() {
            continue;
        }
        let mut rounded = values.clone();
        for &j in &order {
            rounded[j] = Rational::new(values[j].floor().ok()?, 1).ok()?;
        }
        let _ = super::consider_rounded(model, &lp, &rounded, search);
        let candidates = order.iter().copied().filter(|&j| !values[j].is_integer());
        let fraction = |j: usize| (number(values[j]) - number(values[j]).round()).abs();
        let Some(j) = candidates.max_by(|&a, &b| fraction(a).total_cmp(&fraction(b))) else {
            let _ = update_incumbent(model, &lp.objective, cert.primal, search);
            continue;
        };
        let floor = values[j].floor().ok()?;
        let mut down = bounds.clone();
        let mut up = bounds;
        down[j].1 = floor.to_string();
        up[j].0 = floor.checked_add(1)?.to_string();
        if number(values[j]) - (floor as f64) < 0.5 {
            stack.extend([up, down]);
        } else {
            stack.extend([down, up]);
        }
    }
    Some(())
}
