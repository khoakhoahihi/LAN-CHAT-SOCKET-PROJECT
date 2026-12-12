"""Hằng số, hàm kiểm tra và hàm đọc/ghi frame của giao thức LAN Chat v1.

Đặc tả: docs/protocol.md. File này chỉ gồm hằng số, exception và hàm thuần:
không tạo luồng, không giữ trạng thái, không print, không khóa
(khóa gửi do transport.py giữ).
"""

from __future__ import annotations

import re
import secrets
import unicodedata

UDP_PORT = 9999
DEFAULT_TCP_PORT = 5000
HELLO_INTERVAL = 3.0
PEER_TIMEOUT = 10.0
CLEANUP_INTERVAL = 1.0
UDP_RECV_TIMEOUT = 0.5
UDP_RETRY_INTERVAL = 0.1
UDP_RECV_BUFSIZE = 65_535
MAX_DATAGRAM = 512
MAX_HEADER = 32
MAX_FRAME_PAYLOAD = 65_536
FILE_CHUNK = 65_536
MAX_FILE_SIZE = 2_147_483_648
CONNECT_TIMEOUT = 3.0
INTRO_TIMEOUT = 5.0
FILE_IDLE_TIMEOUT = 15.0
FILE_DONE_TIMEOUT = 10.0
DUPLICATE_WAIT = 2.0
GOODBYE_REPEAT = 2
GOODBYE_GAP = 0.1
PROGRESS_STEP = 1
MAX_NAME_LEN = 20

VALID_STATUSES = frozenset({"online", "away"})
CONN_KINDS = frozenset({"CHAT", "FILE"})
FRAME_TYPES = frozenset({
    "INTRO", "INTRO_OK", "INTRO_ERR", "MSG", "BYE",
    "FILE_META", "FILE_DONE", "FILE_ERR",
})
INTRO_ERR_CODES = frozenset({"BAD_INTRO", "DUPLICATE", "SHUTTING_DOWN"})
FILE_ERR_CODES = frozenset({"BAD_META", "TOO_LARGE", "IO_ERROR", "CANCELLED"})

FIELD_SEP = "|"

_HEX8_RE = re.compile(r"[0-9a-f]{8}")

# Lỗi do DỮ LIỆU NHẬN TỪ MẠNG sai luật giao thức: loại frame lạ, LEN sai, UTF-8 hỏng, tên/ID không hợp lệ...
# transport.py bắt lỗi này, đóng kết nối và báo lý do protocol_error. Không cố gỡ rối luồng byte.
# Khác ValueError: ValueError là lỗi do CHÍNH CODE CỦA MÌNH gọi hàm sai (vd gửi tin có xuống dòng).
class ProtocolError(Exception):
    """Dữ liệu nhận từ mạng không đúng định dạng giao thức."""

# Bên kia đã đóng kết nối (recv trả b"") khi mình chưa đọc đủ dữ liệu cần thiết.
# Kế thừa ConnectionError (con của OSError), nên chỗ nào chỉ cần `except OSError` là bắt được cả
# mất kết nối lẫn mọi lỗi socket khác, không phải liệt kê từng loại.
class ConnectionClosed(ConnectionError):
    """Bên kia đã đóng kết nối (recv trả về b"") trước khi nhận đủ dữ liệu."""

FORBIDDEN_NAME_CHARS = frozenset('/\\:*?"<>')
RESERVED_NAMES = frozenset(
    {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}
)


# Trả True nếu chuỗi có ký tự điều khiển (nhóm Unicode Cc: \x00-\x1f, \x7f, \x80-\x9f), trừ tab.
# Dùng để chặn mã điều khiển terminal (ANSI escape: xoá màn hình, đổi tiêu đề, ghi đè dòng...) lọt vào tin nhắn.
def _has_control(text: str) -> bool:
    return any(unicodedata.category(ch) == "Cc" and ch != "\t" for ch in text)


# Kiểm tra tên hiển thị của peer. Hợp lệ khi: dài 1-20 ký tự; không toàn chữ số (để /chat <số> không mơ hồ);
# không có '|' (dấu ngăn cách trường), khoảng trắng, ký tự điều khiển, hay / \ : * ? " < > (cấm trong tên file Windows,
# vì tên được dùng đặt tên file log); không là '!', không kết thúc bằng dấu chấm, không trùng tên thiết bị Windows (CON, NUL...).
# Dùng ở cả hai phía: bắt buộc với tên của mình (main.py) và để kiểm tra tên nhận từ mạng (HELLO, INTRO).
def is_valid_name(name: str) -> bool:
    """Tên 1–20 ký tự, không toàn chữ số, không chứa '|', khoảng trắng hay ký tự điều khiển."""
    if not isinstance(name, str):
        return False
    if not 1 <= len(name) <= MAX_NAME_LEN:
        return False
    if name.isdigit():
        return False
    for ch in name:
        if ch == FIELD_SEP or ch.isspace() or unicodedata.category(ch) == "Cc" or ch in FORBIDDEN_NAME_CHARS:
            return False
    if name == "!" or name.endswith(".") or name.split(".")[0].lower() in RESERVED_NAMES:
        return False
    return True

# peer_id (và cả file_id) phải là đúng 8 ký tự hex THƯỜNG [0-9a-f]. fullmatch nên thừa/thiếu ký tự đều sai.
def is_valid_peer_id(peer_id: str) -> bool:
    """peer_id (và file_id) là đúng 8 ký tự hex thường."""
    return isinstance(peer_id, str) and _HEX8_RE.fullmatch(peer_id) is not None

# Trạng thái chỉ được là "online" hoặc "away" (VALID_STATUSES).
def is_valid_status(status: str) -> bool:
    """Trạng thái là 'online' hoặc 'away'."""
    return isinstance(status, str) and status in VALID_STATUSES

# Sinh định danh ngẫu nhiên 8 ký tự hex (4 byte từ secrets.token_hex, khoảng 4,3 tỷ giá trị).
# Dùng làm peer_id (mỗi lần chạy chương trình) và file_id (mỗi lần gửi file).
def new_id() -> str:
    """Sinh id ngẫu nhiên 8 ký tự hex thường, dùng cho peer_id và file_id."""
    return secrets.token_hex(4)

_SEP_BYTE = FIELD_SEP.encode("ascii")
_TYPE_RE = re.compile(r"[A-Z_]{1,16}")
_LEN_RE = re.compile(r"0|[1-9][0-9]*")

# Đọc ĐÚNG n byte từ socket. TCP là luồng byte nên một lần recv có thể trả ít hơn yêu cầu, vì vậy phải lặp.
# - n == 0 trả b"" ngay; n âm thì ValueError, n không phải int thì TypeError (lỗi của code mình).
# - Mỗi lần recv tối đa FILE_CHUNK byte để không cấp phát bộ đệm khổng lồ khi n rất lớn.
# - Bên kia đóng giữa chừng (recv trả b"") -> ConnectionClosed kèm số byte đã nhận/cần nhận.
# - Không bắt timeout/OSError: để lan lên cho nơi gọi xử lý.
def recv_exact(sock, n: int) -> bytes:
    """Đọc đúng n byte từ sock; bên kia đóng giữa chừng thì raise ConnectionClosed."""
    if not isinstance(n, int) or isinstance(n, bool):
        raise TypeError("n phải là int")
    if n < 0:
        raise ValueError("n không được âm")
    if n == 0:
        return b""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(min(n - len(buf), FILE_CHUNK))
        if not chunk:
            raise ConnectionClosed(f"kết nối bị đóng sau {len(buf)}/{n} byte")
        buf += chunk
    return bytes(buf)

# Gửi một frame TYPE|LEN|PAYLOAD lên socket. Kiểm tra đầu vào trước khi gửi (lỗi do code mình -> ValueError/TypeError):
# ftype phải thuộc FRAME_TYPES, payload là bytes và không quá MAX_FRAME_PAYLOAD (64 KiB).
# Ghép header + payload rồi gửi bằng MỘT lần sendall để hai phần đi liền nhau.
# Hàm KHÔNG tự khoá: nhiều luồng cùng ghi một socket phải tự đi qua send_lock (transport.py giữ khoá này).
def send_frame(sock, ftype: str, payload: bytes) -> None:
    """Gửi một frame TYPE|LEN|PAYLOAD bằng một lần sendall; không tự khóa."""
    if not isinstance(ftype, str):
        raise TypeError("ftype phải là str")
    if ftype not in FRAME_TYPES:
        raise ValueError(f"loại frame không hợp lệ: {ftype!r}")
    if not isinstance(payload, (bytes, bytearray)):
        raise TypeError("payload phải là bytes")
    if len(payload) > MAX_FRAME_PAYLOAD:
        raise ValueError(f"payload {len(payload)} byte vượt quá {MAX_FRAME_PAYLOAD}")
    header = f"{ftype}{FIELD_SEP}{len(payload)}{FIELD_SEP}".encode("ascii")
    sock.sendall(header + payload)

# Đọc một frame, trả (loại, payload). Các bước:
# 1) Đọc header TỪNG BYTE cho tới khi gặp dấu '|' thứ hai. Phải đọc từng byte vì trên kết nối gửi file, ngay sau
#    FILE_META là byte thô của file: đọc "cục lớn" sẽ nuốt mất phần đầu file. Header quá MAX_HEADER (32) -> ProtocolError.
# 2) Giải mã ASCII; kiểm tra TYPE (chữ hoa/gạch dưới, thuộc FRAME_TYPES) và LEN (số không có số 0 đầu, không âm, <= 64 KiB).
# 3) Đọc đúng LEN byte payload bằng recv_exact.
# Lỗi: dữ liệu sai luật -> ProtocolError; bên kia đóng (kể cả ngay byte đầu tiên) -> ConnectionClosed.
def recv_frame(sock) -> tuple[str, bytes]:
    """Đọc một frame, trả (type, payload); đọc header từng byte nên không bao giờ đọc dư."""
    header = bytearray()
    while header.count(_SEP_BYTE) < 2:
        b = sock.recv(1)
        if not b:
            if not header:
                raise ConnectionClosed("kết nối bị đóng")
            raise ConnectionClosed(f"kết nối bị đóng giữa header ({len(header)} byte)")
        header += b
        if len(header) > MAX_HEADER:
            raise ProtocolError(f"header dài quá {MAX_HEADER} byte")

    try:
        text = header.decode("ascii")
    except UnicodeDecodeError:
        raise ProtocolError("header chứa byte không phải ASCII") from None
    ftype, length, _ = text.split(FIELD_SEP, 2)

    if _TYPE_RE.fullmatch(ftype) is None or ftype not in FRAME_TYPES:
        raise ProtocolError(f"loại frame không hợp lệ: {ftype!r}")
    if _LEN_RE.fullmatch(length) is None:
        raise ProtocolError(f"LEN không hợp lệ: {length!r}")
    size = int(length)
    if size > MAX_FRAME_PAYLOAD:
        raise ProtocolError(f"LEN {size} vượt quá {MAX_FRAME_PAYLOAD}")

    return ftype, recv_exact(sock, size)

# Ghép các trường bằng '|' rồi mã hoá UTF-8 thành payload. Quá MAX_FRAME_PAYLOAD thì ValueError (lỗi do code mình).
def _join(*fields: str) -> bytes:
    """Ghép các trường bằng '|' và mã hóa UTF-8; quá MAX_FRAME_PAYLOAD thì ValueError."""
    data = FIELD_SEP.join(fields).encode("utf-8")
    if len(data) > MAX_FRAME_PAYLOAD:
        raise ValueError(f"payload {len(data)} byte vượt quá {MAX_FRAME_PAYLOAD}")
    return data

# Giải mã payload nhận từ mạng bằng UTF-8 nghiêm ngặt. Byte không hợp lệ -> ProtocolError.
# Truyền không phải bytes là lỗi của code mình -> TypeError.
def _decode(payload: bytes) -> str:
    """Giải mã payload nhận từ mạng bằng UTF-8 strict; sai thì ProtocolError."""
    if not isinstance(payload, (bytes, bytearray)):
        raise TypeError("payload phải là bytes")
    try:
        return payload.decode("utf-8")
    except UnicodeDecodeError:
        raise ProtocolError("payload không phải UTF-8 hợp lệ") from None

# Kiểm tra peer_id và tên khi TẠO gói (dữ liệu do code mình đưa vào). Sai -> ValueError.
def _check_peer(peer_id: str, name: str) -> None:
    """Kiểm tra peer_id và name do code của mình đưa vào; sai thì ValueError."""
    if not is_valid_peer_id(peer_id):
        raise ValueError(f"peer_id không hợp lệ: {peer_id!r}")
    if not is_valid_name(name):
        raise ValueError(f"tên không hợp lệ: {name!r}")

# Kiểm tra peer_id và tên khi ĐỌC gói (dữ liệu từ mạng). Sai -> ProtocolError. Đúng thì trả lại cặp (peer_id, name).
def _parse_peer(peer_id: str, name: str) -> tuple[str, str]:
    """Kiểm tra peer_id và name nhận từ mạng; sai thì ProtocolError."""
    if not is_valid_peer_id(peer_id):
        raise ProtocolError(f"peer_id không hợp lệ: {peer_id!r}")
    if not is_valid_name(name):
        raise ProtocolError(f"tên không hợp lệ: {name!r}")
    return peer_id, name

# Tạo payload INTRO: <kind>|<peer_id>|<name>. kind là "CHAT" hoặc "FILE" (loại kết nối sắp dùng).
# INTRO luôn là frame đầu tiên trên mọi kết nối TCP, để bên nhận biết ai đang gọi và gọi để làm gì.
def make_intro(kind: str, peer_id: str, name: str) -> bytes:
    """Tạo payload INTRO: <kind>|<peer_id>|<name>."""
    if kind not in CONN_KINDS:
        raise ValueError(f"kind không hợp lệ: {kind!r}")
    _check_peer(peer_id, name)
    return _join(kind, peer_id, name)

# Đọc payload INTRO, trả (kind, peer_id, name). Phải đúng 3 trường; kind thuộc CONN_KINDS; ID và tên hợp lệ.
# Sai thứ gì cũng là ProtocolError.
def parse_intro(payload: bytes) -> tuple[str, str, str]:
    """Đọc payload INTRO, trả (kind, peer_id, name)."""
    fields = _decode(payload).split(FIELD_SEP)
    if len(fields) != 3:
        raise ProtocolError(f"INTRO cần 3 trường, nhận {len(fields)}")
    kind, peer_id, name = fields
    if kind not in CONN_KINDS:
        raise ProtocolError(f"kind không hợp lệ: {kind!r}")
    return (kind, *_parse_peer(peer_id, name))

# Tạo payload INTRO_OK: <peer_id>|<name> của BÊN NHẬN, gửi lại để bên gọi xác nhận mình gọi đúng người.
def make_intro_ok(peer_id: str, name: str) -> bytes:
    """Tạo payload INTRO_OK: <peer_id>|<name>."""
    _check_peer(peer_id, name)
    return _join(peer_id, name)

# Đọc payload INTRO_OK, trả (peer_id, name). Phải đúng 2 trường hợp lệ, nếu không thì ProtocolError.
def parse_intro_ok(payload: bytes) -> tuple[str, str]:
    """Đọc payload INTRO_OK, trả (peer_id, name)."""
    fields = _decode(payload).split(FIELD_SEP)
    if len(fields) != 2:
        raise ProtocolError(f"INTRO_OK cần 2 trường, nhận {len(fields)}")
    return _parse_peer(*fields)

# Tạo payload INTRO_ERR: <code>|<message>. code thuộc INTRO_ERR_CODES (BAD_INTRO, DUPLICATE, SHUTTING_DOWN).
# message là trường cuối nên được phép chứa '|'.
def make_intro_err(code: str, message: str) -> bytes:
    """Tạo payload INTRO_ERR: <code>|<message>; message được phép chứa '|'."""
    if code not in INTRO_ERR_CODES:
        raise ValueError(f"mã lỗi INTRO_ERR không hợp lệ: {code!r}")
    if not isinstance(message, str):
        raise TypeError("message phải là str")
    return _join(code, message)

# Đọc payload INTRO_ERR, trả (code, message). Tách tối đa 1 lần ở dấu '|' đầu tiên để message được chứa '|'.
# Mã lạ không có trong INTRO_ERR_CODES -> ProtocolError.
def parse_intro_err(payload: bytes) -> tuple[str, str]:
    """Đọc payload INTRO_ERR, trả (code, message)."""
    fields = _decode(payload).split(FIELD_SEP, 1)
    if len(fields) != 2:
        raise ProtocolError("INTRO_ERR cần 2 trường")
    code, message = fields
    if code not in INTRO_ERR_CODES:
        raise ProtocolError(f"mã lỗi INTRO_ERR không hợp lệ: {code!r}")
    return code, message

# Biến một dòng chữ thành payload MSG (UTF-8). Từ chối bằng ValueError khi: có \n hoặc \r, có ký tự điều khiển
# (chặn ANSI escape), hoặc dài quá 64 KiB TÍNH THEO BYTE (không phải theo ký tự: 'à' chiếm 2 byte).
def encode_msg(text: str) -> bytes:
    """Tạo payload MSG từ một dòng văn bản; có \\n, \\r hoặc quá dài thì ValueError."""
    if not isinstance(text, str):
        raise TypeError("text phải là str")
    if "\n" in text or "\r" in text:
        raise ValueError("tin nhắn không được chứa \\n hoặc \\r")
    if _has_control(text):
        raise ValueError("tin nhắn không được chứa ký tự điều khiển")
    try:
        return _join(text)
    except UnicodeEncodeError:
        raise ValueError("tin nhắn chứa ký tự không mã hóa được UTF-8") from None

# Đọc payload MSG nhận từ mạng, trả về chuỗi. Sai UTF-8, có \n/\r hoặc ký tự điều khiển -> ProtocolError.
# Kiểm tra lại ở phía nhận vì không thể tin bên gửi đã tuân thủ luật.
def decode_msg(payload: bytes) -> str:
    """Đọc payload MSG; không phải UTF-8 hoặc có \\n, \\r thì ProtocolError."""
    text = _decode(payload)
    if "\n" in text or "\r" in text:
        raise ProtocolError("MSG chứa \\n hoặc \\r")
    if _has_control(text):
        raise ProtocolError("MSG chứa ký tự điều khiển")
    return text
