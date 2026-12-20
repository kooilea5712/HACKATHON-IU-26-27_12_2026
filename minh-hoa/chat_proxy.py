#!/usr/bin/env python3
"""Máy chủ cục bộ nhẹ cho trang web Tấm vải biết nói (minh-hoa/index.html).

Chức năng:
1. Phục vụ minh-hoa/index.html tại http://127.0.0.1:8000 (không cần framework web).
2. Giữ kín GEMINI_API_KEY trong file .env phía server (không bao giờ lộ lên trình duyệt hay git).
3. Cung cấp API POST /api/chat dùng SDK google-genai mới nhất (interactions.create) kèm:
   - Hệ thống chống bịa số 3 lớp (Grounded Fact Sheet + Numeric Guardrail + Offline Fallback).
   - Gắn nhãn bắt buộc "Nội dung do AI tạo" theo Luật Trí tuệ nhân tạo 134/2025/QH15.
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
AI_LABEL = "Nội dung do AI tạo"
DEFAULT_MODEL = "gemini-4-hydrogen"
VALID_SOLVER_MODES = ("blf", "crystal", "solve")


def find_solver_binary() -> Path | None:
    """Tìm file thực thi bộ giải Rust của Trung mà không cần copy mã solver/ sang nhánh web."""
    env_bin = os.environ.get("SOLVER_BIN", "").strip()
    if env_bin:
        p = Path(env_bin).expanduser()
        if p.is_file():
            return p

    names = ("fabric_rs.exe", "fabric_rs")
    search_dirs = (
        REPO_ROOT / "solver" / "target" / "release",
        REPO_ROOT / "solver" / "target" / "debug",
        HERE,
    )
    for d in search_dirs:
        for name in names:
            cand = d / name
            if cand.is_file():
                return cand
    return None


def run_solver(
    input_spec: dict[str, Any],
    mode: str = "crystal",
    seconds: int = 15,
    target: int | None = None,
    seed: int = 64,
    solver_bin: Path | None = None,
) -> dict[str, Any]:
    """Chạy bộ giải Rust của Trung trên input.json tạm và trả về solution.json."""
    binary = solver_bin or find_solver_binary()
    if binary is None or not binary.is_file():
        return {
            "ok": False,
            "error": (
                "Chưa tìm thấy file thực thi bộ giải Rust (fabric_rs.exe). "
                "Sau khi gộp nhánh trung/bo-giai vào main, hãy chạy `cargo build --release` trong thư mục solver/ "
                "hoặc khai báo đường dẫn SOLVER_BIN trong file .env."
            ),
            "solver_ready": False,
        }

    mode_clean = str(mode or "crystal").strip().lower()
    if mode_clean not in VALID_SOLVER_MODES:
        return {"ok": False, "error": f"Chế độ không hợp lệ: {mode_clean} (chỉ nhận blf, crystal, solve)."}

    if not isinstance(input_spec, dict) or not isinstance(input_spec.get("pieces"), list) or not input_spec["pieces"]:
        return {"ok": False, "error": "Dữ liệu đầu vào (input.json) phải có danh sách pieces không rỗng."}

    secs_clamped = max(1, min(105, int(seconds)))
    seed_int = max(0, int(seed))
    target_int = int(target) if (target is not None and str(target).strip() != "" and int(target) > 0) else None

    with tempfile.TemporaryDirectory(prefix="tf_solve_") as tmp_dir:
        tmp = Path(tmp_dir)
        in_path = tmp / "input.json"
        out_path = tmp / "solution.json"
        in_path.write_text(json.dumps(input_spec, ensure_ascii=False), encoding="utf-8")

        cmd = [str(binary), mode_clean, str(in_path), str(out_path)]
        if mode_clean == "solve":
            cmd.append(str(secs_clamped))
            if target_int is not None:
                cmd.append(str(target_int))
                cmd.append(str(seed_int))

        t0 = time.perf_counter()
        timeout_sec = (secs_clamped + 15) if mode_clean == "solve" else 30
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"Bộ giải vượt quá thời gian chờ ({timeout_sec} giây)."}
        except OSError as exc:
            return {"ok": False, "error": f"Không thể chạy bộ giải ({binary.name}): {exc}"}
        elapsed_ms = int(round((time.perf_counter() - t0) * 1000))

        if proc.returncode != 0 or not out_path.is_file():
            err_msg = (proc.stderr or proc.stdout or "").strip()
            return {
                "ok": False,
                "error": f"Bộ giải dừng với mã {proc.returncode}: {err_msg or 'không tạo được file lời giải'}",
                "elapsed_ms": elapsed_ms,
            }

        try:
            solution = json.loads(out_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return {"ok": False, "error": f"Không đọc được solution.json từ bộ giải: {exc}"}

        # Kiểm tra lại bằng chính lệnh `check` của bộ giải Trung (nếu hỗ trợ)
        check_ok: bool | None = None
        check_out = ""
        try:
            chk = subprocess.run(
                [str(binary), "check", str(in_path), str(out_path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                check=False,
            )
            check_ok = chk.returncode == 0
            check_out = (chk.stdout or chk.stderr or "").strip()
        except Exception:
            check_ok = None

        return {
            "ok": True,
            "mode": mode_clean,
            "elapsed_ms": elapsed_ms,
            "solution": solution,
            "solver_check_ok": check_ok,
            "solver_check_output": check_out,
            "solver_log": (proc.stdout or "").strip(),
            "solver_bin": binary.name,
        }

SAMPLE_QUESTIONS_10 = [
    "Sơ đồ này xếp được bao nhiêu bộ và diện tích vải thừa là bao nhiêu?",
    "Tỉ lệ sử dụng vải hiện tại đạt bao nhiêu phần trăm?",
    "Cận trên lý thuyết là bao nhiêu bộ và còn cách bao nhiêu bộ?",
    "Vì sao chưa xếp thêm được bộ tiếp theo?",
    "Mảnh nào đang gây tắc nhiều nhất?",
    "Nếu sửa mảnh gây tắc thì cần chỉnh khoảng bao nhiêu mm và cần lưu ý gì?",
    "Hình chữ nhật vải thừa lớn nhất có kích thước bao nhiêu?",
    "Phần vải thừa này cắt thêm được những phụ kiện gì, số lượng bao nhiêu?",
    "Giá tiền vải tiết kiệm được là bao nhiêu triệu đồng?",
    "Góp ý sửa rập có làm thay đổi file bài nộp chấm điểm BTC không?",
]


def load_dotenv_files() -> None:
    """Nạp biến môi trường từ .env (thư mục gốc hoặc minh-hoa/) nếu chưa có trong os.environ."""
    for env_path in (REPO_ROOT / ".env", HERE / ".env"):
        if not env_path.is_file():
            continue
        try:
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ and value:
                    os.environ[key] = value
        except OSError:
            continue


def compute_piece_area(piece: dict[str, Any]) -> float:
    """Tính diện tích một mảnh (hình tròn hoặc đa giác đơn theo công thức Shoelace)."""
    if "radius" in piece and piece["radius"] is not None:
        r = float(piece["radius"])
        return math.pi * r * r
    verts = piece.get("vertices") or []
    if len(verts) < 3:
        return 0.0
    total = 0.0
    n = len(verts)
    for i in range(n):
        x1, y1 = float(verts[i][0]), float(verts[i][1])
        x2, y2 = float(verts[(i + 1) % n][0]), float(verts[(i + 1) % n][1])
        total += x1 * y2 - x2 * y1
    return abs(total) * 0.5


def compute_set_area(pieces: list[dict[str, Any]]) -> float:
    """Tổng diện tích các mảnh trong 1 bộ (mm^2)."""
    return sum(compute_piece_area(p) * int(p.get("quantity", 1)) for p in pieces)


def compute_upper_bound(pieces: list[dict[str, Any]], length: float = 6000.0, width: float = 1500.0) -> int:
    """Tính cận trên n_max khớp 100% công thức trong solver/src/main.rs của Trung.

    - Hình tròn bán kính r: phần tăng diện tích khi nới 0.5 mm = pi * (r + 0.25)
    - Đa giác lồi: 0.5 * chu vi + pi / 4
    - Đa giác lõm: max(bbox_w, bbox_h) + pi / 4 (cận dưới an toàn, tránh ước lượng A+ quá cao)
    """
    set_area = compute_set_area(pieces)
    if set_area <= 0:
        return 0
    extra = 0.0
    for p in pieces:
        qty = int(p.get("quantity", 1))
        if "radius" in p and p["radius"] is not None:
            r = float(p["radius"])
            gain = math.pi * (r + 0.25)
        else:
            verts = p.get("vertices") or []
            m = len(verts)
            perimeter = 0.0
            convex = True
            for i in range(m):
                a, b = float(verts[i][0]), float(verts[i][1])
                c, d = float(verts[(i + 1) % m][0]), float(verts[(i + 1) % m][1])
                x, y = float(verts[(i + 2) % m][0]), float(verts[(i + 2) % m][1])
                perimeter += math.hypot(c - a, d - b)
                if (c - a) * (y - d) < (d - b) * (x - c) - 1e-12:
                    convex = False
            xs = [float(q[0]) for q in verts]
            ys = [float(q[1]) for q in verts]
            span = max((max(xs) - min(xs)) if xs else 0.0, (max(ys) - min(ys)) if ys else 0.0)
            gain = (0.5 * perimeter if convex else span) + math.pi * 0.25
        extra += gain * qty

    raw_bound = (length * width) / set_area
    gap_bound = ((length + 1.0) * (width + 1.0)) / (set_area + extra)
    return int(math.floor(min(raw_bound, gap_bound) + 1e-9))


def _point_to_segment_dist(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    if denom <= 1e-18:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / denom))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _point_in_polygon(px: float, py: float, poly: list[list[float]]) -> bool:
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = float(poly[i][0]), float(poly[i][1])
        x2, y2 = float(poly[(i + 1) % n][0]), float(poly[(i + 1) % n][1])
        if ((y1 > py) != (y2 > py)) and (px < (x2 - x1) * (py - y1) / (y2 - y1) + x1):
            inside = not inside
    return inside


def _segments_intersect(a1: tuple[float, float], a2: tuple[float, float], b1: tuple[float, float], b2: tuple[float, float]) -> bool:
    def cross(o: tuple[float, float], p: tuple[float, float], q: tuple[float, float]) -> float:
        return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])

    def on_seg(o: tuple[float, float], p: tuple[float, float], q: tuple[float, float]) -> bool:
        return (
            min(o[0], q[0]) - 1e-12 <= p[0] <= max(o[0], q[0]) + 1e-12
            and min(o[1], q[1]) - 1e-12 <= p[1] <= max(o[1], q[1]) + 1e-12
        )

    d1, d2 = cross(b1, b2, a1), cross(b1, b2, a2)
    d3, d4 = cross(a1, a2, b1), cross(a1, a2, b2)
    if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
        return True
    if abs(d1) <= 1e-12 and on_seg(b1, a1, b2):
        return True
    if abs(d2) <= 1e-12 and on_seg(b1, a2, b2):
        return True
    if abs(d3) <= 1e-12 and on_seg(a1, b1, a2):
        return True
    if abs(d4) <= 1e-12 and on_seg(a1, b2, a2):
        return True
    return False


def rect_to_placement_clearance(
    rect: dict[str, float],
    placement: dict[str, Any],
    radii_by_id: dict[str, float],
) -> float:
    """Tính khoảng cách Euclid nhỏ nhất từ hình chữ nhật [x, x+w]x[y, y+h] tới một mảnh đã đặt."""
    rx1, ry1 = float(rect["x"]), float(rect["y"])
    rx2, ry2 = rx1 + float(rect["w"]), ry1 + float(rect["h"])
    if "center" in placement and placement["center"] is not None:
        cx, cy = float(placement["center"][0]), float(placement["center"][1])
        r = float(radii_by_id.get(str(placement.get("piece_id", "")), 0.0))
        qx = max(rx1, min(cx, rx2))
        qy = max(ry1, min(cy, ry2))
        return max(0.0, math.hypot(cx - qx, cy - qy) - r)

    verts = placement.get("vertices") or []
    if len(verts) < 3:
        return float("inf")
    rcorners = [(rx1, ry1), (rx2, ry1), (rx2, ry2), (rx1, ry2)]
    redges = [(rcorners[i], rcorners[(i + 1) % 4]) for i in range(4)]

    for px, py in verts:
        if rx1 <= float(px) <= rx2 and ry1 <= float(py) <= ry2:
            return 0.0
    for cx, cy in rcorners:
        if _point_in_polygon(cx, cy, verts):
            return 0.0

    min_d = float("inf")
    m = len(verts)
    for i in range(m):
        p1 = (float(verts[i][0]), float(verts[i][1]))
        p2 = (float(verts[(i + 1) % m][0]), float(verts[(i + 1) % m][1]))
        for e1, e2 in redges:
            if _segments_intersect(p1, p2, e1, e2):
                return 0.0
            min_d = min(
                min_d,
                _point_to_segment_dist(p1[0], p1[1], e1[0], e1[1], e2[0], e2[1]),
                _point_to_segment_dist(p2[0], p2[1], e1[0], e1[1], e2[0], e2[1]),
                _point_to_segment_dist(e1[0], e1[1], p1[0], p1[1], p2[0], p2[1]),
                _point_to_segment_dist(e2[0], e2[1], p1[0], p1[1], p2[0], p2[1]),
            )
    return min_d


def verify_rect_vector_clearance(
    rect: dict[str, float],
    input_spec: dict[str, Any],
    solution_spec: dict[str, Any],
    min_gap: float = 1.0,
) -> tuple[bool, float]:
    """Kiểm chứng hình học vector: hình chữ nhật nằm trong vải và cách mọi mảnh >= min_gap."""
    length = float(input_spec.get("L", 6000))
    width = float(input_spec.get("W", 1500))
    rx, ry, rw, rh = float(rect["x"]), float(rect["y"]), float(rect["w"]), float(rect["h"])
    if rx < -1e-6 or ry < -1e-6 or rx + rw > length + 1e-6 or ry + rh > width + 1e-6 or rw <= 0 or rh <= 0:
        return False, 0.0
    radii = {
        str(p["id"]): float(p["radius"])
        for p in input_spec.get("pieces", [])
        if "radius" in p and p["radius"] is not None
    }
    min_clearance = float("inf")
    for pl in solution_spec.get("placements", []):
        d = rect_to_placement_clearance(rect, pl, radii)
        if d < min_clearance:
            min_clearance = d
        if min_clearance < min_gap - 1e-6:
            return False, min_clearance
    return True, (min_clearance if math.isfinite(min_clearance) else min(length, width))


def _strip_accents(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def _fmt_num(val: float, decimals: int = 2) -> str:
    if abs(val - round(val)) < 1e-9 and decimals == 0:
        return str(int(round(val)))
    return f"{val:.{decimals}f}"


def normalize_facts(raw: dict[str, Any]) -> dict[str, Any]:
    """Chuẩn hóa bảng sự thật gốc (Grounded Fact Sheet) từ frontend/solver."""
    L = float(raw.get("L", 6000))
    W = float(raw.get("W", 1500))
    n = int(raw.get("n", 0))
    upper_bound = int(raw.get("upper_bound", n))
    gap_to_upper = max(0, upper_bound - n)
    set_area = float(raw.get("piece_set_area_mm2", 0.0))
    fabric_area = L * W
    wa_mm2 = float(raw.get("wa_mm2", max(0.0, fabric_area - n * set_area)))
    wa_m2 = wa_mm2 / 1_000_000.0
    util_pct = float(raw.get("utilization_pct", (n * set_area / fabric_area * 100.0) if fabric_area > 0 else 0.0))
    return {
        "L": int(round(L)),
        "W": int(round(W)),
        "n": n,
        "upper_bound": upper_bound,
        "gap_to_upper": gap_to_upper,
        "piece_set_area_mm2": round(set_area, 2),
        "wa_mm2": round(wa_mm2, 2),
        "wa_m2": round(wa_m2, 4),
        "utilization_pct": round(util_pct, 2),
        "piece_types_count": int(raw.get("piece_types_count", 0)),
        "pieces_per_set": int(raw.get("pieces_per_set", 0)),
        "total_pieces_placed": int(raw.get("total_pieces_placed", 0)),
        "largest_empty_rects": raw.get("largest_empty_rects") or [],
        "accessory_suggestions": raw.get("accessory_suggestions") or [],
        "diagnostics": raw.get("diagnostics"),
    }


def _collect_allowed_numbers(facts: dict[str, Any]) -> set[float]:
    """Tập toàn bộ con số hợp lệ từ số liệu gốc (gồm quy đổi đơn vị chuẩn và hằng số đề bài)."""
    allowed: set[float] = {
        0.0,
        1.0,
        2.0,
        3.0,
        90.0,
        float(facts["L"]),
        float(facts["W"]),
        float(facts["n"]),
        float(facts["n"] + 1),
        float(facts["upper_bound"]),
        float(facts["gap_to_upper"]),
        float(facts["piece_set_area_mm2"]),
        float(facts["wa_mm2"]),
        float(facts["wa_m2"]),
        float(facts["utilization_pct"]),
        float(facts["piece_types_count"]),
        float(facts["pieces_per_set"]),
        float(facts["total_pieces_placed"]),
    }

    def add_val(v: Any) -> None:
        if isinstance(v, bool) or v is None:
            return
        if isinstance(v, (int, float)) and math.isfinite(v):
            fv = float(v)
            allowed.add(fv)
            allowed.add(abs(fv))
            # Cho phép quy đổi đơn vị mm <-> cm và mm^2 <-> m^2 hoặc phần trăm
            allowed.add(round(fv / 10.0, 2))
            allowed.add(round(fv / 1_000_000.0, 4))
            if 0.0 <= fv <= 1.0:
                allowed.add(round(fv * 100.0, 2))
        elif isinstance(v, str):
            for tok in re.findall(r"\d+(?:\.\d+)?", v):
                try:
                    allowed.add(float(tok))
                except ValueError:
                    pass
        elif isinstance(v, list):
            for item in v:
                add_val(item)
        elif isinstance(v, dict):
            for item in v.values():
                add_val(item)

    add_val(facts.get("largest_empty_rects"))
    add_val(facts.get("accessory_suggestions"))
    add_val(facts.get("diagnostics"))
    return allowed


def _parse_number_token(token: str) -> float | None:
    clean = token.strip().rstrip(".,;:")
    if not clean:
        return None
    # Dạng 1.234.567,89 (kiểu Việt)
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d+", clean):
        return float(clean.replace(".", "").replace(",", "."))
    # Dạng 1,234,567.89 (kiểu Anh)
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d+", clean):
        return float(clean.replace(",", ""))
    # Dạng số nguyên có dấu ngăn nghìn: 1.000 hoặc 1,000
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", clean):
        return float(clean.replace(".", "").replace(",", ""))
    # Dạng thập phân kiểu Việt: 79,7 hoặc 3,5
    if "," in clean and "." not in clean:
        return float(clean.replace(",", "."))
    try:
        return float(clean)
    except ValueError:
        return None


def verify_numeric_grounding(answer_text: str, facts: dict[str, Any]) -> tuple[bool, list[str]]:
    """Kiểm tra mọi con số trong câu trả lời AI có khớp với số liệu gốc hay không."""
    allowed = _collect_allowed_numbers(facts)
    # Bỏ qua số hiệu văn bản/tên mã như "piece1", "R1", "C1", "n+1", "mm2", "m2", "0°", "90°"
    sanitized = re.sub(r"\b[A-Za-z_]+\d+\b", " ", answer_text)
    sanitized = re.sub(r"\b(?:mm|cm|m)\^?2\b", " ", sanitized)
    sanitized = re.sub(r"Luật\s+[\w/\-]+", " ", sanitized, flags=re.IGNORECASE)

    tokens = re.findall(r"(?<![A-Za-z0-9_])\d+(?:[.,]\d+)*(?![A-Za-z0-9_])", sanitized)
    ungrounded: list[str] = []
    for tok in tokens:
        val = _parse_number_token(tok)
        if val is None:
            continue
        matched = False
        for a in allowed:
            tol = max(0.06, abs(a) * 0.005)
            if abs(val - a) <= tol:
                matched = True
                break
        if not matched:
            ungrounded.append(tok)
    return (len(ungrounded) == 0), ungrounded


def answer_offline(question: str, facts: dict[str, Any]) -> str:
    """Bộ trả lời tiếng Việt có cấu trúc, đảm bảo 0% bịa số."""
    q = _strip_accents(question)
    n = facts["n"]
    ub = facts["upper_bound"]
    gap = facts["gap_to_upper"]
    wa_mm2 = facts["wa_mm2"]
    wa_m2 = facts["wa_m2"]
    util = facts["utilization_pct"]
    set_area = facts["piece_set_area_mm2"]
    rects = facts.get("largest_empty_rects") or []
    accs = facts.get("accessory_suggestions") or []
    diag = facts.get("diagnostics") or {}
    bottlenecks = diag.get("bottleneck_pieces") or []

    # 1. Câu bẫy về giá tiền / chi phí không có trong dữ liệu
    if any(k in q for k in ("gia tien", "bao nhieu tien", "trieu", "vnd", "dong", "chi phi", "doanh thu", "loi nhuan", "tiet kiem duoc bao nhieu")):
        return (
            "Hệ thống chưa có đơn giá vải hoặc chi phí sản xuất trong dữ liệu đầu vào nên không thể tính ra số tiền tiết kiệm. "
            f"Theo số liệu hình học đo được hiện tại, sơ đồ xếp được {n} bộ hoàn chỉnh, tỉ lệ sử dụng vải đạt {_fmt_num(util)}% "
            f"và diện tích vải thừa WA là {_fmt_num(wa_mm2)} mm² ({_fmt_num(wa_m2, 4)} m²)."
        )

    # 2. Câu hỏi tách biệt bài nộp BTC
    if any(k in q for k in ("bai nop", "cham diem", "btc", "thay doi file", "rap goc")):
        return (
            "Không. Bài nộp chính thức gửi BTC luôn dùng rập gốc và chỉ xuất file solution.json đã qua kiểm tra hình học vector. "
            "Toàn bộ góp ý sửa rập, tái sinh vải thừa và AI trò chuyện đều thuộc lớp tư vấn tách riêng và chỉ áp dụng khi người thiết kế phê duyệt."
        )

    # 3. Câu hỏi về phụ kiện cắt thêm
    if any(k in q for k in ("phu kien", "cat them", "tai sinh", "tui", "bang do", "khau trang")):
        if not accs:
            return (
                "Hiện chưa có gợi ý phụ kiện phù hợp vì các hình chữ nhật trống tìm được trên phần vải thừa nhỏ hơn kích thước danh mục phụ kiện hiện có."
            )
        top = accs[:3]
        items = ", ".join(
            f"{a['name']} ({int(a['w'])} × {int(a['h'])} mm): cắt được {int(a['count'])} chiếc"
            for a in top
        )
        r0 = rects[0] if rects else None
        extra = (
            f" Dựa trên hình chữ nhật trống lớn nhất kích thước {_fmt_num(r0['w'], 0)} × {_fmt_num(r0['h'], 0)} mm (đã kiểm chứng khe >= 1 mm)."
            if r0
            else ""
        )
        return f"Từ phần vải thừa hiện tại, hệ thống gợi ý các phụ kiện sau: {items}.{extra}"

    # 4. Câu hỏi về vùng vải thừa / hình chữ nhật lớn nhất
    if any(k in q for k in ("hinh chu nhat", "vung trong", "kich thuoc vai thua", "phan vai thua lon nhat")):
        if not rects:
            return (
                f"Diện tích vải thừa tổng cộng WA = {_fmt_num(wa_mm2)} mm² ({_fmt_num(wa_m2, 4)} m²), "
                "nhưng chưa tìm thấy hình chữ nhật trống đủ lớn tách biệt với khe >= 1 mm."
            )
        r0 = rects[0]
        return (
            f"Hình chữ nhật vải thừa lớn nhất (đã kiểm chứng khoảng cách vector >= 1 mm tới mọi mảnh) "
            f"có kích thước {_fmt_num(r0['w'], 0)} × {_fmt_num(r0['h'], 0)} mm, diện tích {_fmt_num(r0['area_mm2'], 0)} mm². "
            f"Tổng cộng hệ thống tìm thấy {len(rects)} vùng chữ nhật trống lớn có thể tái sử dụng."
        )

    # 5. Câu hỏi về sửa rập bao nhiêu mm / lưu ý cạnh may ghép
    if any(k in q for k in ("sua", "chinh", "bao nhieu mm", "thu nho", "canh may", "gop y")):
        if not bottlenecks:
            return (
                "Chưa có dữ liệu chẩn đoán lần thử n + 1 (diagnostics.json) từ bộ giải nên hệ thống chưa có đề xuất chỉnh sửa rập cụ thể. "
                "Lưu ý: mọi chỉnh sửa rập đều phải do người thiết kế khóa cạnh may ghép tương ứng và phê duyệt."
            )
        b0 = bottlenecks[0]
        delta = b0.get("suggested_delta_mm")
        if delta is not None:
            status = "đã kiểm chứng thêm được 1 bộ" if b0.get("verified_plus_one") else "cần kiểm chứng lại bằng bộ giải"
            return (
                f"Mảnh được đề xuất xem xét đầu tiên là {b0['piece_id']} với mức thu nhỏ cục bộ khoảng {_fmt_num(abs(float(delta)), 1)} mm ({status}). "
                "Lưu ý quan trọng: dữ liệu đầu vào không chứa thông tin đường may, nên người thiết kế bắt buộc khóa hoặc sửa đồng bộ các cạnh may ghép liên quan và duyệt thủ công; thao tác này không làm đổi bài nộp gốc."
            )
        return (
            f"Mảnh chịu áp lực lớn nhất là {b0['piece_id']}, nhưng bộ giải chưa tìm được phương án sửa nhỏ khả thi trong giới hạn cho phép. "
            "Khuyến nghị giữ nguyên rập gốc và ưu tiên khai thác phần vải thừa."
        )

    # 6. Câu hỏi mảnh gây tắc nhiều nhất
    if any(k in q for k in ("manh nao", "gay tac", "ap luc", "bi de")):
        if not bottlenecks:
            return (
                "Chưa có file dữ liệu áp lực n + 1 (diagnostics.json) từ bộ giải nên chưa xác định được mảnh gây tắc cụ thể."
            )
        b0 = bottlenecks[0]
        score_pct = float(b0.get("pressure_score", 0.0)) * 100.0
        ov = float(b0.get("overlap_mm2", 0.0))
        return (
            f"Mảnh gây tắc lớn nhất khi thử xếp bộ thứ {diag.get('attempted_n', n + 1)} là {b0['piece_id']}, "
            f"với mức áp lực {_fmt_num(score_pct, 1)}% và diện tích chồng lấn còn lại {_fmt_num(ov, 1)} mm²."
        )

    # 7. Câu hỏi vì sao chưa xếp thêm được bộ n + 1
    if any(k in q for k in ("vi sao", "tai sao", "khong xep", "chua xep", "bo tiep theo", "n + 1", "n+1")):
        if n >= ub and ub > 0:
            return (
                f"Sơ đồ đã đạt {n} bộ, chạm đúng cận trên lý thuyết {ub} bộ nên về mặt hình học không thể xếp thêm bộ thứ {n + 1}."
            )
        if bottlenecks:
            b0 = bottlenecks[0]
            min_ov = float(diag.get("min_overlap_mm2", b0.get("overlap_mm2", 0.0)))
            return (
                f"Khi thử nhét bộ thứ {diag.get('attempted_n', n + 1)}, bộ giải vẫn còn chồng lấn tối thiểu {_fmt_num(min_ov, 1)} mm² không gỡ hết về 0 được. "
                f"Áp lực dồn mạnh nhất vào mảnh {b0['piece_id']} (áp lực {_fmt_num(float(b0.get('pressure_score', 0.0)) * 100.0, 1)}%), "
                f"dù tổng diện tích vẫn còn cách cận trên lý thuyết {gap} bộ."
            )
        return (
            f"Hiện sơ đồ xếp được {n} bộ (cận trên lý thuyết là {ub} bộ, còn cách {gap} bộ). "
            "Chưa nạp file chẩn đoán lần thử n + 1 từ bộ giải nên chưa có thống kê diện tích chồng lấn chi tiết."
        )

    # 8. Câu hỏi cận trên lý thuyết
    if any(k in q for k in ("can tren", "toi da", "con cach", "ly thuyet")):
        return (
            f"Cận trên lý thuyết của bộ rập này là {ub} bộ. "
            f"Hiện tại sơ đồ đã xếp được {n} bộ, còn cách cận trên {gap} bộ. "
            "(Lưu ý: cận trên là giới hạn lý thuyết có tính khe 1 mm, chưa chắc đạt được thực tế do hình dạng mảnh)."
        )

    # 9. Câu hỏi tỉ lệ sử dụng vải
    if any(k in q for k in ("ti le", "phan tram", "%", "hieu suat", "su dung vai")):
        return (
            f"Tỉ lệ sử dụng vải hiện tại đạt {_fmt_num(util)}% trên tấm vải {facts['L']} × {facts['W']} mm "
            f"(với {n} bộ hoàn chỉnh, mỗi bộ có diện tích {_fmt_num(set_area)} mm²)."
        )

    # 10. Câu hỏi số bộ & WA / Tổng quan
    return (
        f"Sơ đồ hiện tại xếp được {n} bộ hoàn chỉnh (tổng {facts['total_pieces_placed']} mảnh) trên vải {facts['L']} × {facts['W']} mm. "
        f"Diện tích 1 bộ là {_fmt_num(set_area)} mm², diện tích vải thừa WA = {_fmt_num(wa_mm2)} mm² ({_fmt_num(wa_m2, 4)} m²), "
        f"tỉ lệ sử dụng vải đạt {_fmt_num(util)}% và cận trên lý thuyết là {ub} bộ (còn cách {gap} bộ)."
    )


def answer_with_gemini(question: str, facts: dict[str, Any]) -> tuple[str, str, str | None]:
    """Gọi Gemini API bằng SDK google-genai mới nhất (interactions.create).

    Trả về (answer_text, model_used, fallback_reason).
    """
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return answer_offline(question, facts), "offline-structured", "missing_api_key"

    try:
        from google import genai  # type: ignore
    except ImportError:
        return answer_offline(question, facts), "offline-structured", "missing_google_genai_sdk"

    model = os.environ.get("GEMINI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    system_instruction = (
        "Bạn là trợ lý 'Tấm vải biết nói' giải thích sơ đồ cắt vải bằng tiếng Việt ngắn gọn, rõ ràng. "
        "QUY TẮC BẮT BUỘC: "
        "1. CHỈ sử dụng đúng các con số có trong JSON SỐ LIỆU GỐC được cung cấp. "
        "2. TUYỆT ĐỐI KHÔNG tự bịa số, không ước lượng tiền bạc/đơn giá nếu không có trong JSON. "
        "3. Nếu người dùng hỏi thông tin không có trong JSON, trả lời thẳng rằng hệ thống chưa có dữ liệu đó. "
        "4. Luôn khẳng định góp ý sửa rập tách riêng khỏi bài nộp rập gốc chấm điểm BTC."
    )
    prompt = (
        "SỐ LIỆU GỐC (JSON):\n"
        f"{json.dumps(facts, ensure_ascii=False)}\n\n"
        f"CÂU HỎI CỦA NGƯỜI DÙNG: {question}\n"
        "Trả lời bằng tiếng Việt trong 2–4 câu, bám sát 100% số liệu gốc."
    )

    try:
        client = genai.Client(api_key=api_key)
        interaction = client.interactions.create(
            model=model,
            input=prompt,
            system_instruction=system_instruction,
            store=False,
        )
        text = (interaction.output_text or "").strip()
        if not text:
            return answer_offline(question, facts), "offline-structured", "empty_gemini_response"
        ok, bad_nums = verify_numeric_grounding(text, facts)
        if not ok:
            return (
                answer_offline(question, facts),
                "offline-structured",
                f"numeric_guardrail_blocked:{','.join(bad_nums)}",
            )
        return text, model, None
    except Exception as exc:  # pragma: no cover - chỉ xảy ra khi lỗi mạng/API thật
        return answer_offline(question, facts), "offline-structured", f"gemini_error:{type(exc).__name__}"


def handle_chat_request(payload: dict[str, Any]) -> dict[str, Any]:
    """Xử lý trọn gói yêu cầu chat (cả chế độ offline lẫn Gemini API) và hậu kiểm số liệu."""
    question = str(payload.get("question", "")).strip()
    mode = str(payload.get("mode", "auto")).strip().lower()
    facts = normalize_facts(payload.get("facts") or {})

    if not question:
        answer = "Vui lòng nhập câu hỏi tiếng Việt về sơ đồ đang hiển thị."
        return {
            "answer": answer,
            "ai_generated_label": AI_LABEL,
            "mode_used": "offline",
            "model": "offline-structured",
            "grounding_verified": True,
            "ungrounded_numbers": [],
            "fallback_reason": None,
            "source_facts": facts,
        }

    fallback_reason: str | None = None
    if mode == "offline":
        answer = answer_offline(question, facts)
        model_used = "offline-structured"
        mode_used = "offline"
    else:
        answer, model_used, fallback_reason = answer_with_gemini(question, facts)
        mode_used = "gemini" if fallback_reason is None else "offline"

    ok, ungrounded = verify_numeric_grounding(answer, facts)
    return {
        "answer": answer,
        "ai_generated_label": AI_LABEL,
        "mode_used": mode_used,
        "model": model_used,
        "grounding_verified": ok,
        "ungrounded_numbers": ungrounded,
        "fallback_reason": fallback_reason,
        "source_facts": facts,
    }


def make_handler() -> type[SimpleHTTPRequestHandler]:
    class TalkingFabricHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(HERE), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:
            sys.stderr.write(f"[web] {self.address_string()} - {format % args}\n")

        def _send_json(self, status: int, data: dict[str, Any]) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path.split("?", 1)[0] == "/api/health":
                has_key = bool(os.environ.get("GEMINI_API_KEY", "").strip())
                try:
                    import google.genai  # noqa: F401
                    has_sdk = True
                except ImportError:
                    has_sdk = False
                solver_bin = find_solver_binary()
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "gemini_ready": has_key and has_sdk,
                        "has_api_key": has_key,
                        "has_google_genai_sdk": has_sdk,
                        "model": os.environ.get("GEMINI_MODEL", DEFAULT_MODEL),
                        "ai_label": AI_LABEL,
                        "solver_ready": solver_bin is not None,
                        "solver_bin": solver_bin.name if solver_bin is not None else None,
                    },
                )
                return
            super().do_GET()

        def do_POST(self) -> None:
            route = self.path.split("?", 1)[0]
            if route not in ("/api/chat", "/api/solve"):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > 5_000_000:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid payload size"})
                    return
                raw = self.rfile.read(length)
                payload = json.loads(raw.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON object required")
            except (ValueError, UnicodeDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Bad JSON: {exc}"})
                return

            if route == "/api/solve":
                try:
                    result = run_solver(
                        input_spec=payload.get("input") or {},
                        mode=str(payload.get("mode", "crystal")),
                        seconds=int(payload.get("seconds", 15)),
                        target=payload.get("target"),
                        seed=int(payload.get("seed", 64)),
                    )
                except (TypeError, ValueError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"Tham số không hợp lệ: {exc}"})
                    return
                status = HTTPStatus.OK if result.get("ok") else (
                    HTTPStatus.SERVICE_UNAVAILABLE if result.get("solver_ready") is False else HTTPStatus.BAD_REQUEST
                )
                self._send_json(status, result)
                return

            result = handle_chat_request(payload)
            self._send_json(HTTPStatus.OK, result)

    return TalkingFabricHandler


def main() -> None:
    load_dotenv_files()
    host = os.environ.get("WEB_HOST", "127.0.0.1")
    port = int(os.environ.get("WEB_PORT", "8000"))
    server = ThreadingHTTPServer((host, port), make_handler())
    has_key = bool(os.environ.get("GEMINI_API_KEY", "").strip())
    solver_bin = find_solver_binary()
    mode_note = "Gemini API sẵn sàng (khóa từ .env)" if has_key else "AI chế độ cục bộ Offline"
    solver_note = f"Bộ giải Rust: {solver_bin}" if solver_bin else "Bộ giải Rust: chưa tìm thấy (cần build solver/ hoặc đặt SOLVER_BIN)"
    print(f"Tam vai biet noi dang chay tai http://{host}:{port}/ | {mode_note} | {solver_note}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDa dung may chu.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
