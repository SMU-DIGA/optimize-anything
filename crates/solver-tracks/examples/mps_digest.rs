//! Prints shape and sums of an MPS file, for a cross-check with the Python reader.
fn main() {
    for path in std::env::args().skip(1) {
        let m = solver_tracks::mps::parse(&std::fs::read(&path).unwrap()).unwrap_or_else(|e| panic!("{path}: {e}"));
        let finite = |v: &[f64]| (v.iter().filter(|x| x.is_finite()).count(), v.iter().filter(|x| x.is_finite()).sum::<f64>());
        let ((a, b), (c, d), (e, f), (g, h)) = (finite(&m.lower), finite(&m.upper), finite(&m.row_lower), finite(&m.row_upper));
        let entries: usize = m.rows.iter().map(Vec::len).sum();
        let total: f64 = m.rows.iter().flatten().map(|e| e.1 * (1 + e.0 % 97) as f64).sum();
        let cost: f64 = m.cost.iter().sum();
        println!("{} {} {} {} {entries} {total:e} {cost:e} {:e} {a} {b:e} {c} {d:e} {e} {f:e} {g} {h:e}", path,
                 m.cost.len(), m.rows.len(), m.integer.iter().filter(|x| **x).count(), m.offset);
    }
}
