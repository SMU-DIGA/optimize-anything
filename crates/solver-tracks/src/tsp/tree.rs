//! Branch and cut on sets (Padberg and Rinaldi 1991; branching on `x(delta(S))` after Clochard and
//! Naddef 1993, as in Applegate, Bixby, Chvatal and Cook 2006): a tour crosses the border of `S` twice or
//! at least four times. A pair of cities as `S` is the usual branch on an edge.
//!
//! The open node with the least bound comes first. All nodes share one program, whose branch rows only
//! change their bounds. Every node has prices of its own, at first those of its parent, so that
//! the tree is evidence at any time.
use super::{
    cuts::Cut,
    lp::{Branch, Dual, Program, Side},
    neighbours::Near,
    Problem,
};
use crate::util::Clock;
use serde_json::{json, Value};
use std::{collections::HashMap, rc::Rc};

/// Largest number of nodes, and of nodes times pairs of cities, which bounds the time of the checker.
const NODES: usize = 10_000;
const WORK: usize = 1_000_000_000;
/// Branches tried at a node.
const CHOICES: usize = 40;

enum Node {
    /// `f64` is the estimate that orders the open nodes. Closed ones have none.
    Leaf(Dual, Vec<Branch>, Option<f64>),
    Branch(Rc<Cut>, usize, usize),
}

pub struct Tree {
    nodes: Vec<Node>,
    pub bound: i64,
    pub root: i64,
    pub rounds: usize,
    pub tour: Vec<u32>,
}

/// `pi` with `scale` are the prices of an ascent, `tour` is the best one known.
pub fn grow(p: &Problem, near: &Near, pi: &[i64], scale: i64, tour: &[u32], clock: &Clock) -> Tree {
    let n = p.n;
    let mut lp = Program::new(p, near, pi, scale, tour);
    let mut dual = Dual { bound: i64::MIN, ..Dual::default() };
    let value = lp.tighten(&[], 12, &mut dual, clock);
    lp.round();
    let root = dual.bound;
    let top = dual.pi.iter().map(|v| v.abs() / dual.scale).max().unwrap_or(0);
    let mut nodes = vec![Node::Leaf(dual, Vec::new(), Some(value))];
    let mut opened = false;
    while !clock.over() && nodes.len() < NODES.min(WORK / (n * n)) {
        let least = nodes.iter().enumerate().filter_map(|(i, x)| match x {
            Node::Leaf(d, _, Some(v)) if d.bound < lp.upper => Some((*v, i)),
            _ => None,
        });
        let Some((_, i)) = least.min_by(|a, b| a.0.total_cmp(&b.0)) else { break };
        let Node::Leaf(mut dual, path, _) = std::mem::replace(&mut nodes[i], Node::Leaf(Dual::default(), Vec::new(), None)) else { break };
        if !opened {
            opened = true;
            lp.open((2 * top) as f64 + lp.upper as f64 / n as f64 * 10.0 + 1.0);
        }
        lp.enter(&path);
        let mut choice = None;
        let mut value = 0.0;
        // An integral point offers no branch. Then only cuts help, however little they do.
        for patience in [if path.is_empty() { 12 } else { 3 }, usize::MAX] {
            value = lp.tighten(&path, patience, &mut dual, clock);
            lp.round();
            if dual.bound >= lp.upper || clock.over() {
                break;
            }
            choice = lp.choose(CHOICES, value, clock);
            if choice.is_some() {
                break;
            }
        }
        let Some((cut, gains)) = choice else {
            nodes[i] = Node::Leaf(dual, path, None);
            continue;
        };
        let at = nodes.len();
        for (side, gain) in [Side::Two, Side::Four].into_iter().zip(gains) {
            let mut next = path.clone();
            next.push((cut.clone(), side));
            let mut own = dual.clone();
            own.own.push(0);
            nodes.push(Node::Leaf(own, next, Some(value + gain)));
        }
        nodes[i] = Node::Branch(cut, at, at + 1);
    }
    let bound = nodes.iter().filter_map(|x| if let Node::Leaf(d, ..) = x { Some(d.bound) } else { None }).min().unwrap_or(i64::MIN);
    Tree { nodes, bound, root, rounds: lp.rounds, tour: lp.tour }
}

impl Tree {
    pub fn size(&self) -> usize {
        self.nodes.len()
    }

    /// Sets and cuts are listed once and named by number.
    pub fn evidence(&self, p: &Problem) -> Value {
        let (mut sets, mut cuts, mut scale) = (Vec::new(), Vec::new(), 1);
        let (mut set_of, mut cut_of) = (HashMap::new(), HashMap::new());
        let mut name = |set: &Vec<u32>| {
            *set_of.entry(set.clone()).or_insert_with(|| {
                sets.push(json!(set.iter().map(|&c| p.city[c as usize] + 1).collect::<Vec<_>>()));
                sets.len() - 1
            })
        };
        let mut nodes = Vec::new();
        for node in &self.nodes {
            nodes.push(match node {
                Node::Branch(cut, i, j) => json!([name(&cut.sets[0]), i, j]),
                Node::Leaf(dual, ..) => {
                    scale = dual.scale;
                    let mut pi = vec![0; p.n];
                    dual.pi.iter().zip(&p.city).for_each(|(&v, &c)| pi[c as usize] = v);
                    let mut priced = Vec::new();
                    for (cut, price) in &dual.cuts {
                        let k = *cut_of.entry(cut.clone()).or_insert_with(|| {
                            cuts.push(json!(cut.sets.iter().map(&mut name).collect::<Vec<_>>()));
                            cuts.len() - 1
                        });
                        priced.push((k, price));
                    }
                    json!({"pi": pi, "cuts": priced, "branch": dual.own})
                }
            });
        }
        json!({"scale": scale, "sets": sets, "cuts": cuts, "nodes": nodes})
    }
}
