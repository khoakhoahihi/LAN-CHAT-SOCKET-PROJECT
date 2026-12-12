# Kịch bản nói — Người 2 (giao thức TCP, framing, quản lý kết nối, Wireshark TCP)

> Dành cho file `lanchat-thuyet-trinh.html`. Phần của Người 2 gồm **slide 4 "Mở kết nối chat bằng TCP"** (6 bước), **slide 5 "Gửi một tin nhắn"** (5 bước), **một đoạn Wireshark TCP**, và vài câu ở **slide 8** về `Transport`.
> Quy ước: **[→]** là bấm phím mũi tên phải để sang bước tiếp theo. Chữ in nghiêng trong ngoặc là chỉ dẫn, không đọc.
> Tổng thời lượng: khoảng 5 phút nếu nói vừa phải.
> Trong slide, "Khánh" gọi cho "Khoa". Em đóng vai người trình bày nên nói "Khánh" và "Khoa" như trên màn hình.

---

## Chuyển giao từ slide 3 (10 giây)

Slide 3 kết thúc ở chỗ Khánh đã thấy Khoa trong danh sách. Em nối vào:

> "Bạn Huy vừa cho thấy các máy tìm ra nhau như thế nào. Từ danh sách đó, mỗi người có IP và cổng TCP của người kia. Phần của em là bước tiếp theo: từ địa chỉ đó mở một kết nối đáng tin cậy để nhắn tin."

*(Slide 4 hiện ra, caption: "Khánh đã thấy Khoa trong danh sách". Hai máy đã in sẵn dòng "[*] Khoa is online".)*

---

## Slide 4 — Mở kết nối chat bằng TCP (khoảng 2 phút)

**Bước 1** [→] *Khánh gõ `/chat Khoa`*

> "Khánh gõ `/chat Khoa`. Chương trình tra Khoa trong danh sách peer để lấy IP và cổng TCP, rồi gọi `connect()` tới đó. Em dùng TCP cho chat vì tin nhắn không được mất và phải đúng thứ tự."

**Bước 2** [→] *Ba gói SYN, SYN-ACK, ACK bay qua lại*

> "Việc đầu tiên là bắt tay ba bước SYN, SYN-ACK, ACK. Phần này do hệ điều hành tự làm, chương trình của em không phải viết gì. Xong ba bước này là kênh TCP đã mở."

**Bước 3** [→] *Gói tcp `INTRO|20|CHAT|3c91ab42|Khánh` bay từ Khánh sang Khoa*

> "Nhưng kênh TCP mới mở thì Khoa chưa biết ai vừa gọi mình. Cổng nguồn của kết nối TCP là một cổng tạm, nên nhìn từ cổng đó không biết được là ai. Vì vậy em quy định **frame đầu tiên trên mọi kết nối phải là `INTRO`**. Nó ghi ba thứ: loại kết nối (`CHAT` hay `FILE`), mã định danh `peer_id`, và tên. Phần loại kết nối rất quan trọng: nó cho bên nhận biết đây là kết nối chat hay kết nối gửi file, để chuyển cho đúng bộ phận xử lý."

**Bước 4** [→] *Gói `INTRO_OK|13|a1b2c3d4|Khoa` bay ngược lại*

> "Khoa trả lời `INTRO_OK` kèm `peer_id` và tên của mình. Khánh so `peer_id` này với người mình định gọi. Nếu khác, tức là địa chỉ đó đã đổi chủ, Khánh đóng kết nối và báo lỗi. Nhờ đó không bao giờ nhắn nhầm người. Cả hai bước đều có thời hạn chờ 5 giây, để một kết nối treo không giữ tài nguyên mãi."

**Bước 5** [→] *Đường xanh dương giữa hai máy sáng lên, máy in "Connected to Khoa"*

> "Bắt tay xong, kết nối chat mở. Từ giờ hai bên nhắn qua lại trên **cùng một kết nối này**, theo cả hai chiều. Mỗi cặp người chỉ có một kết nối chat."

**Bước 6** [→] *Khoa gửi `INTRO` tới Khánh, Khánh trả `INTRO_ERR|…|DUPLICATE|…` màu đỏ*

> "Có một tình huống khó: Khánh và Khoa **cùng gõ `/chat` nhau đúng lúc**. Khi đó sẽ có hai kết nối cho một cặp người. Em xử lý bằng một luật mà cả hai bên cùng áp dụng: **giữ kết nối do bên có `peer_id` nhỏ hơn khởi tạo**. Ở ví dụ này `3c91ab42` nhỏ hơn `a1b2c3d4`, nên Khánh giữ kết nối của mình và trả `INTRO_ERR` với mã `DUPLICATE` cho kết nối kia. Bên bị từ chối đóng kết nối rồi chờ tối đa 2 giây để dùng kết nối của bên kia. Vì hai bên theo cùng một luật nên không có chuyện mỗi bên giữ một kết nối khác nhau."

---

## Slide 5 — Gửi một tin nhắn (khoảng 1 phút 45 giây)

*(Caption: "Hai máy đã có kết nối chat")*

**Bước 1** [→] *Khánh gõ "Chào Khoa" rồi Enter*

> "Khánh gõ 'Chào Khoa' rồi Enter."

**Bước 2** [→] *Khung `MSG|10|Chào Khoa` hiện ra giữa màn hình*

> "Tin được đóng thành một **khung** có ba phần: loại, độ dài, nội dung, ngăn cách bằng dấu `|`. Em cần ghi độ dài vì **TCP là dòng byte, không có ranh giới giữa các tin**. Hai tin gửi liền nhau có thể tới cùng một lúc, hoặc một tin có thể tới làm hai lần. Có độ dài thì bên nhận biết chính xác phải đọc bao nhiêu.
>
> Chú ý: độ dài tính bằng **byte**, không phải ký tự. 'Chào Khoa' có 9 ký tự nhưng chữ 'à' trong UTF-8 chiếm 2 byte, nên độ dài là 10. Nếu tính theo ký tự thì bên nhận đọc thiếu một byte, và mọi tin sau đó bị lệch."

**Bước 3** [→] *Khung bay qua đường chat*

> "Khung đi qua kết nối chat. Một chi tiết nhỏ: mọi lần ghi lên cùng một socket đều qua **một khóa gửi chung**, để hai luồng ghi cùng lúc không xen byte của nhau vào giữa một khung."

**Bước 4** [→] *Máy Khoa in "[Khánh] Chào Khoa"*

> "Bên nhận đọc theo đúng thứ tự này: đọc **từng byte** cho đến khi gặp dấu `|` thứ hai, tức là xong phần loại và độ dài. Rồi gọi hàm `recv_exact` để đọc đủ **đúng 10 byte** nội dung, lặp `recv()` cho đến khi đủ. Em đọc từng byte ở phần đầu để không bao giờ đọc dư sang khung sau. Đọc dư là lỗi nguy hiểm nhất, vì trên kết nối gửi file, dữ liệu file nằm ngay sau khung mở đầu, đọc dư là nuốt mất đầu file.
>
> Khi gặp khung sai, ví dụ loại lạ, độ dài sai, hay header dài quá 32 byte, em **đóng kết nối ngay** chứ không cố đồng bộ lại. Độ dài tối đa của nội dung một khung là 65 536 byte."

**Bước 5** [→] *Khoa gõ "ok", gói `MSG|2|ok` bay ngược lại*

> "Khoa trả lời trên chính kết nối này. Khi một bên gõ `/leave`, nó gửi khung `BYE` rồi đóng, để bên kia biết đây là thoát đàng hoàng. Nếu kết nối đứt mà chưa nhận `BYE` thì được ghi là mất kết nối."

---

## Đoạn Wireshark TCP (khoảng 1 phút)

> **Lưu ý:** trong thư mục tôi không có ảnh chụp Wireshark TCP, nên dưới đây là lời nói mẫu và danh sách điều cần chỉ vào. **Đừng đọc số cụ thể cho tới khi bạn đã chụp ảnh thật và đối chiếu.** Bộ lọc gợi ý: `tcp.port == <cổng TCP của peer>`. Nên mở thêm *Follow TCP Stream* để cho thầy cô thấy chữ.

*(Chiếu ảnh bắt gói TCP)*

> "Đây là ảnh bắt gói của kết nối chat. Em chỉ ba chỗ.
>
> Một, ba dòng đầu là **SYN, SYN-ACK, ACK**, đúng bước bắt tay ba bước ở slide 4. Đây là phần hệ điều hành làm.
>
> Hai, ngay sau đó là gói đầu tiên có dữ liệu, và trong phần Data đọc được `INTRO|…|CHAT|…`. Gói trả lời là `INTRO_OK|…`. Đây chính là bước tự giới thiệu em thiết kế.
>
> Ba, các gói sau chứa `MSG|<độ dài>|<nội dung>`. Cột Len của gói bằng độ dài khung cộng phần header TCP/IP, và con số độ dài trong khung khớp với số byte nội dung. Khi bấm *Follow TCP Stream*, cả cuộc trò chuyện hiện thành chữ đọc được, vì giao thức của em là văn bản."

*(Việc cần làm trước khi thuyết trình: chụp một kết nối `/chat`, một tin `MSG` có chữ có dấu để chứng minh "độ dài tính bằng byte", và nếu được, một lần gõ `/leave` để thấy `BYE|0|`.)*

---

## Slide 8 — Bật và tắt đúng thứ tự (chỉ nói phần `Transport`, khoảng 30 giây)

*(Nếu slide này thuộc về Người 3 thì chỉ nói hai câu dưới khi được hỏi.)*

**[→] bước 1** *"Bật Transport trước: mở cổng TCP"*

> "Khi bật chương trình, `Transport` khởi động trước vì nó mở cổng TCP và chạy luồng chờ kết nối. Cổng này phải có trước thì bạn Huy mới có số cổng thật để ghi vào gói `HELLO`."

**[→] bước 5** *"Rồi đóng từng kết nối TCP bằng BYE"*

> "Khi thoát, sau khi báo `GOODBYE` qua UDP, `Transport.stop()` gửi `BYE` cho từng cuộc chat rồi mới đóng socket, để bên kia thấy thoát đàng hoàng."

---

## Câu hỏi thầy cô có thể hỏi

| Câu hỏi | Trả lời ngắn |
|---|---|
| Vì sao cần `INTRO`, sao không dùng IP của người gọi? | Cổng nguồn TCP là cổng tạm, và nhiều chương trình có thể cùng chạy trên một IP. `INTRO` cho biết chính xác ai gọi và gọi để chat hay để gửi file. |
| Vì sao phải ghi độ dài trong khung? | TCP là dòng byte, không giữ ranh giới tin nhắn. Có độ dài thì bên nhận đọc đúng và đủ, không bị dính hay thiếu tin. |
| Vì sao độ dài tính theo byte? | Chữ tiếng Việt có dấu chiếm nhiều byte trong UTF-8. Nếu tính ký tự thì lệch byte và hỏng các khung sau. |
| Hai người cùng gọi nhau thì sao? | Mỗi cặp chỉ giữ một kết nối. Cả hai theo cùng luật: giữ kết nối do bên có `peer_id` nhỏ hơn khởi tạo. Bên kia nhận `DUPLICATE`, chờ tối đa 2 giây rồi dùng kết nối còn lại. |
| Khung bị sai thì sao? | Đóng kết nối ngay với lý do `protocol_error`, không cố đồng bộ lại luồng byte. |
| Sao không dùng một kết nối cho cả chat lẫn file? | File lớn chiếm socket chat sẽ chặn mọi tin nhắn phía sau. Mỗi lần gửi file mở một kết nối riêng nên vẫn chat được trong lúc truyền. *(Phần này thuộc Người 3, nhưng kết nối do `Transport` phân loại nên em vẫn nên biết trả lời.)* |
| Có phát hiện sớm kết nối chết không? | Chưa. Giao thức v1 không có heartbeat. Một kết nối chết chỉ bị phát hiện khi gửi tin tiếp theo. Đây là giới hạn đã biết và đã ghi trong tài liệu giao thức. |

---

## Mẹo khi nói

- Bấm [→] **trước** khi nói để hình chạy cùng lời.
- Bước 6 của slide 4 là phần khó nhất. Nếu thiếu thời gian, nói gọn: "hai bên cùng gọi nhau thì giữ kết nối của bên có `peer_id` nhỏ hơn, bên kia nhận `DUPLICATE`".
- Nếu bị cắt thời gian: bỏ đoạn Wireshark xuống còn hai ý (bắt tay ba bước rồi `INTRO`; khung `MSG` có độ dài) và bỏ phần slide 8.
