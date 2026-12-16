// The build prepends the pinned X benchmark up to its original main().
// Reuse the same reader, iterated search and cost function without copying.
use std::io::Write;

// Reconstruct the two bounds checked by tools/benchmarks/cvrp/bounds.py.
fn baseline(p: &Problem) -> (i64, Vec<i64>) {
    let n = p.q.len();
    let mut labels = p.d[0].clone();
    let mut done = vec![false; n];
    for _ in 0..n {
        let i = (0..n)
            .filter(|&i| !done[i])
            .min_by_key(|&i| labels[i])
            .unwrap();
        done[i] = true;
        for j in 0..n {
            labels[j] = labels[j].min(labels[i] + p.d[i][j]);
        }
    }
    let weighted: i64 = p.q.iter().zip(&labels).map(|(q, d)| q * d).sum();
    let radial = (2 * weighted + p.cap - 1) / p.cap;
    let trips = ((p.q.iter().sum::<i64>() + p.cap - 1) / p.cap) as usize;
    let mut depot = p.d[0][1..].to_vec();
    depot.sort_unstable();
    let mut degree = 2 * depot[..trips].iter().sum::<i64>();
    for i in 1..n {
        let mut best = [p.d[i][0]; 2];
        for j in 1..n {
            if i != j && p.d[i][j] < best[1] {
                best[1] = p.d[i][j];
                best.sort_unstable();
            }
        }
        degree += best[0] + best[1];
    }
    (radial.max((degree + 1) / 2), labels)
}

fn main() {
    let seed = std::env::args().nth(1).unwrap().parse().unwrap();
    let mut raw = String::new();
    io::stdin().read_to_string(&mut raw).unwrap();
    let p = read_instance(&raw);
    let start = p.propose("iterated");
    let (lower, labels) = baseline(&p);
    println!(
        "{{\"cost\":{},\"routes\":{:?},\"lower\":{},\"labels\":{:?}}}",
        p.cost(&start),
        start,
        lower,
        labels
    );
    io::stdout().flush().unwrap();
    let best = routes::optimize(&p, &start, seed);
    println!("{{\"cost\":{},\"routes\":{:?}}}", p.cost(&best), best);
}
