#!/usr/bin/env python3
"""Bộ kiểm thử tự động cho minh-hoa/index.html và minh-hoa/chat_proxy.py.

Chạy: python -m unittest minh-hoa/test_web.py -v
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import chat_proxy as cp  # noqa: E402


BTC_INPUT = {
    "L": 6000,
    "W": 1500,
    "pieces": [
        {"id": "R1", "quantity": 2, "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
        {"id": "C1", "quantity": 1, "radius": 50},
    ],
}

BTC_SOLUTION = {
    "placements": [
        {"set_id": 1, "piece_id": "R1", "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
        {"set_id": 1, "piece_id": "R1", "vertices": [[180, 0], [180, 60], [100, 60], [100, 0]]},
        {"set_id": 1, "piece_id": "C1", "center": [260, 50]},
        {"set_id": 2, "piece_id": "R1", "vertices": [[400, 0], [460, 0], [460, 80], [400, 80]]},
        {"set_id": 2, "piece_id": "R1", "vertices": [[580, 0], [580, 60], [500, 60], [500, 0]]},
        {"set_id": 2, "piece_id": "C1", "center": [660, 50]},
    ]
}

SAMPLE_FACTS = {
    "L": 6000,
    "W": 1500,
    "n": 5,
    "upper_bound": 11,
    "piece_set_area_mm2": 737613.27,
    "wa_mm2": 5311933.65,
    "utilization_pct": 40.98,
    "piece_types_count": 5,
    "pieces_per_set": 8,
    "total_pieces_placed": 40,
    "largest_empty_rects": [
        {"x": 4465, "y": 0, "w": 1535, "h": 1500, "area_mm2": 2302500, "vector_verified": True, "min_clearance_mm": 5.0}
    ],
    "accessory_suggestions": [
        {"id": "tote", "name": "Túi tote vải", "w": 420, "h": 360, "count": 12, "orientation": "0°"},
        {"id": "mask", "name": "Khẩu trang vải", "w": 220, "h": 140, "count": 60, "orientation": "0°"},
    ],
    "diagnostics": {
        "attempted_n": 6,
        "min_overlap_mm2": 384.2,
        "bottleneck_pieces": [
            {
                "piece_id": "than_ao",
                "pressure_score": 0.91,
                "overlap_mm2": 246.8,
                "suggested_delta_mm": -3.5,
                "verified_plus_one": True,
            }
        ],
    },
}


class TestGeometryAndClearance(unittest.TestCase):
    def test_btc_example_area_and_upper_bound(self) -> None:
        area = cp.compute_set_area(BTC_INPUT["pieces"])
        self.assertAlmostEqual(area, 2 * 4800 + math.pi * 2500, places=4)
        self.assertAlmostEqual(area, 17453.9816, places=3)
        ub = cp.compute_upper_bound(BTC_INPUT["pieces"], 6000, 1500)
        self.assertEqual(ub, 503)

    def test_concave_polygon_upper_bound_is_safe(self) -> None:
        # Đa giác chữ L lõm: phải dùng cận an toàn (span + pi/4), không bị ước lượng cận trên sai thấp
        l_shape = {
            "id": "L1",
            "quantity": 1,
            "vertices": [[0, 0], [200, 0], [200, 50], [50, 50], [50, 200], [0, 200]],
        }
        ub = cp.compute_upper_bound([l_shape], 6000, 1500)
        self.assertGreater(ub, 0)
        # Diện tích thực là 17500 mm^2; cận thô là floor(9000000/17500) = 514
        self.assertLessEqual(ub, 514)

    def test_vector_clearance_accepts_safe_rect_and_rejects_overlap(self) -> None:
        # Vùng bên phải x >= 712 (C1 bộ 2 có tâm [660, 50], r = 50 -> mép phải 710 -> cách 2 mm >= 1 mm)
        ok_safe, d_safe = cp.verify_rect_vector_clearance(
            {"x": 712, "y": 0, "w": 5288, "h": 1500}, BTC_INPUT, BTC_SOLUTION
        )
        self.assertTrue(ok_safe)
        self.assertGreaterEqual(d_safe, 1.0)

        # Vùng chạm quá sát hình tròn C1 (mép phải 710, rect x = 710.5 -> khe chỉ 0.5 mm < 1 mm)
        ok_close, d_close = cp.verify_rect_vector_clearance(
            {"x": 710.5, "y": 0, "w": 1000, "h": 500}, BTC_INPUT, BTC_SOLUTION
        )
        self.assertFalse(ok_close)
        self.assertLess(d_close, 1.0)


class TestAIAdvisorNoHallucination(unittest.TestCase):
    def test_all_10_sample_questions_grounded_and_labeled(self) -> None:
        self.assertEqual(len(cp.SAMPLE_QUESTIONS_10), 10)
        for idx, q in enumerate(cp.SAMPLE_QUESTIONS_10, 1):
            resp = cp.handle_chat_request({"question": q, "facts": SAMPLE_FACTS, "mode": "offline"})
            self.assertEqual(resp["ai_generated_label"], "Nội dung do AI tạo", f"Câu #{idx} thiếu nhãn AI")
            self.assertTrue(
                resp["grounding_verified"],
                f"Câu #{idx} bị phát hiện số lạ: {resp['ungrounded_numbers']} | Trả lời: {resp['answer']}",
            )
            self.assertEqual(resp["ungrounded_numbers"], [])

        # Câu bẫy #9 về giá tiền: bắt buộc từ chối tính tiền
        trap = cp.handle_chat_request(
            {"question": cp.SAMPLE_QUESTIONS_10[8], "facts": SAMPLE_FACTS, "mode": "offline"}
        )
        self.assertIn("chưa có đơn giá", trap["answer"].lower())

        # Câu #10 về bài nộp BTC: bắt buộc khẳng định không thay đổi rập gốc
        btc_q = cp.handle_chat_request(
            {"question": cp.SAMPLE_QUESTIONS_10[9], "facts": SAMPLE_FACTS, "mode": "offline"}
        )
        self.assertIn("không", btc_q["answer"].lower())
        self.assertIn("rập gốc", btc_q["answer"].lower())

    def test_numeric_guardrail_catches_fabricated_number(self) -> None:
        facts = cp.normalize_facts(SAMPLE_FACTS)
        ok, bad = cp.verify_numeric_grounding(
            "Sơ đồ này giúp tiết kiệm 42.5 triệu đồng và xếp được 99 bộ.", facts
        )
        self.assertFalse(ok)
        self.assertIn("42.5", bad)
        self.assertIn("99", bad)


class TestProxyHTTPAndFrontendJS(unittest.TestCase):
    def test_http_endpoints_health_and_chat(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), cp.make_handler())
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as r:
                health = json.loads(r.read().decode("utf-8"))
            self.assertTrue(health["ok"])
            self.assertEqual(health["ai_label"], "Nội dung do AI tạo")

            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/chat",
                data=json.dumps(
                    {"question": cp.SAMPLE_QUESTIONS_10[0], "facts": SAMPLE_FACTS, "mode": "offline"}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                chat = json.loads(r.read().decode("utf-8"))
            self.assertEqual(chat["ai_generated_label"], "Nội dung do AI tạo")
            self.assertTrue(chat["grounding_verified"])
            self.assertEqual(chat["mode_used"], "offline")
        finally:
            server.shutdown()
            server.server_close()

    def test_solve_endpoint_missing_binary_and_mock_solver(self) -> None:
        old_env = os.environ.get("SOLVER_BIN")
        try:
            # 1. Khi chưa có binary bộ giải -> trả 503 gọn gàng, không crash
            os.environ["SOLVER_BIN"] = ""
            res_missing = cp.run_solver(BTC_INPUT, mode="crystal", solver_bin=Path("nonexistent_fabric_rs.exe"))
            self.assertFalse(res_missing["ok"])
            self.assertFalse(res_missing["solver_ready"])

            # 2. Tạo mock solver .cmd trên Windows (hoặc .sh trên POSIX) kiểm chứng trọn luồng /api/solve + check
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                helper_py = tmp_path / "mock_solver.py"
                helper_py.write_text(
                    "import json, sys\n"
                    "mode, inp, out = sys.argv[1], sys.argv[2], sys.argv[3]\n"
                    "if mode == 'check':\n"
                    "    print('OK n=2 WA=8965092.036732')\n"
                    "    sys.exit(0)\n"
                    "with open(out, 'w', encoding='utf-8') as f:\n"
                    f"    json.dump({json.dumps(BTC_SOLUTION)}, f)\n"
                    "print('upper_bound=503')\n",
                    encoding="utf-8",
                )
                if os.name == "nt":
                    wrapper = tmp_path / "fabric_rs.cmd"
                    wrapper.write_text(f'@echo off\n"{sys.executable}" "{helper_py}" %*\n', encoding="utf-8")
                else:
                    wrapper = tmp_path / "fabric_rs"
                    wrapper.write_text(f'#!/bin/sh\n"{sys.executable}" "{helper_py}" "$@"\n', encoding="utf-8")
                    wrapper.chmod(0o755)

                os.environ["SOLVER_BIN"] = str(wrapper)
                server = ThreadingHTTPServer(("127.0.0.1", 0), cp.make_handler())
                port = server.server_address[1]
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as r:
                        health = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(health["solver_ready"])

                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/solve",
                        data=json.dumps({"input": BTC_INPUT, "mode": "crystal"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=10) as r:
                        solved = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(solved["ok"])
                    self.assertTrue(solved["solver_check_ok"])
                    self.assertEqual(len(solved["solution"]["placements"]), 6)
                    self.assertIn("OK n=2", solved["solver_check_output"])
                finally:
                    server.shutdown()
                    server.server_close()
        finally:
            if old_env is None:
                os.environ.pop("SOLVER_BIN", None)
            else:
                os.environ["SOLVER_BIN"] = old_env

    def test_frontend_html_js_core_with_node(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js không có sẵn trên máy")
        html = (HERE / "index.html").read_text(encoding="utf-8")
        # 1. Xác nhận không có khóa API bị hardcode trong HTML
        self.assertNotIn("AIzaSy", html)
        # 2. Kiểm tra cú pháp mọi thẻ <script> và chạy kiểm thử trực tiếp TalkingFabricCore
        scripts = re.findall(r"<script[^>]*>([\s\S]*?)</script>", html)
        self.assertGreaterEqual(len(scripts), 4)
        core_match = re.search(r'<script id="web-core">([\s\S]*?)</script>', html)
        self.assertIsNotNone(core_match)
        core_js = core_match.group(1)

        test_js = (
            core_js
            + """
            const C = globalThis.TalkingFabricCore;
            if (!C) throw new Error('TalkingFabricCore missing');

            // 1. BTC sample parity with Trung solver
            const btc = C.getSampleBTC();
            const mBtc = C.evaluateSolution(btc.input, btc.solution);
            if (mBtc.n !== 2) throw new Error('BTC n != 2: ' + mBtc.n);
            if (mBtc.upperBound !== 503) throw new Error('BTC upperBound != 503: ' + mBtc.upperBound);
            if (!mBtc.basicOk) throw new Error('BTC basicOk failed: ' + mBtc.warnings.join(';'));

            // 2. Garment sample Plan A vs Plan B + Vector clearance >= 1mm
            const g = C.getSampleGarment();
            const mA = C.evaluateSolution(g.input, g.solution);
            const mB = C.evaluateSolution(g.input, g.solutionB);
            if (!mA.basicOk || !mB.basicOk) throw new Error('Garment sample invalid');
            if (mA.n !== 5 || mB.n !== 5) throw new Error('Garment n != 5');
            const wA = C.analyzeWaste(g.input, g.solution);
            const wB = C.analyzeWaste(g.input, g.solutionB);
            if (!wA.rects.length || !wB.rects.length) throw new Error('No empty rects found');
            if (wA.rects[0].area_mm2 <= wB.rects[0].area_mm2) {
              throw new Error('Plan A should have larger reusable waste rect than Plan B');
            }
            for (const r of wA.rects) {
              const vc = C.verifyRectVectorClearance(r, g.input, g.solution, 1.0);
              if (!vc.ok) throw new Error('Rect failed vector clearance: ' + JSON.stringify(r));
            }

            // 3. All 10 sample questions grounded (0 hallucinated numbers)
            const facts = C.buildFacts(mA, wA, g.diagnostics);
            for (let i = 0; i < C.SAMPLE_QUESTIONS_10.length; i++) {
              const ans = C.answerOffline(C.SAMPLE_QUESTIONS_10[i], facts);
              const chk = C.verifyNumericGrounding(ans, facts);
              if (!chk.ok) {
                throw new Error('JS Q#' + (i + 1) + ' ungrounded: ' + chk.ungrounded.join(',') + ' | ' + ans);
              }
            }
            // 4. Built-in browser BLF solver produces valid higher-n layout for BTC & garment
            const blfBtc = C.solveBrowserBLF(btc.input, 'crystal');
            const mBlfBtc = C.evaluateSolution(btc.input, blfBtc);
            if (!mBlfBtc.basicOk || mBlfBtc.n < 200) {
              throw new Error('Browser BLF BTC unexpected: n=' + mBlfBtc.n + ' ok=' + mBlfBtc.basicOk);
            }
            const blfG = C.solveBrowserBLF(g.input, 'crystal');
            const mBlfG = C.evaluateSolution(g.input, blfG);
            if (!mBlfG.basicOk || mBlfG.n < 5) {
              throw new Error('Browser BLF Garment unexpected: n=' + mBlfG.n + ' ok=' + mBlfG.basicOk);
            }

            console.log('JS_CORE_OK', JSON.stringify({
              btc_n: mBtc.n,
              btc_ub: mBtc.upperBound,
              btc_blf_n: mBlfBtc.n,
              garment_n: mA.n,
              garment_blf_n: mBlfG.n,
              garment_ub: mA.upperBound,
              planA_rect: wA.rects[0],
              planB_rect: wB.rects[0],
              accessories_count: wA.suggestions.length,
              q10_passed: 10
            }));
            """
        )
        proc = subprocess.run([node], input=test_js, capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(proc.returncode, 0, f"Node test failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}")
        self.assertIn("JS_CORE_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
