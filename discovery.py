"""UDP discovery theo docs/protocol.md và API trong CONTRIBUTING.md.

main.py tạo PeerStore, queue và my_id dùng chung với Transport. Tất cả thao
tác gửi UDP thuộc broadcaster để không có HELLO mới sau GOODBYE.
"""

from __future__ import annotations

import errno
import logging
import queue
import re
import socket
import threading
import time
from typing import Any

from events import (
    ERROR,
    OFFLINE_GOODBYE,
    OFFLINE_TIMEOUT,
    PEER_OFFLINE,
    PEER_ONLINE,
    PEER_UPDATED,
    SOURCE_UDP,
    Event,
)
from netaddr import LIMITED_BROADCAST, directed_broadcasts
from peer_store import Peer, PeerStore
from protocol import (
    CLEANUP_INTERVAL,
    GOODBYE_GAP,
    GOODBYE_REPEAT,
    HELLO_INTERVAL,
    MAX_DATAGRAM,
    PEER_TIMEOUT,
    UDP_RECV_BUFSIZE,
    UDP_RECV_TIMEOUT,
    UDP_RETRY_INTERVAL,
    VALID_STATUSES,
    is_valid_name,
    is_valid_peer_id,
)

log = logging.getLogger("discovery")

EXTRA_TARGETS_REFRESH = 30.0


def parse_datagram(data: bytes) -> dict[str, Any] | None:
    """Giải mã một HELLO/GOODBYE hợp lệ, sai thì trả None."""
    if not isinstance(data, bytes) or len(data) > MAX_DATAGRAM:
        return None
    try:
        fields = data.decode("utf-8").split("|")
    except UnicodeDecodeError:
        return None
    if fields[0] == "HELLO" and len(fields) == 5:
        _, peer_id, name, port_text, status = fields
        if not is_valid_peer_id(peer_id) or not is_valid_name(name):
            return None
        if re.fullmatch(r"[1-9][0-9]{0,4}", port_text) is None:
            return None
        tcp_port = int(port_text)
        if tcp_port > 65535 or status not in VALID_STATUSES:
            return None
        return {
            "type": "HELLO", "peer_id": peer_id, "name": name,
            "tcp_port": tcp_port, "status": status,
        }
    if fields[0] == "GOODBYE" and len(fields) == 2:
        if is_valid_peer_id(fields[1]):
            return {"type": "GOODBYE", "peer_id": fields[1]}
    return None


def build_hello(peer_id: str, name: str, tcp_port: int, status: str) -> bytes:
    """Tạo HELLO UTF-8; cấu hình không hợp lệ gây ValueError."""
    if not is_valid_peer_id(peer_id):
        raise ValueError("peer_id không hợp lệ")
    if not is_valid_name(name):
        raise ValueError("Tên không hợp lệ")
    if type(tcp_port) is not int or not 1 <= tcp_port <= 65535:
        raise ValueError("TCP port không hợp lệ")
    if not isinstance(status, str) or status not in VALID_STATUSES:
        raise ValueError("Trạng thái phải là online hoặc away")
    try:
        data = f"HELLO|{peer_id}|{name}|{tcp_port}|{status}".encode("utf-8")
    except UnicodeEncodeError as error:
        raise ValueError("Tên không mã hóa được bằng UTF-8") from error
    if len(data) > MAX_DATAGRAM:
        raise ValueError("Datagram vượt giới hạn giao thức")
    return data


def build_goodbye(peer_id: str) -> bytes:
    """Tạo GOODBYE cho một ID hợp lệ."""
    if not is_valid_peer_id(peer_id):
        raise ValueError("peer_id không hợp lệ")
    return f"GOODBYE|{peer_id}".encode("utf-8")


class Discovery:
    """Phát hiện peer bằng UDP, dùng kho và queue do main.py cấp."""

    def __init__(
        self, my_id: str, name: str, tcp_port: int,
        store: PeerStore, events: queue.Queue[Event],
        udp_port: int, broadcast_addr: str,
    ) -> None:
        """Kiểm tra cấu hình và chuẩn bị trạng thái, chưa mở socket."""
        build_hello(my_id, name, tcp_port, "online")
        if type(udp_port) is not int or not 1 <= udp_port <= 65535:
            raise ValueError("UDP port không hợp lệ")
        if not isinstance(broadcast_addr, str) or not broadcast_addr.strip():
            raise ValueError("Địa chỉ broadcast không hợp lệ")
        self.my_id = my_id
        self.name = name
        self.tcp_port = tcp_port
        self.store = store
        self.events = events
        self.udp_port = udp_port
        self.broadcast_addr = broadcast_addr
        self._status = "online"
        self._state_lock = threading.Lock()
        self._peer_event_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._outbox: queue.Queue[bytes | tuple[bytes, str] | None] = queue.Queue()
        self._last_reply: dict[str, float] = {}
        self._socket: socket.socket | None = None
        self._threads: list[threading.Thread] = []
        self._sender: threading.Thread | None = None
        self._started = False
        self._closing = False
        self._send_failing = False
        self._recv_failing = False
        self._extra_targets: list[str] = []
        self._extra_checked = float("-inf")

    def _create_socket(self) -> socket.socket:
        """Tạo UDP socket hỗ trợ broadcast và nhận trên các giao diện IPv4."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError as error:
                    log.debug("Không bật được SO_REUSEPORT: %s", error)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind(("", self.udp_port))
            sock.settimeout(UDP_RECV_TIMEOUT)
            return sock
        except OSError:
            sock.close()
            raise

    def _report_error(self, message: str) -> None:
        """Đưa lỗi hoạt động UDP vào queue để CLI hiển thị."""
        self.events.put(Event(
            ERROR, {"source": SOURCE_UDP, "message": message}
        ))

    def _send_datagram(self, data: bytes) -> None:
        """Gửi một datagram; lỗi socket được chuyển thành sự kiện ERROR."""
        sock = self._socket
        if sock is None:
            return
        try:
            sock.sendto(data, (self.broadcast_addr, self.udp_port))
        except OSError as error:
            if not self._send_failing:
                self._send_failing = True
                self._report_error(f"Không gửi được UDP: {error}")
        else:
            self._send_failing = False
        for address in self._targets():
            try:
                sock.sendto(data, (address, self.udp_port))
            except OSError:
                log.debug("Không gửi được UDP tới %s", address)

    def _send_unicast(self, data: bytes, ip: str) -> None:
        """Gửi HELLO riêng tới một máy đã nghe thấy, không báo lỗi nếu thất bại."""
        sock = self._socket
        if sock is None:
            return
        try:
            sock.sendto(data, (ip, self.udp_port))
        except OSError:
            log.debug("Không gửi được UDP tới %s", ip)

    def _queue_reply(self, ip: str) -> None:
        """Xếp một HELLO gửi thẳng cho máy vừa gửi HELLO, tối đa một lần mỗi chu kỳ."""
        if ip.startswith("127."):
            return
        now = time.monotonic()
        if now - self._last_reply.get(ip, float("-inf")) < HELLO_INTERVAL:
            return
        self._last_reply[ip] = now
        with self._state_lock:
            status = self._status
        self._outbox.put((build_hello(self.my_id, self.name, self.tcp_port, status), ip))

    def _targets(self) -> list[str]:
        """Địa chỉ broadcast từng card mạng, chỉ dùng khi chạy với broadcast mặc định."""
        if self.broadcast_addr != LIMITED_BROADCAST:
            return []
        now = time.monotonic()
        if now - self._extra_checked >= EXTRA_TARGETS_REFRESH:
            self._extra_checked = now
            self._extra_targets = directed_broadcasts()
        return self._extra_targets

    def _broadcast_loop(self) -> None:
        """Gửi HELLO định kỳ, HELLO đổi trạng thái và GOODBYE khi dừng."""
        next_hello = time.monotonic()
        while not self._stop_event.is_set():
            try:
                data = self._outbox.get(
                    timeout=max(0.0, next_hello - time.monotonic())
                )
            except queue.Empty:
                with self._state_lock:
                    status = self._status
                data = build_hello(
                    self.my_id, self.name, self.tcp_port, status
                )
                next_hello = time.monotonic() + HELLO_INTERVAL
            if data is None or self._stop_event.is_set():
                break
            if isinstance(data, tuple):
                self._send_unicast(*data)
                continue
            self._send_datagram(data)
        data = build_goodbye(self.my_id)
        for index in range(GOODBYE_REPEAT):
            self._send_datagram(data)
            if index + 1 < GOODBYE_REPEAT:
                time.sleep(GOODBYE_GAP)

    def _upsert_peer(self, message: dict[str, Any], ip: str) -> None:
        """Thêm/cập nhật peer từ HELLO và phát sự kiện nếu cần."""
        peer = Peer(
            peer_id=message["peer_id"], name=message["name"], ip=ip,
            tcp_port=message["tcp_port"], status=message["status"],
            last_seen=time.monotonic(),
        )
        with self._peer_event_lock:
            old, current = self.store.upsert(peer)
            if old is None:
                self.events.put(Event(PEER_ONLINE, {"peer": current}))
            elif (old.name, old.ip, old.tcp_port, old.status) != (
                current.name, current.ip, current.tcp_port, current.status
            ):
                self.events.put(Event(
                    PEER_UPDATED, {"peer": current, "old": old}
                ))

    def _remove_peer(self, peer_id: str) -> None:
        """Xóa peer nhận GOODBYE và thông báo offline một lần."""
        with self._peer_event_lock:
            peer = self.store.remove(peer_id)
            if peer is not None:
                self.events.put(Event(
                    PEER_OFFLINE,
                    {"peer": peer, "reason": OFFLINE_GOODBYE},
                ))

    def _handle_datagram(self, data: bytes, ip: str) -> None:
        """Kiểm tra một datagram rồi chuyển cho hàm xử lý tương ứng."""
        message = parse_datagram(data)
        if message is None or message["peer_id"] == self.my_id:
            return
        if message["type"] == "HELLO":
            self._upsert_peer(message, ip)
            self._queue_reply(ip)
        else:
            self._remove_peer(message["peer_id"])

    def _listen_loop(self) -> None:
        """Chờ UDP đến và xử lý cho đến khi có tín hiệu dừng."""
        sock = self._socket
        if sock is None:
            return
        while not self._stop_event.is_set():
            try:
                data, address = sock.recvfrom(UDP_RECV_BUFSIZE)
            except socket.timeout:
                continue
            except ConnectionResetError as error:
                if self._stop_event.is_set():
                    return
                log.debug("Bỏ qua reset UDP tạm thời: %s", error)
                self._stop_event.wait(UDP_RETRY_INTERVAL)
                continue
            except OSError as error:
                if self._stop_event.is_set():
                    return
                fatal_codes = {errno.EBADF, errno.ENOTSOCK, errno.EINVAL}
                for name in ("ESHUTDOWN", "WSAENOTSOCK", "WSAEINVAL"):
                    code = getattr(errno, name, None)
                    if code is not None:
                        fatal_codes.add(code)
                if error.errno in fatal_codes:
                    self._report_error(
                        f"Discovery dừng vì lỗi socket: {error}"
                    )
                    self._stop_event.set()
                    self._outbox.put(None)
                    return
                if not self._recv_failing:
                    self._recv_failing = True
                    self._report_error(f"Không nhận được UDP: {error}")
                self._stop_event.wait(UDP_RETRY_INTERVAL)
                continue
            self._recv_failing = False
            if not self._stop_event.is_set():
                self._handle_datagram(data, address[0])

    def _expire_peers(self, now: float | None = None) -> None:
        """Xóa peer quá hạn và phát offline với lý do timeout."""
        with self._peer_event_lock:
            for peer in self.store.remove_expired(PEER_TIMEOUT, now=now):
                self.events.put(Event(
                    PEER_OFFLINE,
                    {"peer": peer, "reason": OFFLINE_TIMEOUT},
                ))

    def _cleanup_loop(self) -> None:
        """Quét peer hết hạn mỗi giây, kể cả khi không nhận thêm UDP."""
        while not self._stop_event.wait(CLEANUP_INTERVAL):
            self._expire_peers()

    def set_status(self, status: str) -> None:
        """Lưu trạng thái hợp lệ; chỉ gửi HELLO khi discovery đang chạy."""
        if not isinstance(status, str) or status not in VALID_STATUSES:
            raise ValueError("Trạng thái phải là online hoặc away")
        with self._state_lock:
            changed = status != self._status
            self._status = status
            if not self._started or self._closing or self._stop_event.is_set():
                return
            if changed:
                self._outbox.put(build_hello(
                    self.my_id, self.name, self.tcp_port, status
                ))

    def start(self) -> None:
        """Mở socket và bật worker; lỗi bind được giữ nguyên cho main.py."""
        if self._started:
            raise RuntimeError("Mỗi đối tượng chỉ được start một lần")
        self._socket = self._create_socket()
        self._started = True
        try:
            for target in (
                self._listen_loop, self._cleanup_loop, self._broadcast_loop
            ):
                worker = threading.Thread(
                    target=target, name=target.__name__, daemon=True,
                )
                if target == self._broadcast_loop:
                    self._sender = worker
                worker.start()
                self._threads.append(worker)
        except Exception:
            self._closing = True
            self._stop_event.set()
            self._outbox.put(None)
            self._finish_shutdown()
            raise

    def _finish_shutdown(self) -> None:
        """Chờ gửi xong GOODBYE, đóng socket và thu hồi các worker."""
        sender = self._sender
        if sender is not None and sender.ident is not None:
            sender.join()
        sock = self._socket
        self._socket = None
        if sock is not None:
            sock.close()
        for worker in self._threads:
            if worker is not sender:
                worker.join()

    def stop(self) -> None:
        """Gửi GOODBYE và dừng module; gọi nhiều lần từ main an toàn."""
        if self._socket is None:
            return
        with self._state_lock:
            self._closing = True
        self._stop_event.set()
        self._outbox.put(None)
        self._finish_shutdown()
