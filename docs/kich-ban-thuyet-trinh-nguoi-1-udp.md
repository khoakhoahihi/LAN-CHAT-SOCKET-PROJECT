# Kịch bản nói — Người 1 (UDP discovery, danh sách peer, Wireshark UDP)

> Dành cho file `lanchat-thuyet-trinh.html`. Phần của Người 1 gồm **slide 3 "Tìm nhau bằng UDP"** (8 bước), **một đoạn Wireshark** và **hai số liệu UDP ở slide 10**.
> Quy ước: **[→]** là bấm phím mũi tên phải để sang bước tiếp theo. Chữ in nghiêng trong ngoặc là chỉ dẫn, không đọc.
> Tổng thời lượng: khoảng 4 phút 30 giây nếu nói vừa phải.

---

## Chuyển giao từ slide 2 (10 giây)

Slide 2 vừa nói UDP dùng để tìm nhau. Em nối thẳng vào:

> "Phần của em là bước đầu tiên của cả chương trình: làm sao ba máy vừa bật lên, chưa biết gì về nhau, mà vẫn tìm thấy nhau khi không có máy chủ nào ở giữa."

*(Slide 3 hiện ra. Màn hình có ba máy, caption: "Ba máy đã chạy. Mới bật, chưa ai biết ai.")*

---

## Slide 3 — Tìm nhau bằng UDP (khoảng 2 phút 30 giây)

**Bước 1** [→] *Khánh phát HELLO, gói cam bay qua switch tới Huy và Khoa*

> "Khánh bật app. Việc đầu tiên là gửi một gói **HELLO** tới cả mạng bằng **UDP broadcast**, cổng 9999. Em dùng UDP vì không cần kết nối trước, chỉ gửi một lần ra cả mạng là mọi máy đều nghe được. Nội dung gói là một dòng chữ: loại gói, mã định danh `peer_id`, tên, cổng TCP để người khác gọi lại, và trạng thái. Trong đó có `peer_id`, một mã 8 ký tự ngẫu nhiên sinh mỗi lần chạy. Em dùng mã này thay vì IP hay tên, vì hai người có thể trùng tên, và một người chạy lại thì tên vẫn giữ nhưng phiên đã khác."

**Bước 2** [→] *Hai vòng tròn cam nổ ra ở Huy và Khoa*

> "Huy và Khoa nghe được, nên biết trong mạng có Khánh. Có một điểm hay: trong gói không có địa chỉ IP. IP của Khánh lấy từ chính lệnh `recvfrom()` lúc nhận gói, nên không ai giả được IP trong nội dung gói."

**Bước 3** [→] *Huy trả lời, hàng "Huy" xuất hiện trong bảng danh sách*

> "Huy không chờ tới chu kỳ sau, mà trả lời **thẳng** cho Khánh bằng một gói HELLO riêng, gọi là unicast. Nhờ vậy Khánh thấy Huy ngay."

**Bước 4** [→] *Khoa trả lời, hàng "Khoa" xuất hiện*

> "Khoa cũng làm vậy. Khánh vừa bật xong là đã thấy đủ cả mạng, không phải ngồi chờ. Cơ chế này còn có một lợi ích khác. Nếu broadcast của một bên bị mất hoặc đi nhầm card mạng, nhưng bên kia vẫn nghe được, thì nhờ gói trả lời trực tiếp, hai bên vẫn thấy nhau."

**Bước 5** [→] *Thanh xám dài ra rồi về 0, hiện vòng tròn mỗi 3 giây*

> "Sau đó mỗi máy cứ **3 giây** phát lại HELLO một lần. Thanh nhỏ bên cạnh mỗi người cho biết đã bao lâu rồi mình chưa nghe thấy người đó. Cứ mỗi lần nghe được HELLO thì thanh về 0."

**Bước 6** [→] *Khoa gõ `/status away`, chip đổi sang màu cam*

> "Khi người dùng đổi trạng thái, ví dụ gõ `/status away`, máy gửi ngay một HELLO mới chứ không đợi hết 3 giây. Khánh thấy Khoa chuyển sang `away` gần như tức thì."

**Bước 7** [→] *Huy gõ `/quit`, hai gói GOODBYE bay đi, hàng Huy biến mất*

> "Còn khi một người thoát đàng hoàng thì máy gửi gói **GOODBYE**, và gửi **hai lần** cách nhau khoảng 0,1 giây. Lý do là UDP không đảm bảo gói tới nơi, nên gửi hai lần cho chắc. Nhận được là các máy khác xóa Huy ngay, không phải chờ."

**Bước 8** [→] *Máy Khoa chuyển xám, thanh chuyển đỏ, hàng Khoa biến mất*

> "Còn nếu một máy sập đột ngột, như rút điện hoặc mất mạng, thì không ai gửi GOODBYE được. Lúc này chương trình dựa vào **timeout**: quá **10 giây** không nghe thấy HELLO của ai thì người đó bị xóa khỏi danh sách và hiện thông báo offline. Luồng kiểm tra quét mỗi giây một lần. Ngưỡng 10 giây lớn hơn ba chu kỳ HELLO một chút, nên mất một hai gói UDP vẫn không bị xóa nhầm."

---

## Đoạn Wireshark (khoảng 1 phút 15 giây)

> **Lưu ý:** file HTML hiện chưa có slide chứa ảnh Wireshark, chỉ có dòng ghi chú ở slide 10. Nên chèn ảnh chụp vào ngay sau slide 3, hoặc mở Wireshark thật. Địa chỉ trong demo là IP minh họa (192.168.1.x), còn ảnh chụp là hai máy thật (192.168.0.38 và 192.168.0.254).

*(Chiếu ảnh Wireshark, bộ lọc `udp.port == 9999`)*

> "Đây là ảnh bắt gói trên hai máy thật. Bộ lọc là `udp.port == 9999`. Có bốn điều đọc được từ ảnh.
>
> Một, cột cổng luôn là 9999 sang 9999, đúng như thiết kế.
>
> Hai, máy `.254` gửi tại các giây 2,6, 5,6, 8,6, 11,6, 14,6, cách nhau đúng khoảng **3 giây**, đúng chu kỳ HELLO.
>
> Ba, máy `.38` mỗi lần gửi **hai gói gần như cùng lúc**: một tới `255.255.255.255` và một tới `192.168.0.255`, là địa chỉ broadcast của card mạng. Em làm vậy vì trên Windows, gói gửi tới `255.255.255.255` đôi khi đi nhầm sang card ảo như WSL hay VirtualBox.
>
> Bốn, ở giữa có các gói gửi tới một địa chỉ cụ thể, như từ `.38` tới `.254` rồi `.254` tới `.38`. Đó chính là cơ chế trả lời trực tiếp em vừa nói ở bước 3 và 4.
>
> Cột Len cho biết payload dài 35 hoặc 33 byte. Chênh nhau 2 byte vì tên của hai người dài khác nhau."

*(Nếu có thời gian, bấm vào một gói, mở phần Data cho cả lớp thấy dòng chữ `HELLO|...` bằng mắt.)*

---

## Slide 10 — Kết quả đo (chỉ nói hai số của mình, khoảng 20 giây)

**[→]** *"3,005 s — chu kỳ HELLO"*

> "Em đo chu kỳ HELLO thực tế là 3,005 giây, rất sát mục tiêu 3 giây."

**[→]** *"10,03 s — từ lúc máy sập đến lúc bị xóa"*

> "Từ lúc một máy sập đến lúc bị xóa khỏi danh sách là 10,03 giây, đúng ngưỡng 10 giây đã đặt."

> "Hai số còn lại là của bạn Khoa và bạn Khánh." *(Chuyển lời.)*

---

## Câu hỏi thầy cô có thể hỏi

| Câu hỏi | Trả lời ngắn |
|---|---|
| Vì sao dùng UDP, không dùng TCP để tìm nhau? | Lúc này chưa biết ai ở đâu nên chưa thể mở TCP. UDP broadcast gửi một lần cả mạng nghe được. Mất một gói cũng không sao vì 3 giây sau có gói mới. |
| Vì sao nhận diện bằng `peer_id`, không bằng IP hoặc tên? | Nhiều chương trình có thể chạy trên một máy (cùng IP). Hai người có thể trùng tên. `peer_id` sinh ngẫu nhiên mỗi lần chạy nên phân biệt được cả hai trường hợp. Chương trình cũng dùng `peer_id` để bỏ qua gói do chính mình phát ra. |
| Gói UDP bị mất thì sao? | HELLO lặp lại mỗi 3 giây nên mất vài gói không ảnh hưởng. GOODBYE gửi hai lần. Nếu cả hai gói vẫn mất thì timeout 10 giây xử lý. |
| Máy ở mạng khác (qua router) có thấy nhau không? | Không. Broadcast không đi qua router, nên chương trình chỉ tìm thấy các máy trong cùng mạng LAN. Đây đúng là phạm vi đề bài. |
| Có ai gửi gói giả được không? | Có thể, vì giao thức không mã hóa, không xác thực. Chương trình chỉ kiểm tra định dạng và bỏ qua âm thầm gói sai (sai số trường, sai UTF-8, `peer_id` hoặc cổng không hợp lệ). Bảo mật nằm ngoài phạm vi bài này. |
| Chạy nhiều bản trên một máy để thử thì sao? | Dùng `--broadcast 127.255.255.255` vì broadcast thường không đi qua loopback. |

---

## Mẹo khi nói

- Mỗi bước chỉ nói một ý. Caption trên slide đã là câu ngắn, hãy dùng nó làm câu mở rồi giải thích thêm một chút.
- Bấm [→] **trước** khi nói, để hình chạy cùng lúc với lời.
- Nếu hoạt ảnh đang chạy mà bấm tiếp, nó sẽ nhảy thẳng tới cuối bước. Dùng khi bị thiếu thời gian.
- Nếu bị cắt thời gian: bỏ bước 5 và bước 6 (chỉ cần một câu "cứ 3 giây phát lại, đổi trạng thái thì gửi ngay") và rút gọn đoạn Wireshark xuống còn hai ý: chu kỳ 3 giây và hai địa chỉ đích.
