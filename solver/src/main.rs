mod bench;
mod cluster;
mod sky;
mod validate;
use jagua_rs::{
    io::import::Importer,
    probs::spp::{
        entities::SPSolution,
        io::{self, ext_repr::ExtSPInstance},
    },
};
use rand::{SeedableRng, rngs::Xoshiro256PlusPlus as Rng};
use serde_json::{Value, json};
use sparrow::{
    config::DEFAULT_SPARROW_CONFIG,
    consts::LBF_SAMPLE_CONFIG,
    optimizer::{lbf::LBFBuilder, separator::Separator},
    util::{listener::DummySolListener, terminator::BasicTerminator},
};
use std::{
    env, fs,
    time::{Duration, Instant},
};
type P = [f64; 2];
use serde::Serialize;
use std::sync::mpsc::{self, Sender};
struct Precision;
impl serde_json::ser::Formatter for Precision {
    fn write_f64<W: std::io::Write + ?Sized>(&mut self, w: &mut W, v: f64) -> std::io::Result<()> {
        write!(w, "{v:.12}")
    }
}
fn encode(value: &Value) -> Vec<u8> {
    let mut bytes = vec![];
    value
        .serialize(&mut serde_json::Serializer::with_formatter(
            &mut bytes, Precision,
        ))
        .unwrap();
    bytes
}
fn area(parts: &[Value]) -> f64 {
    parts
        .iter()
        .map(|p| {
            let a = if let Some(r) = p["radius"].as_f64() {
                std::f64::consts::PI * r * r
            } else {
                let pts: Vec<P> = serde_json::from_value(p["vertices"].clone()).unwrap();
                pts.iter()
                    .zip(pts.iter().cycle().skip(1))
                    .map(|(x, y)| x[0] * y[1] - x[1] * y[0])
                    .sum::<f64>()
                    .abs()
                    / 2.
            };
            a * p["quantity"].as_f64().unwrap()
        })
        .sum()
}
// A radius-0.5 expansion keeps interiors disjoint. For a concave polygon
// each slice across the longer axis gains at least 1 mm, plus two end caps.
// This lower bound avoids overstating the area of a self-overlapping offset.
fn upper_bound(parts: &[Value], area: f64) -> usize {
    let pi = std::f64::consts::PI;
    let extra: f64 = parts
        .iter()
        .map(|p| {
            let gain = if let Some(r) = p["radius"].as_f64() {
                pi * (r + 0.25)
            } else {
                let v: Vec<P> = serde_json::from_value(p["vertices"].clone()).unwrap();
                let mut perimeter = 0.;
                let mut convex = true;
                for i in 0..v.len() {
                    let [a, b] = v[i];
                    let [c, d] = v[(i + 1) % v.len()];
                    let [x, y] = v[(i + 2) % v.len()];
                    perimeter += (c - a).hypot(d - b);
                    convex &= (c - a) * (y - d) >= (d - b) * (x - c);
                }
                let span = [0, 1]
                    .into_iter()
                    .map(|d| {
                        v.iter().map(|q| q[d]).fold(f64::NEG_INFINITY, f64::max)
                            - v.iter().map(|q| q[d]).fold(f64::INFINITY, f64::min)
                    })
                    .fold(0., f64::max);
                (if convex { 0.5 * perimeter } else { span }) + pi * 0.25
            };
            gain * p["quantity"].as_f64().unwrap()
        })
        .sum();
    ((9000000. / area).min(6001. * 1501. / (area + extra)) + 1e-9).floor() as usize
}
fn main() {
    let start = Instant::now();
    let mut args: Vec<_> = env::args().skip(1).collect();
    let mode = match args.first().map(String::as_str) {
        Some("blf" | "crystal" | "solve" | "bench" | "check") => args.remove(0),
        _ => "solve".into(),
    };
    if args.len() < 2 {
        eprintln!(
            "fabric_rs [solve|blf|crystal] input.json output.json [seconds] [target] [seed]\nfabric_rs bench directory report.csv\nfabric_rs check input.json output.json"
        );
        std::process::exit(2);
    }
    rayon::ThreadPoolBuilder::new()
        .num_threads(4)
        .build_global()
        .unwrap();
    if mode == "bench" {
        bench::run(&args[0], &args[1]);
        return;
    }
    let data: Value = serde_json::from_slice(&fs::read(&args[0]).unwrap()).unwrap();
    assert_eq!(
        (data["L"].as_u64(), data["W"].as_u64()),
        (Some(6000), Some(1500))
    );
    let parts = data["pieces"].as_array().unwrap().clone();
    let area = area(&parts);
    assert!(area > 0.);
    if mode == "check" {
        let answer = serde_json::from_slice(&fs::read(&args[1]).unwrap()).unwrap();
        match validate::validate(&parts, &answer) {
            Some(n) => println!("OK n={n} WA={:.6}", 9000000. - n as f64 * area),
            None => {
                eprintln!("Invalid layout");
                std::process::exit(1)
            }
        }
        return;
    }
    if let Ok(dst) = fs::canonicalize(&args[1]) {
        assert_ne!(fs::canonicalize(&args[0]).unwrap(), dst);
    }
    let secs = args
        .get(2)
        .map_or(45u64, |v| v.parse().unwrap())
        .clamp(1, 105);
    let seed = args.get(4).map_or(64u64, |v| v.parse().unwrap());
    let fixed = args.get(3).map(|v| v.parse::<usize>().unwrap());
    let limit = start + Duration::from_secs(secs);
    let (tx, rx) = mpsc::channel();
    // The output thread owns only serialized, rechecked candidates. A slow
    // third-party call cannot delay the deadline or displace a valid result.
    std::thread::spawn(move || {
        let upper = upper_bound(&parts, area);
        println!("upper_bound={upper}");
        let mut search = Search {
            parts: &parts,
            tx,
            best: 0,
            limit,
        };
        search.offer(cluster::baseline(&parts, upper, limit), "blf");
        if mode == "blf" || search.best == upper {
            return;
        }
        if let Some(c) = cluster::crystal(&parts, search.best, upper, limit) {
            search.offer(c, "crystal");
        }
        if mode == "crystal" || search.best == upper {
            return;
        }
        let mut n = fixed.unwrap_or_else(|| {
            ((0.82 * 9000000. / area).floor() as usize)
                .min(upper)
                .max(search.best + 1)
        });
        // If the initial estimate is too ambitious, retry closer to the incumbent.
        while n > search.best && n <= upper && Instant::now() < limit {
            let end = if n > search.best + 1 && fixed.is_none() {
                limit.min(Instant::now() + Duration::from_secs(22))
            } else {
                limit
            };
            search.offer(attempt(&parts, n, seed, start, end), "separate");
            if fixed.is_some() || Instant::now() + Duration::from_secs(3) >= limit {
                break;
            }
            if search.best >= n || n > search.best + 1 {
                n = search.best + 1;
            } else {
                break;
            }
        }
    });
    let mut best = 0;
    let mut chosen = encode(&json!({"placements":[]}));
    while let Ok((count, bytes)) = rx.recv_timeout(limit.saturating_duration_since(Instant::now()))
    {
        best = count;
        chosen = bytes;
    }
    fs::write(&args[1], chosen).unwrap();
    println!(
        "RESULT n={best} usage={:.6}% WA={:.6} elapsed={:.3}",
        best as f64 * area / 90000.,
        9000000. - best as f64 * area,
        start.elapsed().as_secs_f64()
    );
}
struct Search<'a> {
    parts: &'a [Value],
    tx: Sender<(usize, Vec<u8>)>,
    best: usize,
    limit: Instant,
}
impl Search<'_> {
    fn offer(&mut self, (n, value): (usize, Value), stage: &str) {
        if n <= self.best || Instant::now() >= self.limit {
            return;
        }
        let bytes = encode(&value);
        let parsed = serde_json::from_slice(&bytes).unwrap();
        if validate::validate(self.parts, &parsed) == Some(n) {
            self.best = n;
            let _ = self.tx.send((n, bytes));
            println!("accepted {stage} n={n}");
        } else {
            eprintln!("Rejected invalid {stage} result");
        }
    }
}
// Circumscribed polygon for search only. The checker uses the exact radius.
fn outline(p: &Value) -> Value {
    if let Some(radius) = p["radius"].as_f64() {
        let half = std::f64::consts::PI / 48.;
        let r = radius / half.cos();
        json!(
            (0..48)
                .map(|i| {
                    let a = 2. * half * i as f64;
                    [r * a.cos(), r * a.sin()]
                })
                .collect::<Vec<_>>()
        )
    } else {
        p["vertices"].clone()
    }
}
fn attempt(pieces: &[Value], n: usize, seed: u64, start: Instant, end: Instant) -> (usize, Value) {
    let (l, w) = (6000., 1500.);
    let items: Vec<_> = pieces
        .iter()
        .enumerate()
        .map(|(i, p)| {
            json!({
             "id":i,
             "demand":n*p["quantity"].as_u64().unwrap() as usize,
             "orientation":{"rotation":{"mode":"continuous"}},
             "shape":{"type":"simple_polygon","data":outline(p)}
            })
        })
        .collect();
    let ext: ExtSPInstance = serde_json::from_value(
        json!({"name":"fabric","strip_height":w,"min_item_separation":1.04,"items":items}),
    )
    .unwrap();
    let cfg = DEFAULT_SPARROW_CONFIG;
    let importer = Importer::new(cfg.cde_config, Some(0.0004), None);
    let Ok(instance) = io::import_instance(&importer, &ext) else {
        return (0, json!({"placements":[]}));
    };
    let prob = if seed.is_multiple_of(2) {
        let Some(prob) = sky::construct(instance, seed) else {
            return (0, json!({"placements":[]}));
        };
        prob
    } else {
        let Ok(builder) = LBFBuilder::new(instance, Rng::seed_from_u64(seed), LBF_SAMPLE_CONFIG)
        else {
            return (0, json!({"placements":[]}));
        };
        let Ok(placed) = builder.construct() else {
            return (0, json!({"placements":[]}));
        };
        placed.prob
    };
    let mut sc = cfg.expl_cfg.separator_config;
    sc.n_workers = 3;
    sc.iter_no_imprv_limit = 34;
    sc.strike_limit = 1;
    sc.sample_config.n_container_samples = 15;
    sc.sample_config.n_focussed_samples = 8;
    sc.sample_config.n_coord_descents = 2;
    let mut sep = Separator::new(prob, Rng::seed_from_u64(seed + 1), sc);
    let mut sol = sep.prob.save();
    // Only accept a shorter strip when the separator resolves every collision.
    let mut step = 0.0025_f32;
    println!(
        "initial n={n} width={} t={:?}",
        sol.strip().width,
        start.elapsed()
    );
    let mut iter = 0;
    while sol.strip().width > l as f32 && Instant::now() < end {
        let width = sol.strip().width;
        let next = (width * (1. - step)).max(l as f32);
        let split = width * (0.15 + 0.7 * ((iter * 37 + 50) % 100) as f32 / 100.);
        sep.change_strip_width(next, Some(split)).unwrap();
        let (new, tracker) = sep.separate(
            &BasicTerminator { timeout: Some(end) },
            &mut DummySolListener,
        );
        let loss = tracker.get_total_loss();
        println!(
            "width={next:.2} loss={loss:.4} t={:.3}",
            start.elapsed().as_secs_f64()
        );
        if loss == 0. {
            sol = new;
            step = (step * 1.18).min(0.007);
        } else {
            sep.rollback(&sol, None);
            step = (step * 0.55).max(0.001);
        }
        iter += 1;
    }
    if sol.strip_width() <= l as f32 {
        sep.prob.restore(&sol);
        sep.prob.change_strip_width(l as f32).unwrap();
        let filled = sky::finish(&mut sep.prob, seed);
        println!("all inserted {filled}");
        sc.iter_no_imprv_limit = 130;
        sc.strike_limit = 5;
        sc.sample_config.n_container_samples = 80;
        sc.sample_config.n_coord_descents = 3;
        let mut fill = Separator::new(sep.prob, Rng::seed_from_u64(seed + 2), sc);
        println!("fill loss {}", fill.ct.get_total_loss());
        let (candidate, ct) = fill.separate(
            &BasicTerminator { timeout: Some(end) },
            &mut DummySolListener,
        );
        println!("final loss {}", ct.get_total_loss());
        if ct.get_total_loss() == 0. {
            sol = candidate;
        }
    }
    save(&sol, start, pieces, l, w, n)
}
fn save(
    sol: &SPSolution,
    start: Instant,
    pieces: &[Value],
    l: f64,
    w: f64,
    n: usize,
) -> (usize, Value) {
    let result = io::export(sol, start);
    let mut groups = vec![vec![]; pieces.len()];
    for item in result.layout.placed_items {
        let i = item.item_id as usize;
        let t = item.transformation;
        assert!(!t.reflected);
        let (s, c) = (t.rotation as f64).to_radians().sin_cos();
        if pieces[i]["radius"].is_number() {
            groups[i].push(vec![[t.translation.0 as f64, t.translation.1 as f64]]);
            continue;
        }
        let points: Vec<P> = serde_json::from_value(pieces[i]["vertices"].clone()).unwrap();
        let q: Vec<P> = points
            .iter()
            .map(|[x, y]| {
                [
                    c * x - s * y + t.translation.0 as f64,
                    s * x + c * y + t.translation.1 as f64,
                ]
            })
            .collect();
        if q.iter()
            .all(|[x, y]| *x >= 0. && *x <= l && *y >= 0. && *y <= w)
        {
            groups[i].push(q);
        }
    }
    let count = groups
        .iter()
        .enumerate()
        .map(|(i, g)| g.len() / pieces[i]["quantity"].as_u64().unwrap() as usize)
        .min()
        .unwrap();
    let mut rows = vec![];

    for (i, group) in groups.iter().enumerate() {
        let qty = pieces[i]["quantity"].as_u64().unwrap() as usize;
        for (j, q) in group.iter().take(count * qty).enumerate() {
            let mut row = json!({"piece_id":pieces[i]["id"],"set_id":1+j/qty});
            if pieces[i]["radius"].is_number() {
                row["center"] = json!(q[0]);
            } else {
                row["vertices"] = json!(q);
            }
            rows.push(row);
        }
    }
    println!(
        "target={n} complete={count} width={} seconds={:.3}",
        result.strip_width,
        start.elapsed().as_secs_f64()
    );
    (count, json!({"placements":rows}))
}
#[cfg(test)]
mod tests;
