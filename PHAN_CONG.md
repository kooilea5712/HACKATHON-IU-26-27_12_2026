# Phân công chi tiết

Cập nhật 19/12/2026. Đây là bản đề xuất, nhóm chốt trong buổi họp. Luật bài toán xem mục 3 của [AGENTS.md](AGENTS.md).

Mỗi việc chỉ tính là **xong** khi đạt dòng "Xong khi".

## Đợt 1: nộp thuyết minh (19–20/12)

Nhận file PDF thuyết minh qua nhóm chat riêng. File có thông tin cá nhân, **không đưa lên git**.

| Người | Đọc và chịu trách nhiệm | Việc cần kiểm tra | Hạn |
|---|---|---|---|
| Khôi | A1, A2, B5.1, B6 | Điền tên nhóm, chốt tên đề tài, ghép góp ý, ký, nộp | 20/12, 20:00 |
| Trung | B5.2 nội dung 2 | Giải thích được ba bước Kết tinh, Nung chảy, Tôi; bỏ chỗ không làm nổi | 20/12, 12:00 |
| Lên | B3, B5.2 nội dung 1 và 3 | Hiểu cách tính cận trên và các số trong bảng B3 | 20/12, 12:00 |
| Duy | B2, B5.2 nội dung 4 và 5 | Tính năng nào demo được trong chung kết, tính năng nào là hướng mở rộng | 20/12, 12:00 |
| Sang | B1, B4, khai báo AI | Mở cả 7 tài liệu, đối chiếu tên bài, tác giả, năm; thêm Codex và Antigravity vào README | 20/12, 12:00 |

**Xong khi:** gửi Khôi "đồng ý" hoặc danh sách chỗ cần sửa (ghi rõ trang và câu). Không sửa trực tiếp file Word.

## Đợt 2: viết mã trước chung kết (21–25/12)

Mã chỉ được dùng ở chung kết nếu **công khai trước ngày 26/12** và khai báo đầy đủ.

### Lên: dữ liệu, checker, AI trực giác

1. **Checker** (`checker/`, hạn 21/12). Chạy `check <đầu vào.json> <lời giải.json>`, in ra n, WA và từng lỗi. Kiểm tra: mảnh khớp rập gốc qua xoay và dời (không lật, không đổi cỡ), đúng thứ tự đỉnh, nằm trong vải, khe ≥ 1 mm, đủ mảnh mỗi bộ, sai số 0,000001 mm.
   **Xong khi:** có ca kiểm thử đúng và sai cho: khe đúng 1 mm, khe thiếu, chạm mép, lồng chỗ lõm, hình tròn, mảnh bị lật, thiếu mảnh.
2. **Chia dữ liệu** (hạn 22/12): tách 1.000 file thành tập phát triển và tập kiểm thử, lưu danh sách tên file.
   **Xong khi:** ai chạy cũng ra cùng danh sách (hạt giống cố định).
3. **AI trực giác** (hạn 25/12, cần bộ giải của Trung): tạo nhãn cặp mảnh và góc xoay, huấn luyện mô hình nhẹ.
   **Xong khi:** có bảng so sánh n và WA khi bật và tắt AI, cùng thời gian chạy. Nếu không tốt hơn thì tắt.

### Trung: bộ giải (`solver/`, đề xuất Rust)

1. **Khung chương trình** (hạn 21/12): cài Rust, đọc JSON đầu vào, xuất JSON đúng định dạng.
2. **Phương pháp nền Bottom-Left Fill** (hạn 22/12).
   **Xong khi:** chạy hết 1.000 file, 100% qua checker.
3. **Kết tinh** (hạn 23/12): ghép cụm 1–2 bộ rồi lặp lại.
   **Xong khi:** tổng số bộ cao hơn phương pháp nền.
4. **Nung chảy và Tôi** (hạn 25/12): thử n + 1, gỡ chồng lấn, kiểm tra trước khi xuất.
   **Xong khi:** dừng trước 110 giây, hết giờ vẫn trả lời giải hợp lệ tốt nhất, không truy cập mạng.

### Duy: website và lớp tư vấn (`web/`)

1. **Xem sơ đồ** (hạn 22/12): tải JSON đầu vào và lời giải, vẽ vải và mảnh, hiện n, WA, cận trên. Dùng file mẫu, chưa cần chờ bộ giải.
2. **Vải thừa** (hạn 23/12): tô vùng trống, tìm hình chữ nhật lớn nhất, gợi ý phụ kiện.
3. **Góp ý sửa rập** (hạn 25/12, cần dữ liệu từ Trung): hiện mảnh gây tắc. Trước đó thống nhất với Trung định dạng số liệu.
4. **AI trò chuyện** (hạn 25/12): trả lời tiếng Việt từ số liệu bộ giải, có nhãn "nội dung do AI tạo".
   **Xong khi:** 10 câu hỏi mẫu không câu nào bịa số; khóa API không nằm trong git.

### Sang: kiểm thử, đánh giá, trình bày (`tests/`, `docs/`)

1. **Hỏi BTC** (hạn 21/12): một vi phạm khe thì cả lời giải n = 0 hay chỉ mất bộ đó? Checker chính thức có được công bố không?
2. **Script đánh giá** (hạn 22/12): chạy bộ giải trên tập kiểm thử, xuất bảng n, WA, tỉ lệ hợp lệ, thời gian, cấu hình máy.
3. **Kiểm thử chéo** (22–25/12): tìm ca làm checker hoặc bộ giải sai, ghi lại file và cách tái hiện.
4. **Khai báo** (hạn 25/12): thư viện, giấy phép, mã có sẵn, công cụ AI.
5. **Slide và kịch bản demo** (bản nháp 25/12), không dùng số liệu chưa đo.

### Khôi: điều phối

1. Chốt phân công, tạo thư mục và nhánh (19–20/12).
2. Mỗi tối 15 phút: mỗi người nói đã xong gì, đang vướng gì.
3. Duyệt và gộp pull request.
4. **25/12:** kiểm tra kho đã công khai, đủ khai báo, chạy lại được từ đầu trên máy khác.

## Chung kết (26–27/12)

Tạo **kho mã mới** sau khi công bố đề.

| Người | Việc |
|---|---|
| Khôi | Đọc yêu cầu mới, chia việc, nộp bài |
| Trung | Chỉnh bộ giải theo yêu cầu mới |
| Lên | Cập nhật checker trước, sau đó chạy dữ liệu mới |
| Duy | Website và demo |
| Sang | Đo kết quả, khai báo, slide, tập thuyết trình cả nhóm |

## Thứ tự phụ thuộc

Checker (Lên) → phương pháp nền (Trung) → script đánh giá (Sang) → Kết tinh, Nung chảy (Trung) → AI trực giác (Lên) và góp ý sửa rập (Duy).

Nếu trễ, cắt theo thứ tự: AI dự báo, AI trò chuyện, AI trực giác. **Không cắt checker và bộ giải.**
