"""Kết nối TCP của LAN Chat: lắng nghe, bắt tay INTRO, kết nối chat (protocol.md mục 2–3).

Khóa:
  - `self._cond` bảo vệ bảng `self._chats`. Chỉ giữ khi đọc/sửa bảng hoặc
    put() sự kiện, không bao giờ giữ trong lúc connect/send/recv.
  - Mỗi kết nối chat có một `send_lock`; mọi lần ghi lên socket chat đi qua nó.
"""

from __future__ import annotations

import logging
import queue
import socket
import struct
import sys
import threading
import time
from typing import Callable

from events import (
    CHAT_CONNECTED, CHAT_RECEIVED, CLOSE_BYE, CLOSE_LOCAL_LEAVE, CLOSE_LOST,
    CLOSE_PROTOCOL_ERROR, CONNECTION_CLOSED, ERROR, SOURCE_TCP, Event,
)
from protocol import (
    CONNECT_TIMEOUT, DUPLICATE_WAIT, INTRO_TIMEOUT, ProtocolError,
    decode_msg, encode_msg, is_valid_name, is_valid_peer_id, make_intro,
    make_intro_err, make_intro_ok, parse_intro, parse_intro_err,
    parse_intro_ok, recv_frame, send_frame,
)

log = logging.getLogger("transport")

FileHandler = Callable[[socket.socket, str, str], None]

# Không mở được kết nối tới peer (không connect được, hết thời gian, bị từ chối, sai người, đang thoát...).
# message là câu tiếng Việt đọc được, giao diện hiện thẳng cho người dùng.
class ConnectError(Exception):
    """Không mở được kết nối tới peer; message đọc được cho người dùng."""

# Chưa có (hoặc vừa mất) kết nối chat với peer khi gửi tin. Giao diện thường gợi ý người dùng gõ lại /chat.
class NotConnected(Exception):
    """Chưa có (hoặc vừa mất) kết nối chat với peer."""

# Giới hạn độ dài lý do trong INTRO_ERR; BYE_WAIT: thời gian tối đa chờ khoá gửi khi /leave;
# SEND_TIMEOUT: giới hạn chờ khi GỬI lên socket chat (tránh kẹt mãi khi bên kia ngừng đọc). Đo trên Linux: lỗi
# thực tế được báo sau khoảng 3 lần giá trị này (khoảng 30 s với 10 s), vì hệ điều hành thử lại vài lần.
# Ba trạng thái của một ô trong sổ kết nối: connecting / accepting / open (xem _ChatConn).
REJECT_MESSAGE_MAX = 200
BYE_WAIT = 2.0
SEND_TIMEOUT = 10.0
_CONNECTING = "connecting"
_ACCEPTING = "accepting"
_OPEN = "open"

# Một ô trong sổ kết nối chat: giữ socket, thông tin bạn kia và trạng thái. Mỗi peer_id có tối đa MỘT ô.
#   state    : connecting (mình đang gọi) | accepting (bạn đang gọi, mình chưa trả INTRO_OK xong) | open (dùng được)
#   initiator: peer_id của bên đã connect(); dùng để quyết định giữ kết nối nào khi trùng
#   closed   : đã bị gỡ khỏi sổ (đảm bảo mỗi kết nối chỉ báo "đóng" một lần)
#   announce : False nếu ô này thay một kết nối đang open, tránh phát CHAT_CONNECTED lần hai
#   send_lock: khoá riêng của socket này; mọi lần ghi lên socket đều phải cầm khoá để hai luồng không ghi xen frame
class _ChatConn:
    """Một kết nối chat (hoặc chỗ giữ cho kết nối đang bắt tay)."""

    __slots__ = ("sock", "peer_id", "name", "incoming", "initiator",
                 "state", "closed", "announce", "send_lock")

    # Tạo ô với các trường trên; closed=False, announce=True và một send_lock mới.
    def __init__(self, sock: socket.socket | None, peer_id: str, name: str,
                 incoming: bool, initiator: str, state: str) -> None:
        self.sock = sock
        self.peer_id = peer_id
        self.name = name
        self.incoming = incoming
        self.initiator = initiator
        self.state = state
        self.closed = False
        self.announce = True
        self.send_lock = threading.Lock()

# Đặt giới hạn thời gian cho thao tác GỬI (SO_SNDTIMEO) để send không treo mãi khi bên kia ngừng đọc (thực tế báo lỗi chậm hơn ~3 lần)
# và bộ đệm TCP đầy. Windows nhận số mili giây; Unix nhận struct timeval (giây, micro giây). Không đặt được thì bỏ qua.
def _set_send_timeout(sock: socket.socket, seconds: float) -> None:
    try:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDTIMEO, int(seconds * 1000))
        else:
            whole = int(seconds)
            sock.setsockopt(
                socket.SOL_SOCKET, socket.SO_SNDTIMEO, struct.pack("ll", whole, int((seconds - whole) * 1_000_000))
            )
    except (OSError, OverflowError, struct.error, AttributeError):
        pass


# Đóng socket cho chắc: shutdown() trước để đánh thức luồng đang chờ recv()/send() trên socket đó, rồi close().
# Chỉ close() thì luồng khác đang chờ có thể không tỉnh dậy. Bỏ qua mọi OSError và chấp nhận sock=None.
def _shutdown_close(sock: socket.socket | None) -> None:
    """shutdown() để đánh thức recv() đang chờ ở luồng khác, rồi close(); bỏ qua OSError."""
    if sock is None:
        return
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        sock.close()
    except OSError:
        pass

# Mô tả peer cho thông báo lỗi, ví dụ "Minh (192.168.1.5:6000)".
def _describe(peer) -> str:
    """Mô tả peer cho thông báo lỗi: 'Minh (192.168.1.5:6000)'."""
    return f"{peer.name} ({peer.ip}:{peer.tcp_port})"

# Quản lý toàn bộ TCP của một peer: lắng nghe, bắt tay INTRO, giữ các cuộc chat đang mở, gửi/nhận tin,
# xử lý kết nối trùng, và bàn giao socket cho phần truyền file. Mọi thay đổi trạng thái được báo bằng Event vào
# hàng đợi chung (events); transport không print và không biết gì về giao diện.
# Hai loại khoá: _cond bảo vệ sổ _chats (chỉ giữ khi làm việc trong bộ nhớ, KHÔNG giữ lúc chờ mạng);
# send_lock của từng kết nối bảo vệ việc ghi lên socket.
class Transport:
    """Quản lý listener TCP và các kết nối chat; bàn giao kết nối file cho Người 3."""

    # Lưu cấu hình (id, tên, cổng, hàng đợi sự kiện, hàm xử lý kết nối file) và chuẩn bị sổ _chats rỗng.
    # Chưa mở socket nào, việc đó do start() làm. Id hoặc tên sai -> ValueError.
    def __init__(self, my_id: str, name: str, tcp_port: int,
                 events: queue.Queue, on_file_connection: FileHandler) -> None:
        if not is_valid_peer_id(my_id):
            raise ValueError(f"peer_id không hợp lệ: {my_id!r}")
        if not is_valid_name(name):
            raise ValueError(f"tên không hợp lệ: {name!r}")
        self._my_id = my_id
        self._name = name
        self._tcp_port = tcp_port
        self._events = events
        self._on_file_connection = on_file_connection

        self._listener: socket.socket | None = None
        self._port: int | None = None
        self._acceptor: threading.Thread | None = None
        self._stopping = threading.Event()
        self._cond = threading.Condition()
        self._chats: dict[str, _ChatConn] = {}

    # Cổng TCP đang thực sự lắng nghe. Hữu ích khi tcp_port=0 (hệ điều hành tự chọn cổng). None nếu chưa start().
    @property
    def port(self) -> int | None:
        """Cổng TCP đang lắng nghe (hữu ích khi tcp_port=0); None nếu chưa start."""
        return self._port

    # Mở cổng TCP và chạy luồng accept. Windows dùng SO_EXCLUSIVEADDRUSE (không cho hai tiến trình chung cổng);
    # Unix dùng SO_REUSEADDR (chạy lại ngay sau khi thoát). Cổng bận -> OSError cho main.py báo lỗi rồi thoát.
    def start(self) -> None:
        """Bind cổng TCP và chạy luồng accept; cổng bận thì raise OSError."""
        if self._listener is not None:
            raise RuntimeError("Transport đã được start")
        if self._stopping.is_set():
            raise RuntimeError("Transport đã stop, hãy tạo đối tượng mới")
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if sys.platform == "win32":
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", self._tcp_port))
            sock.listen()
        except OSError:
            sock.close()
            raise
        self._listener = sock
        self._port = sock.getsockname()[1]
        self._acceptor = threading.Thread(target=self._accept_loop, daemon=True,
                                          name=f"tcp-accept-{self._port}")
        self._acceptor.start()
        log.info("lắng nghe TCP ở cổng %d", self._port)

    # Dừng transport, gọi nhiều lần không lỗi. Thứ tự: (1) bật cờ đang-thoát; (2) đánh thức luồng accept bằng cách
    # tự kết nối vào cổng của mình (chỉ close() thì accept() có thể không tỉnh), rồi đóng listener; (3) với mỗi cuộc chat:
    # gỡ khỏi sổ, gửi BYE (không chờ nếu khoá đang bận), đóng socket. KHÔNG phát CONNECTION_CLOSED (chương trình đang thoát).
    # Socket file đã bàn giao cho phần truyền file thì KHÔNG đụng vào.
    def stop(self) -> None:
        """Gửi BYE cho các kết nối chat, đóng tất cả, dừng luồng accept; gọi nhiều lần không lỗi."""
        with self._cond:
            if self._stopping.is_set():
                return
            self._stopping.set()
            conns = list(self._chats.values())
            self._cond.notify_all()

        listener = self._listener
        if listener is not None:
            try:
                with socket.create_connection(("127.0.0.1", self._port),
                                              timeout=CONNECT_TIMEOUT):
                    pass
            except OSError:
                pass
            _shutdown_close(listener)

        for conn in conns:
            state = self._detach(conn, None)
            if state is None:
                continue
            if state == _OPEN:
                self._send_bye(conn, wait_lock=False)
            _shutdown_close(conn.sock)

        if self._acceptor is not None and self._acceptor is not threading.current_thread():
            self._acceptor.join(CONNECT_TIMEOUT)
        log.info("đã dừng transport")

    # Mở kết nối chat tới peer; đã có kết nối open thì dùng lại. Lỗi -> ConnectError. Có thể chặn tới ~10 giây.
    # 1) Dưới _cond: đang thoát -> lỗi; ô đã open -> xong; ô đang connecting/accepting do luồng khác -> chờ rồi xét lại;
    #    chưa có ô -> tạo ô "connecting" để mọi kết nối đến cùng peer này thấy được (phát hiện trùng).
    # 2) Ngoài khoá: _dial (connect TCP) rồi _handshake_out (INTRO / INTRO_OK).
    # 3) Thành công: lấy tên thật từ INTRO_OK, chuyển ô sang open, phát CHAT_CONNECTED, bật luồng đọc.
    # 4) Nhận DUPLICATE, bị kết nối của bên kia thay chỗ, hoặc lỗi -> _abandon_outgoing quyết định trả về hay báo lỗi.
    def connect_chat(self, peer) -> None:
        """Mở kết nối chat tới peer (đã có thì dùng lại); lỗi thì raise ConnectError."""
        pid = peer.peer_id
        if pid == self._my_id:
            raise ConnectError("Không thể chat với chính mình")
        deadline = time.monotonic() + CONNECT_TIMEOUT + INTRO_TIMEOUT + DUPLICATE_WAIT

        with self._cond:
            while True:
                if self._stopping.is_set():
                    raise ConnectError("Chương trình đang thoát")
                existing = self._chats.get(pid)
                if existing is None:
                    break
                if existing.state == _OPEN:
                    return
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ConnectError(f"Hết thời gian chờ kết nối tới {_describe(peer)}")
                self._cond.wait(remaining)
            conn = _ChatConn(None, pid, peer.name, incoming=False,
                             initiator=self._my_id, state=_CONNECTING)
            self._chats[pid] = conn

        try:
            sock = self._dial(peer)
        except ConnectError as exc:
            self._abandon_outgoing(conn, None, peer, exc)
            return

        with self._cond:
            if not conn.closed:
                conn.sock = sock
            abandoned = conn.closed
        if abandoned:
            self._abandon_outgoing(conn, sock, peer, None)
            return

        error: ConnectError | None = None
        try:
            result = self._handshake_out(sock, peer, "CHAT")
        except ConnectError as exc:
            error, result = exc, None

        if result is not None:
            conn.name = result
            if self._open(conn):
                self._start_reader(conn)
                return
        self._abandon_outgoing(conn, sock, peer, error)

    # Bỏ kết nối chat đi ra của mình. Các lý do tới đây: nhận DUPLICATE (error=None), ô của mình đã bị kết nối từ
    # phía bên kia thay, stop() đang chạy, hoặc lỗi thật (error khác None).
    # Đang thoát -> ConnectError. Lỗi thật do chính mình đóng ô -> ném lại lỗi. Còn lại (trùng/bị thay) -> chờ tối đa
    # DUPLICATE_WAIT cho kết nối của bên kia chuyển sang open rồi trả về bình thường (coi như đã kết nối); hết giờ thì báo lỗi.
    def _abandon_outgoing(self, conn: _ChatConn, sock: socket.socket | None,
                          peer, error: ConnectError | None) -> None:
        """Bỏ kết nối chat đi ra của mình; trả về bình thường nếu đã có kết nối khác để dùng.

        Đến đây khi: nhận DUPLICATE (error=None), bị kết nối từ bên kia thay chỗ
        (ô đã bị thay), stop() đang chạy, hoặc lỗi thật (error khác None).
        """
        closed_here = self._close(conn, None)
        _shutdown_close(sock)
        if self._stopping.is_set():
            raise ConnectError("Chương trình đang thoát")
        if error is not None and closed_here:
            raise error
        if self._wait_open(conn.peer_id, DUPLICATE_WAIT):
            return
        if error is not None:
            raise error
        raise ConnectError(f"{_describe(peer)} báo trùng kết nối nhưng không có kết nối nào để dùng")

    # Gửi một tin nhắn cho peer. encode_msg kiểm tra nội dung trước (sai -> ValueError, lỗi của người gọi).
    # Chưa có kết nối open -> NotConnected. Ghi lên socket dưới send_lock; lỗi mạng thì đóng cuộc chat với lý do "lost"
    # rồi báo NotConnected.
    def send_chat(self, peer_id: str, text: str) -> None:
        """Gửi một tin MSG; chưa kết nối thì NotConnected, text sai thì ValueError."""
        payload = encode_msg(text)
        conn = self._get_open(peer_id)
        if conn is None:
            raise NotConnected(f"Chưa có kết nối chat với {peer_id}")
        try:
            with conn.send_lock:
                send_frame(conn.sock, "MSG", payload)
        except OSError:
            self._close(conn, CLOSE_LOST)
            raise NotConnected(f"Mất kết nối với {conn.name}") from None

    # Người dùng gõ /leave: đóng cuộc chat. Thứ tự quan trọng: gỡ khỏi sổ và báo local_leave TRƯỚC, rồi mới gửi BYE.
    # Nếu gửi BYE trước, bên kia đóng theo và luồng đọc của mình sẽ báo nhầm "lost". Không có kết nối thì bỏ qua.
    def disconnect_chat(self, peer_id: str) -> None:
        """Gửi BYE rồi đóng kết nối chat; không có kết nối thì bỏ qua."""
        conn = self._get_open(peer_id)
        if conn is None or self._detach(conn, CLOSE_LOCAL_LEAVE) is None:
            return
        self._send_bye(conn, wait_lock=True)
        _shutdown_close(conn.sock)

    # Có cuộc chat đang open với peer_id này hay không (đọc sổ dưới _cond).
    def is_connected(self, peer_id: str) -> bool:
        """Có kết nối chat đang mở với peer_id hay không."""
        with self._cond:
            return self._is_open_locked(peer_id)

    # Mở một kết nối TCP RIÊNG để gửi file: connect, INTRO kiểu FILE, chờ INTRO_OK rồi trả nguyên socket
    # (chế độ blocking, không timeout) cho người gọi. Từ đây transport không đọc/ghi/đóng socket đó nữa.
    # Mọi lỗi -> đóng socket và ConnectError. Nhận DUPLICATE trên kết nối file là sai giao thức (DUPLICATE chỉ cho chat).
    def open_file_connection(self, peer) -> socket.socket:
        """Mở kết nối FILE, bắt tay xong thì trả socket (blocking) cho người gọi; lỗi thì ConnectError."""
        if peer.peer_id == self._my_id:
            raise ConnectError("Không thể gửi file cho chính mình")
        if self._stopping.is_set():
            raise ConnectError("Chương trình đang thoát")
        sock = self._dial(peer)
        try:
            if self._handshake_out(sock, peer, "FILE") is None:
                raise ConnectError(f"{_describe(peer)} trả lời sai giao thức: DUPLICATE cho kết nối file")
        except ConnectError:
            _shutdown_close(sock)
            raise
        return sock

    # connect() TCP tới ip:cổng của peer với CONNECT_TIMEOUT. Lỗi -> ConnectError với câu dễ đọc.
    def _dial(self, peer) -> socket.socket:
        """connect() tới peer với CONNECT_TIMEOUT; lỗi thì ConnectError."""
        try:
            return socket.create_connection((peer.ip, peer.tcp_port), timeout=CONNECT_TIMEOUT)
        except OSError as exc:
            raise ConnectError(f"Không kết nối được tới {_describe(peer)}: {exc}") from None

    # Bên GỌI bắt tay: gửi INTRO (kind = CHAT hoặc FILE), chờ trả lời tối đa INTRO_TIMEOUT.
    # - INTRO_OK: so peer_id trả về với người mình định gọi (khác = IP/cổng đã đổi chủ, báo lỗi); thành công thì trả
    #   tên thật của bên kia và đưa socket về blocking (chat thì đặt thêm giới hạn thời gian gửi).
    # - INTRO_ERR DUPLICATE: trả None (để connect_chat xử lý kết nối trùng); INTRO_ERR khác: ConnectError kèm lý do.
    # - Sai giao thức, hết giờ, mất kết nối: đổi thành ConnectError. Người gọi tự đóng socket khi lỗi.
    def _handshake_out(self, sock: socket.socket, peer, kind: str) -> str | None:
        """Gửi INTRO, chờ INTRO_OK; trả tên của bên kia, hoặc None nếu nhận DUPLICATE.

        Thành công thì socket đã về chế độ blocking (settimeout(None)).
        Mọi lỗi khác đều thành ConnectError; người gọi tự đóng socket.
        """
        try:
            sock.settimeout(INTRO_TIMEOUT)
            send_frame(sock, "INTRO", make_intro(kind, self._my_id, self._name))
            ftype, payload = recv_frame(sock)
            if ftype == "INTRO_OK":
                rid, rname = parse_intro_ok(payload)
                if rid != peer.peer_id:
                    raise ConnectError(
                        f"{peer.ip}:{peer.tcp_port} không còn là {peer.name} "
                        f"(đang là {rname}, id {rid})")
                sock.settimeout(None)
                if kind == "CHAT":
                    _set_send_timeout(sock, SEND_TIMEOUT)
                return rname
            if ftype == "INTRO_ERR":
                code, message = parse_intro_err(payload)
                if code == "DUPLICATE":
                    return None
                raise ConnectError(f"{_describe(peer)} từ chối kết nối: {message or code}")
            raise ProtocolError(f"nhận {ftype} thay vì INTRO_OK")
        except ProtocolError as exc:
            raise ConnectError(f"{_describe(peer)} trả lời sai giao thức: {exc}") from None
        except TimeoutError:
            raise ConnectError(f"{_describe(peer)} không trả lời (hết thời gian chờ)") from None
        except OSError as exc:
            raise ConnectError(f"Mất kết nối với {_describe(peer)} khi bắt tay: {exc}") from None

    # Luồng acceptor: ngồi chờ accept(). Mỗi kết nối đến giao ngay cho một luồng bắt tay riêng rồi quay lại chờ,
    # để một khách chậm/im lặng không chặn những người khác. Thoát khi đang stop(). accept() lỗi lạ thì ghi log và phát ERROR.
    def _accept_loop(self) -> None:
        listener = self._listener
        while not self._stopping.is_set():
            try:
                sock, addr = listener.accept()
            except OSError as exc:
                if self._stopping.is_set():
                    break
                log.warning("accept() lỗi: %s", exc)
                self._emit(ERROR, source=SOURCE_TCP, message=f"Lỗi nhận kết nối TCP: {exc}")
                continue
            if self._stopping.is_set():
                _shutdown_close(sock)
                break
            threading.Thread(target=self._handle_incoming, args=(sock, addr), daemon=True,
                             name=f"tcp-handshake-{addr[0]}:{addr[1]}").start()

    # Luồng bắt tay cho MỘT kết nối đến: chờ INTRO tối đa INTRO_TIMEOUT.
    # Frame đầu không phải INTRO, sai cấu trúc, hoặc mang peer_id của chính mình -> trả INTRO_ERR BAD_INTRO (lý do cắt ngắn) rồi đóng.
    # Hết giờ / mất kết nối khi bắt tay chỉ ghi log, không làm phiền người dùng (có thể chỉ là máy quét cổng).
    # Đang thoát -> SHUTTING_DOWN. Hợp lệ thì rẽ: kind FILE -> _accept_file, kind CHAT -> _accept_chat.
    def _handle_incoming(self, sock: socket.socket, addr) -> None:
        """Bắt tay một kết nối đến: chờ INTRO, trả INTRO_OK hoặc INTRO_ERR."""
        try:
            sock.settimeout(INTRO_TIMEOUT)
            ftype, payload = recv_frame(sock)
            if ftype != "INTRO":
                raise ProtocolError(f"frame đầu tiên là {ftype}, không phải INTRO")
            kind, pid, pname = parse_intro(payload)
            if pid == self._my_id:
                raise ProtocolError("peer_id trùng với chính mình")
        except ProtocolError as exc:
            log.info("từ chối %s: %s", addr, exc)
            self._reject(sock, "BAD_INTRO", str(exc)[:REJECT_MESSAGE_MAX])
            return
        except OSError as exc:
            log.info("bắt tay với %s thất bại: %s", addr, exc)
            _shutdown_close(sock)
            return

        if self._stopping.is_set():
            self._reject(sock, "SHUTTING_DOWN", "bên nhận đang thoát")
            return
        if kind == "FILE":
            self._accept_file(sock, pid, pname)
        else:
            self._accept_chat(sock, pid, pname)

    # Nhận kết nối FILE: gửi INTRO_OK, đưa socket về blocking rồi gọi on_file_connection(sock, peer_id, tên) ngay
    # trên luồng bắt tay này (không phải luồng accept nên chạy lâu cũng không chặn ai). Sau khi bàn giao, transport không đụng vào socket nữa.
    # Hàm bàn giao ném exception thì ghi log và phát ERROR(source=tcp).
    def _accept_file(self, sock: socket.socket, pid: str, pname: str) -> None:
        """Trả INTRO_OK rồi bàn giao socket cho on_file_connection trên luồng hiện tại.

        Luồng hiện tại là luồng bắt tay riêng của kết nối này, không phải luồng
        accept, nên callback có chạy lâu cũng không chặn kết nối khác.
        """
        try:
            send_frame(sock, "INTRO_OK", make_intro_ok(self._my_id, self._name))
            sock.settimeout(None)
        except OSError as exc:
            log.info("gửi INTRO_OK (FILE) cho %s thất bại: %s", pid, exc)
            _shutdown_close(sock)
            return
        try:
            self._on_file_connection(sock, pid, pname)
        except Exception as exc:
            log.exception("on_file_connection ném exception")
            self._emit(ERROR, source=SOURCE_TCP,
                       message=f"Lỗi xử lý kết nối file từ {pname}: {exc}")

    # Nhận kết nối CHAT. Dưới _cond, nhìn ô hiện có của peer này để quyết định (protocol.md mục 3.2):
    # - chưa có ô, hoặc ô cũ do chính peer gọi (peer gọi lại vì kết nối cũ chết) -> nhận kết nối mới, ô cũ bị thay;
    # - ô cũ do MÌNH gọi và my_id < peer_id -> giữ ống của mình, trả INTRO_ERR DUPLICATE cho kết nối mới;
    # - ô cũ do mình gọi nhưng peer_id nhỏ hơn -> nhận kết nối mới, bỏ ống của mình.
    # Hai bên cùng áp dụng một quy tắc nên luôn giữ cùng một ống. Nhận thì gửi INTRO_OK, chuyển ô sang open, bật luồng đọc.
    def _accept_chat(self, sock: socket.socket, pid: str, pname: str) -> None:
        conn = _ChatConn(sock, pid, pname, incoming=True, initiator=pid, state=_ACCEPTING)
        old_sock = None
        with self._cond:
            existing = self._chats.get(pid)
            if self._stopping.is_set():
                code = "SHUTTING_DOWN"
            elif (existing is not None and existing.initiator == self._my_id
                  and self._my_id < pid):
                code = "DUPLICATE"
            else:
                code = None
                if existing is not None:
                    conn.announce = existing.state != _OPEN and existing.announce
                    old_sock = self._supersede_locked(existing)
                self._chats[pid] = conn
        _shutdown_close(old_sock)
        if code is not None:
            message = "đã có kết nối chat" if code == "DUPLICATE" else "bên nhận đang thoát"
            self._reject(sock, code, message)
            return

        try:
            with conn.send_lock:
                send_frame(sock, "INTRO_OK", make_intro_ok(self._my_id, self._name))
            sock.settimeout(None)
            _set_send_timeout(sock, SEND_TIMEOUT)
        except OSError as exc:
            log.info("gửi INTRO_OK cho %s thất bại: %s", pid, exc)
            self._close(conn, CLOSE_LOST)
            _shutdown_close(sock)
            return
        if self._open(conn):
            self._start_reader(conn)

    # (Gọi khi đang giữ _cond.) Gỡ ô `old` khỏi sổ vì bị một kết nối khác của cùng peer thay chỗ, KHÔNG phát sự kiện
    # (giao diện vẫn coi là đang kết nối). Trả socket cần đóng nếu ô đó đã open; ô còn đang bắt tay thì luồng bắt tay của nó tự đóng.
    def _supersede_locked(self, old: _ChatConn) -> socket.socket | None:
        """Gỡ `old` khỏi bảng vì bị kết nối khác thay, không phát sự kiện (giữ _cond khi gọi).

        Trả socket cần đóng nếu `old` đang open (chỉ luồng đọc của nó còn dùng socket).
        Ô "connecting"/"accepting" thì luồng đang bắt tay tự đóng socket khi thấy bị thay.
        """
        old.closed = True
        if self._chats.get(old.peer_id) is old:
            del self._chats[old.peer_id]
        self._cond.notify_all()
        return old.sock if old.state == _OPEN else None

    # Từ chối kết nối đến: gửi INTRO_ERR(code, message cắt tối đa REJECT_MESSAGE_MAX ký tự) rồi đóng socket.
    # Bỏ qua lỗi gửi vì người kia có thể đã đi mất.
    def _reject(self, sock: socket.socket, code: str, message: str) -> None:
        """Gửi INTRO_ERR (bỏ qua lỗi gửi) rồi đóng."""
        try:
            send_frame(sock, "INTRO_ERR", make_intro_err(code, message[:REJECT_MESSAGE_MAX]))
        except (OSError, ValueError):
            pass
        _shutdown_close(sock)

    # Bật luồng daemon đọc frame cho một cuộc chat đã open (tên luồng tcp-chat-<peer_id>).
    def _start_reader(self, conn: _ChatConn) -> None:
        threading.Thread(target=self._read_loop, args=(conn,), daemon=True,
                         name=f"tcp-chat-{conn.peer_id}").start()

    # Luồng đọc của một cuộc chat: lặp recv_frame. MSG -> phát CHAT_RECEIVED; BYE (phải rỗng) -> kết thúc với lý do "bye";
    # loại frame khác trên kết nối chat hoặc dữ liệu sai luật -> "protocol_error"; lỗi socket/đứt kết nối -> "lost".
    # Cuối cùng gọi _close một lần. Nếu mình đã chủ động đóng trước (/leave, stop) thì _close thấy closed và không báo thêm.
    def _read_loop(self, conn: _ChatConn) -> None:
        """Đọc frame trên kết nối chat cho tới khi BYE, mất kết nối hoặc lỗi giao thức."""
        try:
            while True:
                ftype, payload = recv_frame(conn.sock)
                if ftype == "MSG":
                    text = decode_msg(payload)
                    self._emit(CHAT_RECEIVED, peer_id=conn.peer_id, name=conn.name, text=text)
                elif ftype == "BYE":
                    if payload:
                        raise ProtocolError("BYE phải có payload rỗng")
                    reason = CLOSE_BYE
                    break
                else:
                    raise ProtocolError(f"frame {ftype} không hợp lệ trên kết nối chat")
        except ProtocolError as exc:
            log.info("lỗi giao thức với %s: %s", conn.peer_id, exc)
            reason = CLOSE_PROTOCOL_ERROR
        except OSError as exc:
            log.debug("kết nối với %s kết thúc: %s", conn.peer_id, exc)
            reason = CLOSE_LOST
        self._close(conn, reason)

    # (Gọi khi đang giữ _cond.) Peer này có ô ở trạng thái open hay không.
    def _is_open_locked(self, peer_id: str) -> bool:
        conn = self._chats.get(peer_id)
        return conn is not None and conn.state == _OPEN

    # Chờ tối đa `timeout` giây cho tới khi peer có kết nối open (hoặc stop() bật). Trả True nếu có kết nối open.
    # Dùng sau DUPLICATE: chờ kết nối do bên kia khởi tạo được đăng ký.
    def _wait_open(self, peer_id: str, timeout: float) -> bool:
        """Chờ tối đa `timeout` giây cho tới khi có kết nối open với peer_id (dừng sớm nếu stop)."""
        with self._cond:
            self._cond.wait_for(
                lambda: self._stopping.is_set() or self._is_open_locked(peer_id), timeout)
            return self._is_open_locked(peer_id)

    # Lấy ô open của peer dưới _cond; không có hoặc chưa open thì trả None.
    def _get_open(self, peer_id: str) -> _ChatConn | None:
        with self._cond:
            conn = self._chats.get(peer_id)
            return conn if conn is not None and conn.state == _OPEN else None

    # Chuyển ô sang open và phát CHAT_CONNECTED (nếu announce). Từ chối nếu ô đã bị đóng/thay hoặc đang stop():
    # khi đó đóng socket và trả False. Phát sự kiện ngay trong _cond để giao diện luôn thấy CHAT_CONNECTED trước CONNECTION_CLOSED.
    def _open(self, conn: _ChatConn) -> bool:
        """Chuyển ô sang 'open' và phát CHAT_CONNECTED; False nếu ô đã bị đóng/thay."""
        with self._cond:
            if conn.closed or self._stopping.is_set() or self._chats.get(conn.peer_id) is not conn:
                stale = True
            else:
                stale = False
                conn.state = _OPEN
                if conn.announce:
                    self._emit(CHAT_CONNECTED, peer_id=conn.peer_id, name=conn.name,
                               incoming=conn.incoming)
                self._cond.notify_all()
        if stale:
            _shutdown_close(conn.sock)
            return False
        return True

    # Nơi DUY NHẤT gỡ một cuộc chat khỏi sổ, đảm bảo mỗi cuộc chat chỉ "đóng" đúng một lần (cờ closed).
    # Phát CONNECTION_CLOSED(reason) nếu reason khác None, ô đã được báo là connected, và không phải đang stop().
    # Trả trạng thái ô trước khi gỡ, hoặc None nếu nơi khác đã gỡ rồi. Không đụng socket: người gọi tự gửi BYE / đóng.
    # Gỡ TRƯỚC khi gửi BYE để luồng đọc, thấy bên kia đóng theo, không báo nhầm "lost".
    def _detach(self, conn: _ChatConn, reason: str | None) -> str | None:
        """Gỡ kết nối khỏi bảng đúng một lần và phát CONNECTION_CLOSED nếu cần.

        Trả trạng thái của ô trước khi gỡ, hoặc None nếu nơi khác đã gỡ rồi.
        Không đụng socket: người gọi tự gửi BYE (nếu cần) rồi đóng. Gỡ TRƯỚC khi
        gửi BYE để luồng đọc, khi thấy bên kia đóng theo, không phát nhầm "lost".
        """
        with self._cond:
            if conn.closed:
                return None
            conn.closed = True
            if self._chats.get(conn.peer_id) is conn:
                del self._chats[conn.peer_id]
            announced = conn.state == _OPEN or not conn.announce
            if reason is not None and announced and not self._stopping.is_set():
                self._emit(CONNECTION_CLOSED, peer_id=conn.peer_id, name=conn.name,
                           reason=reason)
            self._cond.notify_all()
            return conn.state

    # Gỡ cuộc chat (qua _detach) rồi đóng socket. False nếu nơi khác đã đóng trước đó.
    def _close(self, conn: _ChatConn, reason: str | None) -> bool:
        """Gỡ kết nối (xem _detach) rồi đóng socket; False nếu đã đóng trước đó."""
        if self._detach(conn, reason) is None:
            return False
        _shutdown_close(conn.sock)
        return True

    # Gửi frame BYE qua send_lock, bỏ qua lỗi. wait_lock=True chờ khoá tối đa BYE_WAIT giây (dùng cho /leave);
    # wait_lock=False bỏ qua nếu khoá đang bận (dùng cho stop(), để không bao giờ bị kẹt khi đóng chương trình).
    @staticmethod
    def _send_bye(conn: _ChatConn, wait_lock: bool) -> None:
        """Gửi BYE qua send_lock, bỏ qua lỗi; wait_lock=False thì bỏ qua nếu khóa đang bận."""
        if wait_lock:
            acquired = conn.send_lock.acquire(timeout=BYE_WAIT)
        else:
            acquired = conn.send_lock.acquire(blocking=False)
        if not acquired:
            return
        try:
            send_frame(conn.sock, "BYE", b"")
        except OSError:
            pass
        finally:
            conn.send_lock.release()

    # Đóng gói và đưa một Event vào hàng đợi sự kiện chung; chỉ luồng hiển thị đọc hàng đợi này.
    def _emit(self, etype: str, **data) -> None:
        self._events.put(Event(etype, data))
