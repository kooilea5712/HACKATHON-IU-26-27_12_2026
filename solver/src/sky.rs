// Layout of each profile: height, mean left, mean right, roughness,
// peak right, left samples, right samples. All distances in mm.
fn choose(
    f: &[f64],
    mut data: &[f64],
    prefix: &mut [f64],
    tv: &mut [f64],
    w: f64,
    smooth: f64,
    balance: f64,
) -> Option<(usize, usize, f64, usize)> {
    prefix[0] = 0.;
    tv[0] = 0.;
    for (j, &v) in f.iter().enumerate() {
        prefix[j + 1] = prefix[j] + v;
        tv[j + 1] = tv[j] + if j == 0 { 0. } else { (v - f[j - 1]).abs() };
    }
    let mut best = f64::INFINITY;
    let mut candidate = None;
    let mut i = 0;
    let mut pos = 0;
    while !data.is_empty() {
        if data.len() < 5 {
            return None;
        }
        let h = data[0] as usize;
        if h == 0 || h > f.len() || data.len() < 5 + 2 * h {
            return None;
        }
        let l = &data[5..5 + h];
        let r = &data[5 + h..5 + 2 * h];
        for (a, span) in f.windows(h).enumerate() {
            let end = a + h;
            let avg = (prefix[end] - prefix[a]) / h as f64;
            let mut offset = data[2] + w * (data[1] - avg) + balance * (data[4] - data[2]);
            let mut old = tv[end] - tv[a + 1];
            if a > 0 {
                old += (f[a] - f[a - 1]).abs();
            }
            if end < f.len() {
                old += (f[end - 1] - f[end]).abs();
            }
            offset += smooth * (data[3] - old);
            let limit = (best - offset) / (1. + w);
            // Three cheap lower bounds before computing the exact maximum.
            if limit <= 0.
                || span[0] - l[0] >= limit
                || span[h - 1] - l[h - 1] >= limit
                || span[h / 2] - l[h / 2] >= limit
            {
                continue;
            }
            let x = separation(span, l);
            if x >= limit {
                continue;
            }
            let mut score = offset + x * (1. + w);
            if a > 0 {
                score += smooth * (x + r[0] - f[a - 1]).abs();
            }
            if end < f.len() {
                score += smooth * (x + r[h - 1] - f[end]).abs();
            }
            if score < best {
                best = score;
                candidate = Some((i, a, x, pos));
            }
        }
        pos += 5 + 2 * h;
        data = &data[5 + 2 * h..];
        i += 1;
    }
    candidate
}
// SSE2 is available on every x86-64 target. Load only complete blocks.
#[inline(always)]
#[cfg(target_arch = "x86_64")]
fn separation(a: &[f64], b: &[f64]) -> f64 {
    use core::arch::x86_64::*;
    let n = a.len().min(b.len());
    let mut i = 0;
    let mut ans;
    unsafe {
        let mut u = _mm_setzero_pd();
        let mut v = u;
        while i + 4 <= n {
            let p = a.as_ptr().add(i);
            let q = b.as_ptr().add(i);
            u = _mm_max_pd(u, _mm_sub_pd(_mm_loadu_pd(p), _mm_loadu_pd(q)));
            v = _mm_max_pd(
                v,
                _mm_sub_pd(_mm_loadu_pd(p.add(2)), _mm_loadu_pd(q.add(2))),
            );
            i += 4;
        }
        let z = _mm_max_pd(u, v);
        ans = _mm_cvtsd_f64(_mm_max_pd(z, _mm_unpackhi_pd(z, z)));
    }
    while i < n {
        let t = a[i] - b[i];
        if t > ans {
            ans = t;
        }
        i += 1;
    }
    ans
}

use jagua_rs::{
    geometry::DTransformation,
    probs::spp::entities::{SPInstance, SPPlacement, SPProblem},
};
use rand::{RngExt, SeedableRng, rngs::Xoshiro256PlusPlus};
use sparrow::{
    consts::LBF_SAMPLE_CONFIG,
    eval::{lbf_evaluator::LBFEvaluator, sample_eval::SampleEval},
    sample::search::search_placement,
};

struct Bank {
    data: Vec<f64>,
    poses: Vec<(f64, f64, f64)>,
}
const STEP: f64 = 2.;
fn build(ins: &SPInstance, k: usize) -> Bank {
    let points = ins.item(k).shape_cd().vertices();
    let mut data = vec![];
    let mut poses = vec![];
    let mut angles = vec![0.];
    let mut edges = vec![];
    for (p, q) in points.iter().zip(points.iter().cycle().skip(1)) {
        let (x, y) = ((q.0 - p.0) as f64, (q.1 - p.1) as f64);
        edges.push((x.hypot(y), -y.atan2(x).to_degrees()));
    }
    edges.sort_by(|a, b| b.0.total_cmp(&a.0));
    angles.extend(edges.iter().take(4).map(|p| p.1));
    angles.extend([
        1.5, -1.5, 3., -3., 5., -5., 8., -8., 12., -12., 15., -15., 10., -10.,
    ]);
    for angle in angles {
        for j in 0..4 {
            let a = (angle + 90. * j as f64).to_radians();
            let (s, c) = a.sin_cos();
            let v: Vec<_> = points
                .iter()
                .map(|p| {
                    (
                        c * p.0 as f64 - s * p.1 as f64,
                        s * p.0 as f64 + c * p.1 as f64,
                    )
                })
                .collect();
            let ymin = v.iter().map(|p| p.1).fold(f64::INFINITY, f64::min);
            let ymax = v.iter().map(|p| p.1).fold(f64::NEG_INFINITY, f64::max);
            let xmin = v.iter().map(|p| p.0).fold(f64::INFINITY, f64::min);
            let h = ((ymax - ymin + 0.02) / STEP).ceil() as usize;
            if h > 749 {
                continue;
            }
            let mut l = vec![f64::INFINITY; h];
            let mut r = vec![0f64; h];
            for (&(x, y), &(u, z)) in v.iter().zip(v.iter().cycle().skip(1)) {
                let y = y - ymin + 0.01;
                let z = z - ymin + 0.01;
                for i in (y.min(z) / STEP) as usize..=((y.max(z) / STEP) as usize).min(h - 1) {
                    let (b, e) = (i as f64 * STEP, (i + 1) as f64 * STEP);
                    let (t1, t2) = if y == z {
                        (0., 1.)
                    } else {
                        (
                            ((b - y) / (z - y)).clamp(0., 1.),
                            ((e - y) / (z - y)).clamp(0., 1.),
                        )
                    };
                    let x1 = x + (u - x) * t1 - xmin;
                    let x2 = x + (u - x) * t2 - xmin;
                    l[i] = l[i].min(x1.min(x2));
                    r[i] = r[i].max(x1.max(x2) + 0.02);
                }
            }
            poses.push((a, -xmin + 0.01, -ymin + 0.01));
            data.extend([
                h as f64,
                l.iter().sum::<f64>() / h as f64,
                r.iter().sum::<f64>() / h as f64,
                r.windows(2).map(|p| (p[1] - p[0]).abs()).sum(),
                r.iter().copied().fold(0., f64::max),
            ]);
            data.extend(l);
            data.extend(r);
        }
    }
    Bank { data, poses }
}
pub fn construct(ins: SPInstance, seed: u64) -> Option<SPProblem> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let mut keys: Vec<_> = (0..ins.items.len()).collect();
    keys.sort_by(|&a, &b| ins.item(b).area().total_cmp(&ins.item(a).area()));
    let largest = ins.item(keys[0]).area();
    let banks: Vec<_> = (0..keys.len()).map(|k| build(&ins, k)).collect();
    if banks.iter().any(|b| b.poses.is_empty()) {
        return None;
    }
    use rayon::prelude::*;
    let mut top = vec![];
    let mut deferred = vec![];
    let mut beam = vec![(0., vec![0.; 749], vec![])];
    for &k in &keys {
        let area = ins.item(k).area();
        if area < largest * 0.12 {
            deferred.push(k);
            continue;
        }
        let bank = &banks[k];
        let mut cuts = vec![];
        let mut ranges = vec![];
        let mut end = 0;
        for i in 0..bank.poses.len() {
            if i % 4 == 0 {
                ranges.push((end, i));
            }
            end += 5 + 2 * bank.data[end] as usize;
            if [3, 7, 19, 43, 59].contains(&i) {
                cuts.push(end);
            }
        }
        ranges.push((end, bank.poses.len()));
        cuts.push(end);
        let mut pool: Vec<_> = (0..300usize)
            .into_par_iter()
            .map(|t| {
                let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed + t as u64 + 1000 * k as u64);
                let (_, mut f, mut plan) = beam[t % beam.len()].clone();
                let mut pref = vec![0.; 750];
                let mut tv = pref.clone();
                let wt = [0.4, 1., 2., 4., 8., 16., 32.][rng.random_range(0..7)];
                let sm = [0., 0.02, 0.1, 0.5, 1., 2.][rng.random_range(0..6)];
                let bal = [0., 0.5, 1.][rng.random_range(0..3)];
                let g = rng.random_range(0..ranges.len() - 1);
                let (off, base, stop) = if t < 140 {
                    (0, 0, cuts[rng.random_range(0..cuts.len())])
                } else {
                    (ranges[g].0, ranges[g].1, ranges[g + 1].0)
                };
                let data = &bank.data[off..stop];
                for _ in 0..ins.item_qty(k) {
                    let (idx, y, x, pos) =
                        choose(&f, data, &mut pref, &mut tv, wt, sm, bal).unwrap();
                    let h = data[pos] as usize;
                    for j in 0..h {
                        f[y + j] = x + data[pos + 5 + h + j];
                    }
                    let (a, u, v) = bank.poses[base + idx];
                    plan.push((
                        k,
                        DTransformation::new(
                            a as f32,
                            ((x + u + 0.6) as f32, (y as f64 * STEP + v + 0.6) as f32),
                        ),
                    ));
                }
                let width = f.iter().copied().fold(0., f64::max);
                let mean = f.iter().sum::<f64>() / 749.;
                let cost = if keys
                    .iter()
                    .any(|&j| ins.item(j).area() < area && ins.item(j).area() >= largest * 0.12)
                {
                    0.1 * width + 0.9 * mean
                } else {
                    0.8 * width + 0.2 * mean
                };
                (cost, f, plan)
            })
            .collect();
        pool.sort_by(|a, b| a.0.total_cmp(&b.0));
        pool.dedup_by(|a, b| (a.0 - b.0).abs() < 0.01);
        pool.truncate(8);
        println!("stage {k} cost {:.1}", pool[0].0);
        beam = pool;
    }
    for (_, f, plan) in beam {
        let width = f.iter().copied().fold(0., f64::max);
        top.push((width, plan, deferred.clone()));
    }
    top.sort_by(|a, b| a.0.total_cmp(&b.0));
    let mut best = None;
    let mut record = f32::INFINITY;
    for (width, plan, mut deferred) in top.into_iter().take(4) {
        let mut prob = SPProblem::new(ins.clone()).unwrap();
        prob.change_strip_width(width as f32 + 160.).unwrap();
        for (item_idx, d_transf) in plan {
            prob.place_item(SPPlacement { item_idx, d_transf });
        }
        if seed.is_multiple_of(4) {
            deferred.clear();
        }
        deferred.sort_by(|&a, &b| ins.item(b).area().total_cmp(&ins.item(a).area()));
        for k in deferred {
            let item = ins.item(k);
            for _ in 0..ins.item_qty(k) {
                loop {
                    let lay = prob.layout();
                    let mut cfg = LBF_SAMPLE_CONFIG;
                    cfg.n_container_samples = 1600;
                    if let (Some((d_transf, SampleEval::Clear { .. })), _) = search_placement(
                        lay,
                        item,
                        None,
                        LBFEvaluator::new(lay, item),
                        cfg,
                        &mut rng,
                    ) {
                        prob.place_item(SPPlacement {
                            item_idx: k,
                            d_transf,
                        });
                        break;
                    }
                    prob.change_strip_width(prob.strip_width() + 100.).unwrap();
                }
            }
        }
        prob.fit_strip().unwrap();
        println!("sky {width:.2} filled {:.2}", prob.strip_width());
        if prob.strip_width() < record && prob.layout().is_collision_free() {
            record = prob.strip_width();
            best = Some(prob);
        }
    }
    best
}

pub fn finish(prob: &mut SPProblem, seed: u64) -> bool {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let ins = prob.instance().clone();
    let mut keys: Vec<_> = (0..ins.items.len()).collect();
    keys.sort_by(|&a, &b| ins.item(b).area().total_cmp(&ins.item(a).area()));
    for k in keys {
        let item = ins.item(k);
        for _ in 0..prob.item_demand_qtys()[k] {
            let lay = prob.layout();
            let mut cfg = LBF_SAMPLE_CONFIG;
            cfg.n_container_samples = 5000;
            if let (Some((d_transf, SampleEval::Clear { .. })), _) =
                search_placement(lay, item, None, LBFEvaluator::new(lay, item), cfg, &mut rng)
            {
                prob.place_item(SPPlacement {
                    item_idx: k,
                    d_transf,
                });
            } else {
                use sparrow::eval::sep_evaluator::SeparationEvaluator;
                use sparrow::quantify::tracker::CollisionTracker;
                let pk = prob.place_item(SPPlacement {
                    item_idx: k,
                    d_transf: DTransformation::new(0., (3000., 750.)),
                });
                let ct = CollisionTracker::new(prob.layout());
                let lay = prob.layout();
                let eval = SeparationEvaluator::new(lay, item, pk, &ct);
                cfg.n_container_samples = 3000;
                cfg.n_coord_descents = 6;
                let (Some((dt, _)), _) = search_placement(lay, item, Some(pk), eval, cfg, &mut rng)
                else {
                    return false;
                };
                prob.remove_item(pk);
                prob.place_item(SPPlacement {
                    item_idx: k,
                    d_transf: dt,
                });
            }
        }
    }
    true
}

#[cfg(not(target_arch = "x86_64"))]
fn separation(a: &[f64], b: &[f64]) -> f64 {
    a.iter().zip(b).map(|(x, y)| x - y).fold(0., f64::max)
}
