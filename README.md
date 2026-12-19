# Tấm vải biết nói

Hệ thống giác sơ đồ ứng dụng AI, biết góp ý sửa rập và tái sinh vải thừa.
Dự án tham gia **IT Hackathon 2026** (Trường Đại học Quốc tế, ĐHQG-HCM).

> **Trạng thái (19/12/2026):** đã có [bộ giải Rust và hướng dẫn chạy](solver/README.md) trên nhánh phát triển. Đã kiểm tra BLF và Kết tinh trên 1.000 mẫu, bản đầy đủ trên 15 mẫu. Xem [góp ý B5.2 của Trung](solver/B5_2.md).
>
> **Dùng công cụ AI?** Cho nó đọc [AGENTS.md](AGENTS.md) trước tiên.

## Bài toán

Xếp được **nhiều bộ rập hoàn chỉnh nhất** lên tấm vải 6000 × 1500 mm. Các mảnh được xoay tự do, không được lật, và phải cách nhau ít nhất 1 mm. Mỗi bộ dữ liệu chạy tối đa 2 phút.

## Ý tưởng

| Tấm vải "nói" | Hệ thống làm | Vai trò của AI |
|---|---|---|
| "Tôi chứa được n bộ." | Giải đúng đề với rập gốc | **AI trực giác:** gợi ý cặp mảnh và góc xoay |
| "Sửa mảnh này vài mm, tôi cho thêm một bộ." | Tìm mảnh gây tắc, đề xuất mức sửa nhỏ | **AI dự báo** (hướng mở rộng) |
| "Phần thừa của tôi còn dùng được." | Dồn vải thừa thành mảng lớn | **AI trò chuyện:** giải thích bằng tiếng Việt |

Nguyên tắc: **AI đề xuất, hình học kiểm chứng, con người quyết định.**

Bộ giải gồm ba bước:

1. **Kết tinh:** ghép 1–2 bộ thành cụm khít rồi lặp lại, để sớm có lời giải hợp lệ.
2. **Nung chảy:** thêm bộ thứ n + 1, cho chồng lấn tạm thời rồi gỡ dần.
3. **Tôi:** tinh chỉnh bằng hình học chính xác và kiểm tra trước khi xuất.

## Tài liệu

| File | Nội dung |
|---|---|
| [Đề thi](<02 - Đề thi IT Hackathon 2026.docx.pdf>) | Đề chính thức, **nguồn đúng nhất** về luật bài toán |
| [Thể lệ](The_le_IT_Hackathon_IU.pdf) | Quy định, lịch trình, tiêu chí chấm |
| [Bản nháp thuyết minh](Thuyet_minh_nhap_Tam_vai_biet_noi.docx) | Nội dung A1, A2 và B1–B6 |
| [AGENTS.md](AGENTS.md) | Hướng dẫn cho mọi công cụ AI |

Liên kết của BTC: [trang demo](https://it-hackathon-2026.vercel.app/) · [dataset 1000 file](https://github.com/miqua2308/ITHackathon)

## Phân công

Phân công đề xuất, nhóm chốt lại trong buổi họp. **Việc cụ thể, hạn và tiêu chí hoàn thành: [PHAN_CONG.md](PHAN_CONG.md).**

| Thành viên | Phần thuyết minh | Mảng phụ trách |
|---|---|---|
| Khôi (trưởng nhóm) | A1–A2, B5.1, B6 | Điều phối, ghép bài, nộp |
| Trung | B5.2 nội dung 2 | Bộ giải |
| Lên | B3, B5.2 nội dung 1 và 3 | Dữ liệu, AI trực giác |
| Duy | B2, B5.2 nội dung 4 và 5 | Lớp tư vấn, AI trò chuyện, website |
| Sang | B1, B4, khai báo AI | Kiểm thử, đánh giá, trình bày |

Mỗi người tự trả lời cho phần của mình: **giữ gì, bỏ gì, thêm ý riêng nào, chứng minh thế nào**, rồi viết lại bằng lời của mình.

## Mốc thời gian

| Thời gian | Việc |
|---|---|
| 19/12, 20:00 | Họp chốt ý tưởng và tên đề tài |
| 20/12, 12:00 | Mọi người nộp phần viết |
| 20/12, 20:00 | Nộp hồ sơ (hạn của BTC: 23:59) |
| 21–22/12 | Chấm vòng loại, công bố danh sách |
| 26/12, 09:00 – 27/12, 11:00 | Thi lập trình 24+ giờ (dự kiến) |
| 27/12, 13:00 | Thuyết trình chung kết |

## Cách làm việc

1. Tạo nhánh riêng, ví dụ `trung/bo-giai`; không đẩy thẳng lên `main`.
2. Mở pull request và nhờ một người khác xem.
3. File Word không gộp tự động được: **mỗi lúc chỉ một người sửa**, hoặc gửi phần của mình cho Khôi ghép.
4. Không đưa lên git hồ sơ có thông tin cá nhân, khóa API hay mật khẩu.

**Lưu ý Thể lệ:** mã viết trước chung kết chỉ được dùng nếu đã công khai trước ngày khai mạc 26/12 và được khai báo đầy đủ. Ở chung kết, đội phải tạo kho mã mới sau khi công bố đề.

## Khai báo công cụ AI

Ai dùng AI thì thêm một dòng. Không khai báo có thể bị trừ đến 30 điểm hoặc truất quyền thi.

| Ngày | Người dùng | Công cụ | Dùng để làm gì |
|---|---|---|---|
| 19/12/2026 | _điền tên_ | Claude (Anthropic) | Lên ý tưởng, tìm tài liệu, soạn bản nháp thuyết minh, README và AGENTS.md |
| 19/12/2026 | Trung (phần bộ giải) | ChatGPT / Codex (OpenAI) | Phát triển và tích hợp bộ giải Rust, hỗ trợ thử nghiệm, kiểm tra đầu ra và soạn góp ý B5.2 |
