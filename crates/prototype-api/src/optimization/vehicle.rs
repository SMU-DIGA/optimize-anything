//! Capacitated vehicle routing. The depot is index zero and both visits
//! to it are implicit. Vehicles have identical capacity. A limit on their number, time windows and
//! service times are optional. With time windows the distances are travel times.
mod prices;
mod routes;
#[cfg(test)]
mod tests;

use serde::{Deserialize, Serialize};
use std::sync::atomic::{AtomicBool, Ordering};

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VehicleRouting {
    pub name: String,
    pub capacity: i64,
    pub demands: Vec<i64>,
    pub distances: Vec<Vec<i64>>,
    /// Names of the customers without the depot, for display only.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub customers: Option<Vec<String>>,
    /// Most routes with a customer.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub vehicles: Option<i64>,
    /// Earliest and latest start of the service. For the depot the earliest start and latest return.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub windows: Option<Vec<[i64; 2]>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub service: Option<Vec<i64>>,
}

const LAST: i64 = 100_000_000;

impl VehicleRouting {
    pub fn label(&self, stop: usize) -> String {
        match (stop, &self.customers) {
            (0, _) => "仓库".into(),
            (i, Some(names)) if i <= names.len() => format!("{} [{i}]", names[i - 1]),
            (i, _) => i.to_string(),
        }
    }

    pub fn restricted(&self) -> bool {
        self.vehicles.is_some() || self.windows.is_some()
    }

    /// Arrival and start of the service at every customer of a route, and the return. None when a
    /// window is missed.
    pub fn schedule(&self, route: &[usize]) -> Option<Vec<[i64; 2]>> {
        let windows = self.windows.as_ref()?;
        let (mut at, mut now, mut out) = (0, windows[0][0], Vec::new());
        for &i in route.iter().chain(&[0]) {
            let arrival = now + self.distances[at][i];
            let start = if i == 0 { arrival } else { arrival.max(windows[i][0]) };
            if start > windows[i][1] {
                return None;
            }
            out.push([arrival, start]);
            now = start + self.service.as_ref().map_or(0, |s| s[i]);
            at = i;
        }
        Some(out)
    }
}

/// Checks the restrictions beyond the capacity.
pub(super) fn respects(p: &VehicleRouting, routes: &[Vec<usize>]) -> Result<(), String> {
    if p.vehicles.is_some_and(|k| routes.len() as i64 > k) {
        return Err("路线数超过车辆数".into());
    }
    if p.windows.is_some() && routes.iter().any(|r| p.schedule(r).is_none()) {
        return Err("有路线错过时间窗".into());
    }
    Ok(())
}

/// A simple reason why no plan can exist.
pub(super) fn impossible(p: &VehicleRouting) -> Option<String> {
    let demand: i64 = p.demands.iter().sum();
    if let Some(k) = p.vehicles.filter(|k| demand > k * p.capacity) {
        return Some(format!(
            "无可行方案：总需求 {demand} 超过 {k} 辆车的总容量 {}。",
            k * p.capacity
        ));
    }
    let windows = p.windows.as_ref()?;
    // The quickest way to every customer may lead through others.
    let n = p.demands.len();
    let mut time = p.distances[0].clone();
    let mut open: Vec<usize> = (1..n).collect();
    while let Some(k) = (0..open.len()).min_by_key(|&k| time[open[k]]) {
        let at = open.swap_remove(k);
        for &i in &open {
            time[i] = time[i].min(time[at] + p.distances[at][i]);
        }
    }
    (1..n)
        .find(|&i| windows[0][0] + time[i] > windows[i][1])
        .map(|i| {
            let name = p.label(i);
            format!("无可行方案：从仓库最早出发也赶不上 {name} 的时间窗。")
        })
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct VehicleCertificate {
    pub routes: Vec<Vec<usize>>,
    pub degree: Vec<i64>,
    pub load: Vec<i64>,
    pub cuts: Vec<(Vec<usize>, i64)>,
}

pub(super) fn validate(p: &VehicleRouting) -> Result<(), String> {
    let n = p.demands.len();
    if !(2..=257).contains(&n) || p.name.len() > 200 {
        return Err("车辆路径需要 1–256 个客户，名称最多为 200 字节".into());
    }
    if !(1..=1_000_000).contains(&p.capacity)
        || p.demands[0] != 0
        || p.demands.iter().any(|&q| !(0..=p.capacity).contains(&q))
    {
        return Err("容量须为 1–1,000,000，仓库需求为零，客户需求须在零和容量之间".into());
    }
    if p.distances.len() != n || p.distances.iter().any(|row| row.len() != n) {
        return Err("距离矩阵维度与需求不一致".into());
    }
    for (i, row) in p.distances.iter().enumerate() {
        if row[i] != 0
            || row
                .iter()
                .enumerate()
                .any(|(j, &d)| !(0..=1_000_000).contains(&d) || d != p.distances[j][i])
        {
            return Err("距离必须是零对角线对称矩阵，值为 0–1,000,000 的整数".into());
        }
    }
    if let Some(names) = &p.customers {
        if names.len() != n - 1
            || names
                .iter()
                .any(|c| c.trim().is_empty() || c.len() > 200 || c.chars().any(char::is_control))
        {
            return Err("客户名称须与客户数一致，每个为 1–200 字节".into());
        }
    }
    if p.vehicles.is_some_and(|k| !(1..=256).contains(&k)) {
        return Err("车辆数须为 1–256".into());
    }
    if let Some(w) = &p.windows {
        if w.len() != n || w.iter().any(|w| w[0] < 0 || w[0] > w[1] || w[1] > LAST) {
            return Err("时间窗须含仓库和每位客户，形如 [最早, 最晚]，值为 0–100,000,000".into());
        }
    }
    if let Some(s) = &p.service {
        if p.windows.is_none() || s.len() != n || s[0] != 0 || s.iter().any(|t| !(0..=LAST).contains(t)) {
            return Err("服务时间需要与时间窗一起给出，仓库为零，其余为非负整数".into());
        }
    }
    Ok(())
}

fn check_cancelled(cancel: &AtomicBool) -> Result<(), String> {
    if cancel.load(Ordering::Relaxed) {
        return Err("车辆路径计算已取消".into());
    }
    Ok(())
}

pub(super) fn solve(p: &VehicleRouting, cancel: &AtomicBool) -> Result<VehicleCertificate, String> {
    check_cancelled(cancel)?;
    validate(p)?;
    let plan = routes::propose(p, cancel)?;
    prices::propose(p, plan, cancel)
}

/// Prices for given routes. They are quick to find and to check, and weaker than route prices.
pub(super) fn priced(
    p: &VehicleRouting,
    plan: Vec<Vec<usize>>,
    cancel: &AtomicBool,
) -> Result<VehicleCertificate, String> {
    prices::propose(p, plan, cancel)
}

pub(super) fn verify(
    p: &VehicleRouting,
    c: &VehicleCertificate,
    cancel: &AtomicBool,
) -> Result<(i64, i64), String> {
    check_cancelled(cancel)?;
    validate(p)?;
    let mut seen = vec![false; p.demands.len()];
    let mut cost = 0;
    for route in &c.routes {
        if route.is_empty() {
            return Err("车辆路线为空".into());
        }
        let mut prev = 0;
        let mut load = 0;
        for &i in route {
            if i == 0 || i >= seen.len() || seen[i] {
                return Err("车辆路线包含非法或重复客户".into());
            }
            seen[i] = true;
            load += p.demands[i];
            cost += p.distances[prev][i];
            prev = i;
        }
        if load > p.capacity {
            return Err("车辆载荷超出容量".into());
        }
        cost += p.distances[prev][0];
    }
    if seen[1..].contains(&false) {
        return Err("车辆路线遗漏客户".into());
    }
    let lower = bound(p, c, cancel)?;
    if !(0..=cost).contains(&lower) {
        return Err("车辆路径下界超出有效范围".into());
    }
    Ok((cost, lower))
}

const SCALE: i64 = 1_000_000;

// RSI v23. Only the integer witness and original instance enter this
// computation. All values use a common denominator SCALE * capacity.
// Even i64::MIN prices, 5n cuts, n² edges, and capacity 10^6 keep the
// absolute sum below 10^34. Cast to i128 before any price arithmetic.
fn bound(p: &VehicleRouting, c: &VehicleCertificate, cancel: &AtomicBool) -> Result<i64, String> {
    let n = p.demands.len() - 1;
    let q = &p.demands;
    let cap = i128::from(p.capacity);
    let scale = cap * i128::from(SCALE);
    if c.degree.len() != n + 1
        || c.load.len() != n + 1
        || c.degree[0] != 0
        || c.load[0] != 0
        || c.cuts.len() > 5 * n
    {
        return Err("车辆路径证书的价格维数、仓库价格或割数量无效".into());
    }
    let mut value = 0i128;
    for i in 1..=n {
        value += 2 * (cap * i128::from(c.degree[i]) + i128::from(q[i]) * i128::from(c.load[i]));
    }
    // A tour that enters S uses at most one fewer internal edge than
    // customers served in S. At least ceil(demand(S) / capacity) tours enter.
    let mut inside = vec![vec![0i128; n + 1]; n + 1];
    let mut seen = std::collections::BTreeSet::new();
    let mut pairs = 0;
    for (side, mu) in &c.cuts {
        check_cancelled(cancel)?;
        if *mu <= 0
            || side.is_empty()
            || side.len() > n
            || side[0] == 0
            || side[side.len() - 1] > n
            || side.windows(2).any(|w| w[0] >= w[1])
            || !seen.insert(side)
        {
            return Err("容量割须包含递增的客户编号和正乘数，割不能重复".into());
        }
        pairs += side.len() * (side.len() - 1) / 2;
        if pairs > 2_000_000 {
            return Err("容量割覆盖的客户对过多".into());
        }
        let demand = side.iter().map(|&i| q[i]).sum::<i64>();
        let visits = (demand + p.capacity - 1) / p.capacity;
        value -= i128::from(*mu) * cap * (side.len() as i128 - i128::from(visits));
        for (k, &i) in side.iter().enumerate() {
            for &j in &side[k + 1..] {
                inside[i][j] += i128::from(*mu);
            }
        }
    }
    // For each traversal i -> j, let A be demand already delivered on
    // the trip. Assign flow 2A-Q, negating for a backwards traversal.
    // Outflow minus inflow at customer i equals 2q_i. Minimize over
    // both flow endpoints and all compatible edges, even unused edges.
    for i in 0..n {
        check_cancelled(cancel)?;
        for j in i + 1..=n {
            if q[i] + q[j] > p.capacity {
                continue;
            }
            let diff = i128::from(c.load[i]) - i128::from(c.load[j]);
            let flow = if diff >= 0 {
                p.capacity - 2 * q[j]
            } else {
                2 * q[i] - p.capacity
            };
            let price = i128::from(c.degree[i]) + i128::from(c.degree[j]) - inside[i][j];
            let reduced =
                scale * i128::from(p.distances[i][j]) - cap * price - diff * i128::from(flow);
            // Only depot edges may appear twice (a single-customer route).
            value += reduced.min(0) * if i == 0 { 2 } else { 1 };
        }
    }
    // Distances are nonnegative integers. Round up once.
    i64::try_from((value.max(0) + scale - 1) / scale).map_err(|_| "车辆路径下界过大".into())
}
