//! A route with its earliest and latest schedule, and the cheapest insertion of a request.
use super::{Node, Problem};

pub(crate) const NEVER: i32 = i32::MAX / 4;

/// Position of a route. The first and the last one are the depot.
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct Stop {
    pub node: u32,
    /// Distance to the next stop.
    pub leg: i32,
    /// Earliest departure.
    pub leave: i32,
    /// Latest start of service that keeps the rest of the route in time.
    pub latest: i32,
    /// Load on departure.
    pub load: i32,
}

#[derive(Clone, Debug, Default)]
pub(crate) struct Route {
    pub stops: Vec<Stop>,
    pub cost: i64,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct Place {
    pub extra: i32,
    /// The pickup follows stop `pickup` and the delivery stop `delivery` of the
    /// old route. When both are equal the delivery directly follows the pickup.
    pub pickup: u16,
    pub delivery: u16,
}

pub(crate) const NOWHERE: Place = Place { extra: NEVER, pickup: 0, delivery: 0 };

impl Route {
    pub fn clear(&mut self) {
        self.stops.clear();
        self.stops.resize(2, Stop { node: 0, leg: 0, leave: 0, latest: 0, load: 0 });
    }

    pub fn inner(&self) -> &[Stop] {
        &self.stops[1..self.stops.len() - 1]
    }

    /// Computes everything from the order of the nodes. False if a window or the capacity is
    /// violated. Precedence is not checked.
    pub fn refresh(&mut self, p: &Problem) -> bool {
        let m = self.stops.len();
        let (mut fits, mut cost) = (true, 0i64);
        self.stops[0].leave = p.node[0].early;
        self.stops[0].load = 0;
        for i in 1..m {
            let last = self.stops[i - 1];
            let stop = &mut self.stops[i];
            let node = p.node[stop.node as usize];
            let leg = p.d(last.node, stop.node);
            let start = (last.leave + leg).max(node.early);
            stop.leave = start.min(NEVER) + node.service;
            stop.load = last.load + node.demand;
            fits &= start <= node.late && stop.load <= p.capacity;
            cost += i64::from(leg);
            self.stops[i - 1].leg = leg;
        }
        self.stops[m - 1].leg = 0;
        self.stops[m - 1].latest = p.node[0].late;
        for i in (0..m - 1).rev() {
            let node = p.node[self.stops[i].node as usize];
            self.stops[i].latest = node.late.min(self.stops[i + 1].latest - self.stops[i].leg - node.service);
        }
        self.cost = cost;
        fits
    }

    /// Cheapest feasible insertion of request `r` that costs less than `limit`,
    /// else a place with that cost. `after` is scratch space.
    ///
    /// First come the delivery positions with their cost in the unchanged
    /// schedule. Their suffix minimum bounds the cost of every pickup position,
    /// so few of them need the inner loop, which takes constant time per position.
    /// Departures and latest starts grow along a route, so the windows of the
    /// request cut off both ends.
    pub fn best(&self, p: &Problem, r: usize, limit: i32, after: &mut Vec<(i32, i32)>) -> Place {
        let (a, b) = (2 * r as u32 + 1, 2 * r as u32 + 2);
        let (from, to): (Node, Node) = (p.node[a as usize], p.node[b as usize]);
        let (near, far) = (p.row(a), p.row(b));
        let stops = &self.stops[..];
        let mut best = Place { extra: limit, ..NOWHERE };
        let end = stops.len() - 1;
        let first = |early: i32| stops[1..].partition_point(|s| s.latest < early);
        let last = |late: i32| stops[..end].partition_point(|s| s.leave <= late);
        let (open, shut) = (first(to.early + to.service), last(to.late));
        after.clear();
        after.resize(shut + 1, (NEVER, NEVER));
        let mut least = NEVER;
        for j in (open..shut).rev() {
            let (s, t) = (&stops[j], &stops[j + 1]);
            let start = (s.leave + far[s.node as usize]).max(to.early);
            let onward = far[t.node as usize];
            let mut extra = NEVER;
            if start <= to.late && start + to.service + onward <= t.latest {
                extra = far[s.node as usize] + onward - s.leg;
                least = least.min(extra);
            }
            after[j] = (extra, least);
        }
        after[..open.min(shut)].fill((NEVER, least));
        for i in first(from.early + from.service)..last(from.late).min(shut) {
            let (s, t) = (&stops[i], &stops[i + 1]);
            let there = near[s.node as usize];
            let base = there + near[t.node as usize] - s.leg;
            let onward = far[t.node as usize];
            let extra = there + near[b as usize] + onward - s.leg;
            if extra >= best.extra && base + after[i + 1].1 >= best.extra {
                continue;
            }
            let start = (s.leave + there).max(from.early);
            if start > from.late || s.load + from.demand > p.capacity {
                continue;
            }
            let leave = start + from.service;
            if extra < best.extra {
                let begin = (leave + near[b as usize]).max(to.early);
                if begin <= to.late && begin + to.service + onward <= t.latest {
                    best = Place { extra, pickup: i as u16, delivery: i as u16 };
                }
            }
            let mut arrive = leave + near[t.node as usize];
            for j in i + 1..shut {
                let (s, t) = (&stops[j], &stops[j + 1]);
                if base + after[j].1 >= best.extra || arrive > s.latest || s.load + from.demand > p.capacity {
                    break;
                }
                let node = p.node[s.node as usize];
                let leave = arrive.max(node.early) + node.service;
                let extra = base + after[j].0;
                if extra < best.extra {
                    let begin = (leave + far[s.node as usize]).max(to.early);
                    if begin <= to.late && begin + to.service + far[t.node as usize] <= t.latest {
                        best = Place { extra, pickup: i as u16, delivery: j as u16 };
                    }
                }
                arrive = leave + s.leg;
            }
        }
        best
    }

    pub fn insert(&mut self, p: &Problem, r: usize, place: Place) -> bool {
        let blank = |node| Stop { node, leg: 0, leave: 0, latest: 0, load: 0 };
        self.stops.insert(place.delivery as usize + 1, blank(2 * r as u32 + 2));
        self.stops.insert(place.pickup as usize + 1, blank(2 * r as u32 + 1));
        self.refresh(p)
    }
}
