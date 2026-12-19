# Bộ giải Rust của Trung

Chạy từ thư mục `solver/`. Dùng Rust stable x86-64 (đã thử rustc 1.100.1) và bộ liên kết hệ thống. Trên Windows dùng MSVC và Windows SDK. Cargo cần tải các gói lần đầu nếu máy chưa có cache. Khi chạy, chương trình chỉ đọc dữ liệu cục bộ, không cần mạng hay Python.

~~~powershell
cargo build --release --locked
cargo test --release --locked
$exe = ".\target\release\fabric_rs.exe"
$inputFile = "../../BTC/train/set_000000.json"
& $exe $inputFile target/solution.json
& $exe check $inputFile target/solution.json
& $exe blf $inputFile target/base.json
& $exe crystal $inputFile target/crystal.json
& $exe bench ../../BTC/train target/benchmark.csv
~~~

Thay đường dẫn dữ liệu nếu cần. Trên Linux dùng `./target/release/fabric_rs`. Chọn tệp đầu ra riêng vì chương trình ghi đè tệp đích.

## Giao diện

- `fabric_rs [solve] input.json output.json [giây] [mục tiêu] [seed]` chạy toàn bộ. Mặc định 45 giây, tối đa 105 giây tìm kiếm để dành thời gian ghi JSON. Luồng chính giữ sẵn kết quả đã kiểm tra tốt nhất, kể cả phương án rỗng. Khi hết thời gian, luồng chính xuất kết quả này và tiến trình kết thúc. Giới hạn tìm kiếm không bao gồm thời gian ghi tệp cuối cùng.
- `blf` xếp lần lượt từng bộ trên khung chữ nhật bao mỗi mảnh, thử 0° và 90°, ưu tiên vị trí thấp nhất rồi trái nhất. Bỏ bộ chưa đủ.
- `crystal` giữ phương án BLF nếu tốt hơn hoặc bằng. Thử căn theo cạnh, đổi thứ tự, ghép cụm một hoặc hai bộ rồi lặp theo hai chiều. Mỗi bản sao được gán mã bộ riêng.
- `solve` tiếp tục từ mốc tốt nhất. Lần đầu ước lượng số bộ theo 82% diện tích. Nếu ước lượng quá cao, thử lại ở mức tốt nhất cộng một. Sau mỗi lần thành công tăng thêm một bộ. Seed mặc định 64 dùng Skyline, thử song song nhiều phương án, đặt mảnh nhỏ sau khi thu dải. Seed lẻ dùng bộ khởi tạo LBF của Sparrow. Truyền mục tiêu để thử một số bộ cụ thể sau bước Kết tinh. Ví dụ `fabric_rs input.json out.json 45 31 64`.
- `check input.json solution.json` chỉ kiểm tra. Trả mã 0 và in n, WA khi hợp lệ. Đây là bộ kiểm tra của solver, chưa thay cho checker độc lập của nhóm hoặc BTC.
- `bench thư_mục csv` chạy BLF và Kết tinh trên các tệp JSON trong thư mục. Mỗi lời giải được ghi vào bộ nhớ với 12 chữ số thập phân, đọc lại rồi kiểm tra. Sai một mẫu sẽ dừng lượt đo. CSV ghi WA theo mm², thời gian BLF và thời gian tăng thêm của Kết tinh theo ms, tính cả bước kiểm tra.

## Hình học và giới hạn

Dữ liệu theo đề, vải 6000 × 1500 mm. Hình tròn dùng đa giác ngoại tiếp 48 cạnh khi tìm kiếm với jagua-rs. Đầu ra chỉ ghi tâm. Bộ kiểm tra dùng bán kính thật, khớp phép xoay và dời theo thứ tự đỉnh, kiểm tra mép, số lượng và khoảng cách Euclid với sai số 0,000001 mm. Mọi vi phạm làm phương án bị loại.

Cận trên lấy giá trị nhỏ hơn giữa cận diện tích và cận có khe. Với rập lồi, diện tích tăng khi nới 0,5 mm bằng nửa chu vi cộng π/4. Với rập lõm, dùng cận dưới cho phần tăng bằng cạnh dài của khung bao trục tọa độ cộng π/4. Trên mỗi lát vuông góc với trục dài, phần nới thêm ít nhất 1 mm, hai đầu ngoài có thêm hai nửa đĩa. Cách này có thể cho cận lỏng hơn tính chính xác vùng nới.

## Thực nghiệm ngày 19/12/2026

Intel Core Ultra 7 155H, Windows x64, release, Rayon 4 luồng. Dữ liệu [BTC](https://github.com/miqua2308/ITHackathon/tree/74dc598ba24ae50e4b483cc6d452a932927db66c/train). Hai bước đầu không dùng ngẫu nhiên.

| Phương án | Tổng bộ | Tổng WA (m²) | Qua kiểm tra nội bộ |
|---|---:|---:|---:|
| BLF khung bao | 13.747 | 3.657,853 | 1.000/1.000 |
| BLF kết hợp Kết tinh | 14.559 | 3.338,092 | 1.000/1.000 |

[Chi tiết 1.000 mẫu](report.csv). Lượt đo mất 14,936 giây trên máy thử. Tăng 812 bộ trên 619 mẫu, 381 mẫu giữ nguyên. Chưa chạy toàn bộ bước Nung chảy trên 1.000 mẫu.

| Mẫu | BLF | Kết tinh | Toàn bộ, 45 giây, seed 64 |
|---|---:|---:|---:|
| 000000 | 23 | 24 | 31 |
| 000003 | 12 | 12 | 16 |
| 000015 | 8 | 8 | 10 |

[Đối chứng 15 mẫu](comparison.csv). Ngoài ba mẫu trên, chọn ngẫu nhiên với seed 64 thêm ba mẫu mỗi nhóm 9–16, 17–24, 25–32 và 33–40 mảnh. Trên 12 mẫu mới, Kết tinh đạt 201 bộ, bộ giải đầy đủ đạt 257 bộ. Tổng WA giảm từ 41,639 xuống 22,377 m². Kiểm tra chéo bằng Shapely tại máy thử, chưa có kết quả từ checker của nhóm hoặc BTC.

Các cột seed64_12s và seed65_12s ghi số bộ với mục tiêu Kết tinh cộng một. Các cột hard_n dùng mục tiêu lấy từ lượt chạy 45 giây trên chính mẫu đó. Cả hai phép thử giới hạn 12 giây mỗi lượt, chạy đồng thời tối đa bốn tiến trình. Seed 64 dùng Skyline, seed 65 dùng LBF. Đổi seed cũng đổi chuỗi ngẫu nhiên. Ba mẫu ban đầu để trống các cột chưa đo.

## Mã dùng lại và giấy phép

- [Sparrow 0.3.0](https://github.com/JeroenGar/sparrow/tree/6186a79ecc33ba74a4b559b74eb68910c830e073), [MIT](sparrow/LICENSE). Chỉ giữ thư viện, bỏ CLI khỏi workspace và kiểm tra thời hạn trong vòng lặp bên trong của `Separator::separate`.
- [jagua-rs 2.0.0](https://crates.io/crates/jagua-rs/2.0.0), [MPL-2.0](JAGUA-LICENSE), không sửa mã nguồn.
- [geo](https://crates.io/crates/geo), [rand](https://crates.io/crates/rand), [rayon](https://crates.io/crates/rayon), [serde](https://crates.io/crates/serde), [serde_json](https://crates.io/crates/serde_json) dùng MIT hoặc Apache-2.0. Phiên bản trong Cargo.lock.
- Tích hợp từ nguyên mẫu Rust của nhóm trước chung kết. Cần công khai và khai báo theo thể lệ. Tham khảo [nội dung B5.2](B5_2.md).
