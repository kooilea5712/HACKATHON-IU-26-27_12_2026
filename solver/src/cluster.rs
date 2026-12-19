use crate::P;
use serde_json::{Value, json};
use std::time::Instant;
const GAP: f64 = 1.01;
#[derive(Clone)]
struct Shape {
    p: Vec<P>,
    w: f64,
    h: f64,
}
fn shape(raw: &[P], a: f64) -> Shape {
    let (s, c) = a.sin_cos();
    let mut p: Vec<P> = raw
        .iter()
        .map(|[x, y]| [x * c - y * s, x * s + y * c])
        .collect();
    let mut dims = [0.; 2];
    for d in 0..2 {
        let lo = p.iter().map(|v| v[d]).fold(f64::INFINITY, f64::min);
        for v in &mut p {
            v[d] -= lo;
            dims[d] = f64::max(dims[d], v[d]);
        }
    }
    Shape {
        p,
        w: dims[0],
        h: dims[1],
    }
}
#[derive(Clone, Copy)]
struct Rect {
    k: usize,
    o: usize,
    x: f64,
    y: f64,
    w: f64,
    h: f64,
    set: usize,
}
type Bank = Vec<Vec<Shape>>;
fn bank(parts: &[Value], align: bool) -> Bank {
    parts
        .iter()
        .map(|p| {
            if let Some(r) = p["radius"].as_f64() {
                return vec![Shape {
                    p: vec![],
                    w: 2. * r,
                    h: 2. * r,
                }];
            }
            let v: Vec<P> = serde_json::from_value(p["vertices"].clone()).unwrap();
            let mut a = 0.;
            if align {
                let mut min = f64::INFINITY;
                for (u, t) in v.iter().zip(v.iter().cycle().skip(1)) {
                    let angle = -(u[1] - t[1]).atan2(u[0] - t[0]);
                    let b = shape(&v, angle);
                    if b.w * b.h < min {
                        min = b.w * b.h;
                        a = angle;
                    }
                }
            }
            vec![shape(&v, a), shape(&v, a + std::f64::consts::FRAC_PI_2)]
        })
        .collect()
}
// At the lowest feasible y an item rests on the bottom edge or the top of a box.
// Sweep occupied x intervals from left to right at each such height.
fn place(
    boxes: &[Rect],
    ys: &[f64],
    shapes: &[Shape],
    width: f64,
    height: f64,
) -> Option<(f64, f64, usize)> {
    for &y in ys {
        let mut best = None;
        for (o, b) in shapes.iter().enumerate() {
            if y + b.h > height || b.w > width {
                continue;
            }
            let mut x = 0.;
            for r in boxes {
                if r.x >= x + b.w + GAP {
                    break;
                }
                if y < r.y + r.h + GAP && r.y < y + b.h + GAP {
                    x = f64::max(x, r.x + r.w + GAP);
                    if x + b.w > width {
                        break;
                    }
                }
            }
            if x + b.w <= width && best.is_none_or(|(u, _, _)| x < u) {
                best = Some((x, y, o));
            }
        }
        if best.is_some() {
            return best;
        }
    }
    None
}
fn pack(
    b: &Bank,
    order: &[usize],
    limit: usize,
    width: f64,
    height: f64,
    deadline: Instant,
) -> (usize, Vec<Rect>) {
    let mut boxes = Vec::<Rect>::new();
    let mut ys = vec![0.];
    for set in 1..=limit {
        for &k in order {
            let pos = if Instant::now() < deadline {
                place(&boxes, &ys, &b[k], width, height)
            } else {
                None
            };
            let Some((x, y, o)) = pos else {
                boxes.retain(|r| r.set < set);
                return (set - 1, boxes);
            };
            let sh = &b[k][o];
            let top = y + sh.h + GAP;
            if let Err(i) = ys.binary_search_by(|t| t.total_cmp(&top)) {
                ys.insert(i, top);
            }
            let i = boxes.partition_point(|r| r.x < x);
            boxes.insert(
                i,
                Rect {
                    k,
                    o,
                    x,
                    y,
                    w: sh.w,
                    h: sh.h,
                    set,
                },
            );
        }
    }
    (limit, boxes)
}
fn render(parts: &[Value], bank: &Bank, boxes: &[Rect]) -> Value {
    let rows: Vec<_> = boxes
        .iter()
        .map(|r| {
            let mut row = json!({"piece_id":parts[r.k]["id"],"set_id":r.set});
            let sh = &bank[r.k][r.o];
            if sh.p.is_empty() {
                row["center"] = json!([r.x + r.w / 2., r.y + r.h / 2.]);
            } else {
                row["vertices"] = json!(
                    sh.p.iter()
                        .map(|v| [v[0] + r.x, v[1] + r.y])
                        .collect::<Vec<P>>()
                );
            }
            row
        })
        .collect();
    json!({"placements":rows})
}
fn order(parts: &[Value]) -> Vec<usize> {
    parts
        .iter()
        .enumerate()
        .flat_map(|(k, p)| std::iter::repeat_n(k, p["quantity"].as_u64().unwrap() as usize))
        .collect()
}
pub fn baseline(parts: &[Value], upper: usize, end: Instant) -> (usize, Value) {
    let b = bank(parts, false);
    let mut seq = order(parts);
    seq.sort_by(|&a, &d| (b[d][0].w * b[d][0].h).total_cmp(&(b[a][0].w * b[a][0].h)));
    let (n, rows) = pack(&b, &seq, upper, 6000., 1500., end);
    (n, render(parts, &b, &rows))
}
pub fn crystal(
    parts: &[Value],
    mut best: usize,
    upper: usize,
    end: Instant,
) -> Option<(usize, Value)> {
    let b = bank(parts, true);
    let mut seq = order(parts);
    let mut winner = None;
    for rule in 0..3 {
        seq.sort_by_cached_key(|&k| {
            let s = &b[k][0];
            -(match rule {
                0 => s.w * s.h,
                1 => s.w.max(s.h),
                _ => s.w.min(s.h),
            } * 1000.) as i64
        });
        for size in 1..=2 {
            for cols in 1..=upper.min(80) / size {
                if Instant::now() >= end || best == upper {
                    return winner;
                }
                let width = (6000. + GAP) / cols as f64 - GAP;
                let (count, tile) = pack(&b, &seq, size, width, 1500., end);
                if count != size {
                    continue;
                }
                let dx = tile.iter().map(|r| r.x + r.w).fold(0., f64::max) + GAP;
                let dy = tile.iter().map(|r| r.y + r.h).fold(0., f64::max) + GAP;
                let nx = ((6000. + GAP) / dx + 1e-10).floor() as usize;
                let ny = ((1500. + GAP) / dy + 1e-10).floor() as usize;
                let n = nx * ny * size;
                if n <= best || n > upper {
                    continue;
                }
                let mut layout = Vec::new();
                for j in 0..ny {
                    for i in 0..nx {
                        for r in &tile {
                            layout.push(Rect {
                                x: r.x + i as f64 * dx,
                                y: r.y + j as f64 * dy,
                                set: r.set + size * (j * nx + i),
                                ..*r
                            });
                        }
                    }
                }
                best = n;
                winner = Some((n, render(parts, &b, &layout)));
            }
        }
    }
    winner
}
