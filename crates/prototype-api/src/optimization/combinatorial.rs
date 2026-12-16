//! Fixed, auditable reductions. No generated code or solver supplied reduction is run.
use serde::{Deserialize, Serialize};
use solver_core::{Constraint, Model, Rational, Variable};

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Item {
    pub name: String,
    pub value: String,
    pub weight: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
pub enum CombinatorialProblem {
    Knapsack {
        name: String,
        items: Vec<Item>,
        capacity: String,
    },
    Assignment {
        name: String,
        workers: Vec<String>,
        jobs: Vec<String>,
        costs: Vec<Vec<String>>,
    },
    TravelingSalesperson {
        name: String,
        cities: Vec<String>,
        distances: Vec<Vec<String>>,
    },
    VehicleRouting(super::VehicleRouting),
}

impl CombinatorialProblem {
    pub fn name(&self) -> &str {
        match self {
            Self::Knapsack { name, .. }
            | Self::Assignment { name, .. }
            | Self::TravelingSalesperson { name, .. } => name,
            Self::VehicleRouting(p) => &p.name,
        }
    }

    pub(super) fn routing(&self) -> bool {
        matches!(self, Self::VehicleRouting(_))
            || matches!(self, Self::TravelingSalesperson {cities,..} if cities.len()>7)
    }

    pub(super) fn validate(&self) -> Result<(), String> {
        match self {
            Self::VehicleRouting(p) => super::vehicle::validate(p),
            Self::TravelingSalesperson {
                name,
                cities,
                distances,
            } if cities.len() > 7 => super::tour::matrix(name, cities, distances).map(|_| ()),
            _ => self.reduce().map(|_| ()),
        }
    }

    pub(super) fn variables(&self) -> Vec<Variable> {
        let (n, vehicle) = match self {
            Self::VehicleRouting(p) => (p.demands.len().saturating_sub(1), true),
            Self::TravelingSalesperson { cities, .. } if cities.len() > 7 => (cities.len(), false),
            _ => return self.reduce().map(|m| m.variables).unwrap_or_default(),
        };
        (1..=n)
            .map(|i| Variable {
                name: if vehicle {
                    format!("客户 {i} 的下一站")
                } else {
                    format!("第 {i} 站城市序号")
                },
                lower: "0".into(),
                upper: if vehicle { n } else { n - 1 }.to_string(),
                kind: "integer".into(),
                unit: None,
            })
            .collect()
    }

    pub fn reduce(&self) -> Result<Model, String> {
        if self.name().len() > 200 {
            return Err("模型名称过长".into());
        }
        let mut model = Model {
            name: self.name().into(),
            sense: "min".into(),
            variables: vec![],
            objective: vec![],
            constraints: vec![],
            objective_unit: None,
            assumptions: vec![],
        };
        match self {
            Self::VehicleRouting(_) => return Err("车辆路径使用独立路线证书".into()),
            Self::Knapsack {
                items, capacity, ..
            } => {
                if items.is_empty() || items.len() > 64 {
                    return Err("背包支持 1–64 个物品".into());
                }
                nonnegative(capacity)?;
                model.sense = "max".into();
                for item in items {
                    label(&item.name)?;
                    nonnegative(&item.weight)?;
                    number(&item.value)?;
                    model.variables.push(binary(item.name.clone()));
                    model.objective.push(item.value.clone());
                }
                model.constraints.push(Constraint {
                    name: "容量".into(),
                    coefficients: items.iter().map(|i| i.weight.clone()).collect(),
                    relation: "le".into(),
                    rhs: capacity.clone(),
                });
            }
            Self::Assignment {
                workers,
                jobs,
                costs,
                ..
            } => {
                if workers.is_empty() || jobs.is_empty() || workers.len() > 8 || jobs.len() > 8 {
                    return Err("指派支持 1–8 个执行者、1–8 个任务".into());
                }
                matrix(costs, workers.len(), jobs.len())?;
                for w in workers {
                    label(w)?;
                }
                for j in jobs {
                    label(j)?;
                }
                for (i, worker) in workers.iter().enumerate() {
                    for (j, job) in jobs.iter().enumerate() {
                        model
                            .variables
                            .push(binary(format!("{i}:{worker} → {j}:{job}")));
                        model.objective.push(costs[i][j].clone());
                    }
                }
                let count = model.variables.len();
                for (i, worker) in workers.iter().enumerate() {
                    let mut coefficients = vec!["0".into(); count];
                    for j in 0..jobs.len() {
                        coefficients[i * jobs.len() + j] = "1".into();
                    }
                    model.constraints.push(row(
                        format!("执行者 {i}:{worker}"),
                        coefficients,
                        "eq",
                        "1",
                    ));
                }
                for (j, job) in jobs.iter().enumerate() {
                    let mut coefficients = vec!["0".into(); count];
                    for i in 0..workers.len() {
                        coefficients[i * jobs.len() + j] = "1".into();
                    }
                    model
                        .constraints
                        .push(row(format!("任务 {j}:{job}"), coefficients, "le", "1"));
                }
            }
            Self::TravelingSalesperson {
                cities, distances, ..
            } => {
                let n = cities.len();
                if !(2..=7).contains(&n) {
                    return Err("旅行商支持 2–7 个城市的有向完整距离矩阵".into());
                }
                matrix(distances, n, n)?;
                for city in cities {
                    label(city)?;
                }
                let mut edge = vec![vec![None; n]; n];
                for i in 0..n {
                    for j in 0..n {
                        if i == j {
                            continue;
                        }
                        edge[i][j] = Some(model.variables.len());
                        model
                            .variables
                            .push(binary(format!("{i}:{} → {j}:{}", cities[i], cities[j])));
                        model.objective.push(distances[i][j].clone());
                    }
                }
                let orders = model.variables.len();
                for (i, city) in cities.iter().enumerate().skip(1) {
                    model.variables.push(Variable {
                        name: format!("顺序 {i}:{city}"),
                        lower: "1".into(),
                        upper: (n - 1).to_string(),
                        kind: "continuous".into(),
                        unit: None,
                    });
                    model.objective.push("0".into());
                }
                let count = model.variables.len();
                for i in 0..n {
                    let mut incoming = vec!["0".into(); count];
                    let mut outgoing = incoming.clone();
                    for j in 0..n {
                        if let Some(k) = edge[i][j] {
                            outgoing[k] = "1".into();
                        }
                        if let Some(k) = edge[j][i] {
                            incoming[k] = "1".into();
                        }
                    }
                    model
                        .constraints
                        .push(row(format!("离开 {i}"), outgoing, "eq", "1"));
                    model
                        .constraints
                        .push(row(format!("进入 {i}"), incoming, "eq", "1"));
                }
                // MTZ: u_i - u_j + (n-1)x_ij <= n-2, i,j != depot.
                // Summing around a non-depot cycle contradicts its positive length.
                for i in 1..n {
                    for j in 1..n {
                        if i == j {
                            continue;
                        }
                        let mut coefficients = vec!["0".into(); count];
                        coefficients[orders + i - 1] = "1".into();
                        coefficients[orders + j - 1] = "-1".into();
                        coefficients[edge[i][j].unwrap()] = (n - 1).to_string();
                        model.constraints.push(row(
                            format!("排除子环 {i}/{j}"),
                            coefficients,
                            "le",
                            &(n - 2).to_string(),
                        ));
                    }
                }
            }
        }
        super::super::validate_model_input(&model)?;
        Ok(model)
    }
}

fn binary(name: String) -> Variable {
    Variable {
        name,
        lower: "0".into(),
        upper: "1".into(),
        kind: "binary".into(),
        unit: None,
    }
}
fn row(name: String, coefficients: Vec<String>, relation: &str, rhs: &str) -> Constraint {
    Constraint {
        name,
        coefficients,
        relation: relation.into(),
        rhs: rhs.into(),
    }
}
fn label(value: &str) -> Result<(), String> {
    if value.is_empty() || value.len() > 48 {
        Err("组合模型标签需为 1–48 字节".into())
    } else {
        Ok(())
    }
}
fn number(value: &str) -> Result<Rational, String> {
    value.parse::<Rational>().map_err(|e| e.to_string())
}
fn nonnegative(value: &str) -> Result<(), String> {
    if number(value)?.is_negative() {
        Err("容量和重量必须非负".into())
    } else {
        Ok(())
    }
}
fn matrix(values: &[Vec<String>], rows: usize, columns: usize) -> Result<(), String> {
    if values.len() != rows || values.iter().any(|row| row.len() != columns) {
        return Err("费用矩阵维度不匹配".into());
    }
    for value in values.iter().flatten() {
        number(value)?;
    }
    Ok(())
}
