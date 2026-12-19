use super::*;
use validate::validate;

fn mixed() -> Vec<Value> {
    vec![
        json!({"id":"L","quantity":1,"vertices":[[0,0],[10,0],[10,2],[2,2],[2,10],[0,10]]}),
        json!({"id":"C","quantity":1,"radius":2}),
    ]
}
fn inside(x: f64) -> Value {
    json!({"placements":[{"piece_id":"L","set_id":1,"vertices":mixed()[0]["vertices"]},{"piece_id":"C","set_id":1,"center":[x,5]}]})
}
#[test]
fn concavity_edge_and_exact_gap() {
    assert_eq!(validate(&mixed(), &inside(5.)), Some(1));
    assert_eq!(validate(&mixed(), &inside(4.999)), None);
    assert_eq!(validate(&mixed(), &inside(6000.)), None);
}
#[test]
fn incomplete_and_reflected() {
    let mut v = inside(5.);
    v["placements"][0]["vertices"] = json!([[10, 0], [0, 0], [0, 2], [8, 2], [8, 10], [10, 10]]);
    assert_eq!(validate(&mixed(), &v), None);
    v = inside(5.);
    v["placements"][0]["vertices"].as_array_mut().unwrap().pop();
    assert_eq!(validate(&mixed(), &v), None);
    v = inside(5.);
    v["placements"][1]["set_id"] = json!(2);
    assert_eq!(validate(&mixed(), &v), None);
}
#[test]
fn circles() {
    let parts = vec![json!({"id":"o","radius":2,"quantity":2})];
    let mut v = json!({"placements":[{"set_id":1,"piece_id":"o","center":[2,2]},{"set_id":1,"piece_id":"o","center":[7,2]}]});
    assert_eq!(validate(&parts, &v), Some(1));
    v["placements"][1]["center"] = json!([6.99, 2]);
    assert_eq!(validate(&parts, &v), None);
}
#[test]
fn no_fit() {
    let parts = vec![json!({"id":"o","radius":751,"quantity":1})];
    let (n, v) = cluster::baseline(&parts, 5, Instant::now() + Duration::from_secs(1));
    assert_eq!(n, 0);
    assert_eq!(validate(&parts, &v), Some(0));
}
#[test]
fn example_bound() {
    let p = vec![
        json!({"id":"R1","quantity":2,"vertices":[[0,0],[60,0],[60,80],[0,80]]}),
        json!({"id":"C1","radius":50,"quantity":1}),
    ];
    assert_eq!(upper_bound(&p, area(&p)), 503);
}
#[test]
fn incumbent_survives_bad_or_late_candidate() {
    let p = mixed();
    let (tx, rx) = mpsc::channel();
    let mut s = Search {
        parts: &p,
        tx,
        best: 0,
        limit: Instant::now() + Duration::from_secs(2),
    };
    s.offer((1, inside(5.)), "ok");
    s.offer((2, inside(4.)), "invalid");
    s.limit = Instant::now();
    s.offer((3, inside(5.)), "late");
    assert_eq!(s.best, 1);
    assert_eq!(rx.try_iter().count(), 1);
}
#[test]
fn polygon_gap_and_rotation() {
    let p = vec![json!({"id":"A","quantity":2,"vertices":[[0,0],[4,0],[4,2],[0,2]]})];
    let mut v = json!({"placements":[{"set_id":1,"piece_id":"A","vertices":p[0]["vertices"]},{"set_id":1,"piece_id":"A","vertices":[[7,0],[7,4],[5,4],[5,0]]}]});
    assert_eq!(validate(&p, &v), Some(1));
    v["placements"][1]["vertices"] = json!([[6, 0], [6, 4], [4, 4], [4, 0]]);
    assert_eq!(validate(&p, &v), None);
}
#[test]
fn blf_and_repeated_tile_keep_complete_sets() {
    let parts = vec![json!({"id":"a","quantity":2,"vertices":[[0,0],[500,0],[500,400],[0,400]]})];
    let end = Instant::now() + Duration::from_secs(3);
    let (n, base) = cluster::baseline(&parts, 22, end);
    assert!(n > 0);
    assert_eq!(validate(&parts, &base), Some(n));
    let (m, tiles) = cluster::crystal(&parts, 0, 22, end).unwrap();
    assert!(m > 2);
    assert_eq!(validate(&parts, &tiles), Some(m));
}
#[test]
fn check_roundtrip_mixed() {
    let parts = vec![
        json!({"id":"a","quantity":1,"vertices":[[0,0],[500,0],[500,400],[0,400]]}),
        json!({"id":"c","quantity":1,"radius":175}),
    ];
    let (n, v) = cluster::baseline(&parts, 14, Instant::now() + Duration::from_secs(2));
    assert!(n > 0);
    let parsed = serde_json::from_slice(&encode(&v)).unwrap();
    assert_eq!(validate(&parts, &parsed), Some(n));
}
