# AGENTS.md: hướng dẫn cho mọi trợ lý AI

**Đọc hết file này trước khi trả lời hoặc sửa bất cứ thứ gì.** Đây là nguồn hướng dẫn duy nhất cho mọi công cụ AI; `CLAUDE.md`, `GEMINI.md` và `.github/copilot-instructions.md` chỉ trỏ về đây. Cần đổi hướng dẫn thì sửa file này.

## 1. Bắt đầu

1. Đọc file này, rồi `README.md` để biết trạng thái, phân công và mốc thời gian.
2. Xem cấu trúc thư mục thực tế. Không giả định một file, lệnh hay module đã tồn tại.
3. Hỏi người dùng là ai và đang làm phần nào nếu chưa rõ. Chỉ sửa trong phạm vi đó.
4. Trả lời bằng **tiếng Việt**, ngắn gọn, dễ hiểu.

Thứ tự ưu tiên khi nguồn mâu thuẫn: **đề thi và Thể lệ của BTC** > quyết định mới nhất của nhóm > file này > README > bản nháp thuyết minh. Thấy mâu thuẫn thì báo, đừng tự chọn im lặng.

## 2. Dự án

"Tấm vải biết nói" là dự án dự thi IT Hackathon 2026: xếp nhiều bộ rập hoàn chỉnh nhất lên tấm vải, kèm lớp tư vấn sửa rập và tái sử dụng vải thừa.

**Trạng thái 19/12/2026:** chỉ có tài liệu, chưa có mã nguồn. Ngôn ngữ lập trình chưa chốt (đề xuất Rust hoặc C++ cho bộ giải). Chưa có lệnh build hay test; khi có thì bổ sung vào mục 7.

## 3. Luật bài toán (bắt buộc)

Tóm tắt từ đề thi. Khi viết mã, đối chiếu lại file `02 - Đề thi IT Hackathon 2026.docx.pdf`.

- Vải: L = 6000, W = 1500 (mm). Gốc (0, 0) ở góc dưới-trái, x sang phải, y hướng lên.
- Mục tiêu: tối đa n, số bộ hoàn chỉnh. WA = L × W − n × A_bộ. Tổng WA bằng nhau (lệch dưới 0,01 mm²) thì xét thời gian chạy.
- Mảnh là đa giác đơn (có thể lõm) hoặc hình tròn. Được xoay góc bất kỳ và dời; **cấm lật, cấm đổi kích thước**.
- Khoảng cách giữa hai mảnh bất kỳ ≥ 1 mm, kể cả cùng bộ. Được chạm mép vải. Được lồng vào chỗ lõm nếu vẫn đủ khe.
- Sai số của checker: 0,000001 mm. In ít nhất 9 chữ số thập phân và chừa biên an toàn lớn hơn sai số này.
- Giới hạn một bộ: tối đa 30 loại mảnh, 40 mảnh; mỗi đa giác 3–256 đỉnh.
- Thời gian tối đa 2 phút mỗi bộ dữ liệu. Nhóm đặt ngưỡng dừng nội bộ 110 giây.
- **Cấm** truy cập mạng khi bộ giải chạy. **Cấm** nhận diện bộ test để trả bố cục dựng sẵn.

Đầu vào:

```json
{"L": 6000, "W": 1500, "pieces": [
  {"id": "R1", "quantity": 2, "vertices": [[0,0],[60,0],[60,80],[0,80]]},
  {"id": "C1", "quantity": 1, "radius": 50}
]}
```

Đầu ra (đỉnh giữ nguyên số lượng và thứ tự; hình tròn chỉ ghi tâm):

```json
{"placements": [
  {"set_id": 1, "piece_id": "R1", "vertices": [[0,0],[60,0],[60,80],[0,80]]},
  {"set_id": 1, "piece_id": "R1", "vertices": [[180,0],[180,60],[100,60],[100,0]]},
  {"set_id": 1, "piece_id": "C1", "center": [260, 50]}
]}
```

**Điểm đề chưa rõ:** có chỗ nói một vi phạm khe làm cả lời giải n = 0, chỗ khác nói chỉ trừ bộ vi phạm. Nhóm cần hỏi BTC; trước mắt coi mọi vi phạm là hỏng cả lời giải.

## 4. Thiết kế hiện tại

- **Bộ giải:** Kết tinh (ghép cụm, lặp lại) → Nung chảy (thêm bộ n + 1, gỡ chồng lấn) → Tôi (tinh chỉnh chính xác, kiểm tra).
- `set_id` chỉ là nhãn: xếp chung mọi mảnh rồi chia bộ sau cùng.
- Cận trên: n ≤ ⌊(L + 1)(W + 1) / A⁺⌋, với A⁺ là tổng diện tích các mảnh của một bộ sau khi nới mỗi mảnh 0,5 mm. Chạm cận thì dừng.
- **AI trực giác:** gợi ý cặp mảnh và góc xoay; chạy cục bộ.
- **AI dự báo:** xếp hạng phương án sửa rập; là hướng mở rộng.
- **AI trò chuyện:** diễn giải số liệu của bộ giải bằng tiếng Việt; chỉ nằm trên website.

Các nguyên tắc không được phá:

1. AI đề xuất, hình học kiểm chứng, con người quyết định.
2. Luôn giữ một lời giải hợp lệ tốt nhất để trả về khi hết giờ.
3. Bài nộp chính thức dùng **rập gốc**. Sửa rập chỉ là tư vấn, tách khỏi bộ giải.
4. Kết luận hợp lệ bằng hình học vector, không dựa vào ảnh bitmap.

## 5. Trung thực

- Không bịa kết quả, số liệu, hình ảnh hay trích dẫn. Chưa chạy thì nói chưa chạy.
- Nhóm **chưa có kết quả thực nghiệm** tính đến 19/12/2026. Số 515 → 503 bộ trong bản nháp là **cận lý thuyết** trên ví dụ của đề, không phải số bộ đã xếp được.
- Không viết "chưa ai từng làm". Sửa rập khi xếp đã có FittedGenes (2026) và WasteBanned (2024).
- Lõi xếp hình là thuật toán tối ưu; đừng gọi cả hệ thống là học máy.

## 6. An toàn và tuân thủ

- Không commit hoặc chép vào tài liệu chung: MSSV, SĐT, email, địa chỉ, ngày sinh, khóa API, mật khẩu. File hồ sơ đăng ký phải nằm ngoài git.
- Không xóa, ghi đè file của người khác, commit, push hay gửi nội dung ra ngoài khi người dùng chưa yêu cầu.
- File `.docx` và `.pdf` không gộp được bằng git: kiểm tra có ai đang sửa trước khi ghi đè.
- Dùng thư viện hoặc mã nguồn mở thì ghi tên, nguồn và giấy phép.
- **Sau khi hỗ trợ một việc đáng kể, nhắc người dùng thêm một dòng vào bảng "Khai báo công cụ AI" trong README.** Đây là yêu cầu của Thể lệ.
- Mã viết trước chung kết chỉ được dùng nếu đã công khai trước ngày khai mạc 26/12 và khai báo đầy đủ. Ở chung kết phải tạo kho mã mới sau khi công bố đề.

## 7. Khi viết mã

Chưa có mã nguồn. Thứ tự nên làm: **checker nội bộ → đọc dữ liệu → phương pháp nền → bộ giải → AI trực giác → website**.

- Thay đổi nhỏ, đúng phạm vi; không tự thêm thư viện lớn khi chưa hỏi.
- Mọi lời giải phải qua checker nội bộ trước khi xuất.
- Ca kiểm thử nên có: khe đúng 1 mm, chạm mép, lồng chỗ lõm, hình tròn, mảnh bị lật, thiếu mảnh, không có bộ nào xếp vừa.
- Dùng hạt giống ngẫu nhiên cố định khi so sánh; ghi rõ máy chạy, số file và thời gian.

Lệnh cài đặt, chạy và kiểm thử: _bổ sung khi có mã nguồn_.

## 8. Trước khi báo hoàn thành

- [ ] Đúng luật ở mục 3 và không phá nguyên tắc ở mục 4
- [ ] Đã chạy kiểm thử, hoặc nói rõ là chưa chạy
- [ ] Không có thông tin cá nhân hay khóa bí mật
- [ ] README hoặc file này được cập nhật nếu trạng thái dự án thay đổi
- [ ] Tóm tắt cho người dùng: đã sửa gì, còn gì chưa chắc, việc tiếp theo
