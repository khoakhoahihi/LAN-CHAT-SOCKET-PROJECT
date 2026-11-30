# Báo cáo Wireshark UDP Task 1

## 1 Gói HELLO

![Gói HELLO của Huy1](images/01-hello.png)

**Hình 1.** Gói 49 chứa `HELLO|2735c91a|Huy1|5000|online`, gửi từ `127.0.0.1` đến `127.255.255.255`, cổng UDP đích 9999. Payload 31 byte có đủ loại thông điệp, peer_id, tên, cổng TCP và trạng thái; cổng 5000 trong nội dung là cổng TCP được quảng bá.

## 2 Chu kỳ HELLO

![HELLO của Huy2 được gửi định kỳ](images/02-chu-ky.png)

**Hình 2.** Lọc riêng HELLO của Huy2 và hiển thị Time theo **Seconds Since Previous Displayed Packet**. Từ dòng thứ hai, khoảng cách giữa các gói gần 3 giây, chẳng hạn 3,0139662 và 3,0066609 giây, phù hợp chu kỳ quảng bá 3 giây.

## 3 Trạng thái away

![HELLO chứa trạng thái away](images/03-away.png)

**Hình 3.** Sau lệnh `/status away`, gói 572 chứa `HELLO|d87fcbe8|Huy2|5001|away`. ID và cổng TCP giữ nguyên so với hình 2; trạng thái chuyển từ online sang away. Payload giảm từ 31 xuống 29 byte vì away ngắn hơn online hai byte. Ảnh xác nhận nội dung trạng thái được quảng bá, chưa đo độ trễ từ lúc nhập lệnh đến lúc gửi.

## 4 Hai gói GOODBYE

![Hai gói GOODBYE cách nhau khoảng 101 ms](images/04-goodbye.png)

**Hình 4.** Khi Huy2 thoát bằng `/quit`, Wireshark ghi nhận hai gói GOODBYE số 635 và 637 cách nhau 0,1009908 giây, khoảng 101 ms, phù hợp khoảng cách 100 ms theo quy ước nhóm. Gói 637 đang chọn chứa `GOODBYE|d87fcbe8`, dài 16 byte, khớp ID của Huy2.

## Phạm vi bằng chứng

Bốn ảnh minh họa định dạng HELLO, chu kỳ gửi, trạng thái away và hai GOODBYE trên loopback. Việc cập nhật hoặc xóa peer ở bên nhận cần đối chiếu thêm `/list` hoặc log ứng dụng.