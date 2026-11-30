# Chuẩn bị và ghi kết quả demo

Đề yêu cầu demo 10 phút trên ít nhất hai máy. Tài liệu này gồm cách chuẩn bị, kịch bản và bảng ghi kết quả. Sau demo, điền bảng ở mục 5 rồi gửi cho Khánh để đưa vào báo cáo.

## 1. Trước buổi demo (làm ở cả hai máy)

1. Cài Python 3.10 trở lên, chạy `python --version` để kiểm tra.
2. Lấy mã nguồn mới nhất:
   ```bash
   git clone https://github.com/khoakhoahihi/LAN-CHAT-SOCKET-PROJECT.git
   cd LAN-CHAT-SOCKET-PROJECT
   git log --oneline -1
   ```
   Hai máy phải ra cùng một mã commit (hiện là `46ac2c8`).
3. Nối hai máy vào **cùng một mạng Wi-Fi**. Wi-Fi công cộng hoặc của trường hay chặn các máy nói chuyện với nhau; nếu vậy hãy bật điểm phát Wi-Fi từ điện thoại và nối cả hai máy vào đó.
4. Tường lửa Windows: lần đầu chạy, khi hộp thoại hiện ra thì chọn **Allow** cho Python ở cả mạng Private và Public. Nếu lỡ bấm Cancel thì vào Windows Defender Firewall, Allow an app, bật Python cho cả hai loại mạng.
5. Tạo một file khoảng 100 MB để đo tốc độ gửi file:
   ```powershell
   fsutil file createnew test100mb.bin 104857600
   ```
6. Chạy thử một lần, trước giờ demo ít nhất 15 phút.

## 2. Chạy chương trình

Mỗi máy một tên khác nhau, chạy trong thư mục mã nguồn:

```bash
python main.py --name Quan
python main.py --name Minh
```

Thêm `--gui` để dùng cửa sổ thay cho console. Cổng TCP mặc định 5000 trùng nhau cũng được vì khác máy. Nếu hai máy mãi không thấy nhau sau 10 giây, xem mục 6.

## 3. Kịch bản 10 phút

| Phút | Việc làm | Điều cần cho thầy thấy |
|---|---|---|
| 0 đến 1 | Chạy chương trình ở máy A, rồi máy B | dòng `Listening on TCP port` và `Broadcasting presence on UDP port 9999`; máy A báo `Minh is online` |
| 1 đến 2 | `/list` | tên, IP thật của máy kia và trạng thái |
| 2 đến 3 | Máy B gõ `/status away`, máy A gõ `/list` | trạng thái đổi trong khoảng 1 giây |
| 3 đến 5 | `/chat Minh`, nhắn qua lại hai chiều (có tiếng Việt) | tin đến ngay; khi đang gõ dở mà có tin đến, dòng đang gõ không bị hỏng |
| 5 đến 6 | Máy C hoặc máy B nhắn khi A đang chat với người khác (nếu có máy thứ ba) | thông báo `New message from ... (1 unread)`, rồi `/chat` sang để thấy tin cũ |
| 6 đến 8 | `/send test100mb.bin`, vừa gửi vừa nhắn tin | phần trăm tiến độ chạy; chat vẫn hoạt động trong lúc gửi; file đến thư mục `downloads/` |
| 8 đến 9 | Tắt đột ngột một máy (đóng cửa sổ hoặc Ctrl+C), nhìn máy còn lại | thông báo offline; chương trình không crash |
| 9 đến 10 | Gõ `/xyz` (lệnh sai), `/chat TenKhongTonTai`, `/send fileKhongCo` | thông báo lỗi ngắn gọn, không crash |

Nên mở thêm Wireshark ở một máy với bộ lọc `udp.port == 9999` để thầy thấy HELLO mỗi 3 giây, và `tcp.port == 5000` để thấy bắt tay TCP.

## 4. Cần đo trong lúc demo

- Thời gian gửi file 100 MB: bấm đồng hồ từ lúc gõ `/send` đến khi hiện `Done`.
- Thời gian từ lúc máy B `/status away` đến lúc máy A thấy `Minh is now away`.
- Thời gian máy A báo offline sau khi tắt đột ngột máy B (mong khoảng 10 giây).

## 5. Bảng ghi kết quả (điền sau demo)

| Mục | Kết quả | Ghi chú |
|---|---|---|
| Ngày, địa điểm, loại mạng (Wi-Fi nào) | | |
| Máy A: hệ điều hành, Python, IP | | |
| Máy B: hệ điều hành, Python, IP | | |
| Hai máy có thấy nhau không, sau bao lâu | | |
| `/list` có hiện đúng IP máy kia không | | |
| Đổi `away` thấy ở máy kia sau (giây) | | |
| Chat hai chiều, có tiếng Việt | | |
| Chat khi đang gửi file vẫn chạy | | |
| Gửi file 100 MB mất (giây) | | |
| File nhận có mở được, đúng dung lượng | | |
| Tắt đột ngột: báo offline sau (giây) | | |
| Lệnh sai, tên sai, file sai có báo lỗi, không crash | | |
| Có phải cho Python qua tường lửa không | | |
| Có sự cố nào, đã xử lý thế nào | | |

## 6. Nếu hai máy không thấy nhau

1. Chờ 10 giây rồi gõ `/list` lại.
2. Kiểm tra cùng một mạng Wi-Fi: chạy `ipconfig` ở cả hai máy, 3 số đầu của IP phải giống nhau (ví dụ `192.168.1.x`).
3. Kiểm tra tường lửa đã cho Python qua cả hai máy (mục 1.4).
4. Wi-Fi có thể chặn broadcast: thử điểm phát Wi-Fi từ điện thoại.
5. Chỉ định địa chỉ broadcast thủ công, ví dụ mạng `192.168.1.x`:
   ```bash
   python main.py --name Quan --broadcast 192.168.1.255
   ```
6. Mọi máy phải dùng cùng cổng UDP (mặc định 9999, tham số `--udp-port`).
