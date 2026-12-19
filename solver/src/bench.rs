use crate::{cluster, validate};
use rayon::prelude::*;
use serde_json::Value;
use std::{
    fs,
    time::{Duration, Instant},
};
pub fn run(dir: &str, file: &str) {
    let start = Instant::now();
    let mut paths: Vec<_> = fs::read_dir(dir)
        .unwrap()
        .map(|p| p.unwrap().path())
        .filter(|p| p.extension().is_some_and(|s| s == "json"))
        .collect();
    paths.sort();
    assert!(!paths.is_empty());
    let stats: Vec<_> = paths
        .par_iter()
        .map(|p| {
            let data: Value = serde_json::from_slice(&fs::read(p).unwrap()).unwrap();
            let parts = data["pieces"].as_array().unwrap();
            let area = crate::area(parts);
            let upper = crate::upper_bound(parts, area);
            let now = Instant::now();
            let end = now + Duration::from_secs(100);
            let (n, base) = cluster::baseline(parts, upper, end);
            let verify = |value: &Value, expected| {
                let parsed = serde_json::from_slice(&crate::encode(value)).unwrap();
                assert_eq!(
                    validate::validate(parts, &parsed),
                    Some(expected),
                    "{}",
                    p.display()
                );
            };
            verify(&base, n);
            let ms = now.elapsed().as_secs_f64() * 1000.;
            let next = Instant::now();
            let (m, sol) = cluster::crystal(parts, n, upper, end).unwrap_or((n, base));
            verify(&sol, m);
            (
                p.file_name().unwrap().to_string_lossy().to_string(),
                n,
                m,
                ms,
                next.elapsed().as_secs_f64() * 1000.,
                area,
            )
        })
        .collect();
    let mut out = String::from(
        "sample,blf_n,crystal_n,blf_ms,crystal_extra_ms,blf_wa_mm2,crystal_wa_mm2,blf_valid,crystal_valid\n",
    );
    for (id, n, m, t, u, area) in &stats {
        out += &format!(
            "{id},{n},{m},{t:.3},{u:.3},{:.6},{:.6},true,true\n",
            9000000. - *n as f64 * area,
            9000000. - *m as f64 * area
        );
    }
    fs::write(file, out).unwrap();
    println!(
        "files={} blf={} crystal={} improved={} seconds={:.3}",
        stats.len(),
        stats.iter().map(|a| a.1).sum::<usize>(),
        stats.iter().map(|a| a.2).sum::<usize>(),
        stats.iter().filter(|a| a.2 > a.1).count(),
        start.elapsed().as_secs_f64()
    );
}
