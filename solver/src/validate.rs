use crate::P;
use geo::{Distance, Euclidean, Point, Polygon};
use serde_json::Value;
use std::collections::HashMap;
const EPS: f64 = 1e-6;
enum Shape {
    Poly(Polygon),
    Circle(Point, f64),
}
impl Shape {
    fn gap(&self, other: &Self) -> f64 {
        use Shape::*;
        match (self, other) {
            (Poly(a), Poly(b)) => Euclidean.distance(a, b),
            (Circle(a, r), Circle(b, s)) => Euclidean.distance(a, b) - r - s,
            (Circle(a, r), Poly(b)) | (Poly(b), Circle(a, r)) => Euclidean.distance(a, b) - r,
        }
    }
}
fn fit(p: &[P], q: &[P]) -> Option<Vec<P>> {
    if p.len() != q.len() || p.len() < 3 {
        return None;
    }
    let avg = |v: &[P]| [0, 1].map(|i| v.iter().map(|x| x[i]).sum::<f64>() / v.len() as f64);
    let [a, b] = avg(p);
    let [u, v] = avg(q);
    let (mut dot, mut cross) = (0., 0.);
    for ([x, y], [i, j]) in p.iter().zip(q) {
        dot += (x - a) * (i - u) + (y - b) * (j - v);
        cross += (x - a) * (j - v) - (y - b) * (i - u);
    }
    let norm = dot.hypot(cross);
    if norm == 0. {
        return None;
    }
    let (c, s) = (dot / norm, cross / norm);
    let rigid: Vec<P> = p
        .iter()
        .map(|[x, y]| [u + c * (x - a) - s * (y - b), v + s * (x - a) + c * (y - b)])
        .collect();
    rigid
        .iter()
        .zip(q)
        .all(|(x, y)| (x[0] - y[0]).hypot(x[1] - y[1]) <= EPS)
        .then_some(rigid)
}
pub fn validate(parts: &[Value], solution: &Value) -> Option<usize> {
    let mut counts = HashMap::new();
    let mut shapes = vec![];
    let ref_vertices: Vec<Vec<P>> = parts
        .iter()
        .map(|p| serde_json::from_value(p["vertices"].clone()).unwrap_or_default())
        .collect();
    for row in solution["placements"].as_array()? {
        let k = parts.iter().position(|p| p["id"] == row["piece_id"])?;
        let set = row["set_id"].as_u64()?;
        counts
            .entry(set)
            .or_insert_with(|| vec![0usize; parts.len()])[k] += 1;
        let (shape, x, y, right, top) = if let Some(r) = parts[k]["radius"].as_f64() {
            let [x, y]: P = serde_json::from_value(row["center"].clone()).ok()?;
            (
                Shape::Circle(Point::new(x, y), r),
                x - r,
                y - r,
                x + r,
                y + r,
            )
        } else {
            let q: Vec<P> = serde_json::from_value(row["vertices"].clone()).ok()?;
            let v = fit(&ref_vertices[k], &q)?;
            let [x, y] = [0, 1].map(|d| v.iter().map(|t| t[d]).fold(f64::INFINITY, f64::min));
            let [r, t] = [0, 1].map(|d| v.iter().map(|t| t[d]).fold(f64::NEG_INFINITY, f64::max));
            (Shape::Poly(Polygon::new(v.into(), vec![])), x, y, r, t)
        };
        if x < -EPS || y < -EPS || right > 6000. + EPS || top > 1500. + EPS {
            return None;
        }
        shapes.push((x, y, right, top, shape));
    }
    for qty in counts.values() {
        for (k, &n) in qty.iter().enumerate() {
            if n as u64 != parts[k]["quantity"].as_u64()? {
                return None;
            }
        }
    }
    shapes.sort_by(|a, b| a.0.total_cmp(&b.0));
    for (i, (_, y, right, top, g)) in shapes.iter().enumerate() {
        for (x, b, _, t, h) in &shapes[i + 1..] {
            if *x >= right + 1. {
                break;
            }
            if *b < top + 1. && *y < t + 1. && g.gap(h) < 1. - EPS {
                return None;
            }
        }
    }
    Some(counts.len())
}
