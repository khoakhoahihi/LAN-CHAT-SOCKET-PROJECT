import ctypes
import re
import socket
import subprocess
import sys

LIMITED_BROADCAST = "255.255.255.255"


def directed_broadcast(ip: str, mask: str) -> str | None:
    try:
        ip_value = int.from_bytes(socket.inet_aton(ip), "big")
        mask_value = int.from_bytes(socket.inet_aton(mask), "big")
    except OSError:
        return None
    if mask_value in (0, 0xFFFFFFFF):
        return None
    if ip.startswith(("0.", "127.", "169.254.")):
        return None
    return socket.inet_ntoa((ip_value | (~mask_value & 0xFFFFFFFF)).to_bytes(4, "big"))


class _IpAddrString(ctypes.Structure):
    pass


_IpAddrString._fields_ = [
    ("Next", ctypes.POINTER(_IpAddrString)),
    ("IpAddress", ctypes.c_char * 16),
    ("IpMask", ctypes.c_char * 16),
    ("Context", ctypes.c_ulong),
]


class _AdapterInfo(ctypes.Structure):
    pass


_AdapterInfo._fields_ = [
    ("Next", ctypes.POINTER(_AdapterInfo)),
    ("ComboIndex", ctypes.c_ulong),
    ("AdapterName", ctypes.c_char * 260),
    ("Description", ctypes.c_char * 132),
    ("AddressLength", ctypes.c_uint),
    ("Address", ctypes.c_ubyte * 8),
    ("Index", ctypes.c_ulong),
    ("Type", ctypes.c_uint),
    ("DhcpEnabled", ctypes.c_uint),
    ("CurrentIpAddress", ctypes.POINTER(_IpAddrString)),
    ("IpAddressList", _IpAddrString),
]


def _windows_pairs() -> list[tuple[str, str]]:
    iphlpapi = ctypes.windll.iphlpapi
    size = ctypes.c_ulong(0)
    iphlpapi.GetAdaptersInfo(None, ctypes.byref(size))
    if size.value == 0:
        return []
    buffer = ctypes.create_string_buffer(size.value)
    if iphlpapi.GetAdaptersInfo(buffer, ctypes.byref(size)) != 0:
        return []
    pairs = []
    adapter = ctypes.cast(buffer, ctypes.POINTER(_AdapterInfo))
    while adapter:
        entry = ctypes.pointer(adapter.contents.IpAddressList)
        while entry:
            pairs.append((entry.contents.IpAddress.decode("ascii", "ignore"), entry.contents.IpMask.decode("ascii", "ignore")))
            entry = entry.contents.Next
        adapter = adapter.contents.Next
    return pairs


def parse_ip_output(text: str) -> list[str]:
    return re.findall(r"\binet \d+\.\d+\.\d+\.\d+/\d+ brd (\d+\.\d+\.\d+\.\d+)", text)


def parse_ifconfig_output(text: str) -> list[str]:
    return re.findall(r"\binet \d+\.\d+\.\d+\.\d+ netmask \S+ broadcast (\d+\.\d+\.\d+\.\d+)", text)


def _run(command: list[str]) -> str:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def directed_broadcasts() -> list[str]:
    found: list[str] = []
    try:
        if sys.platform == "win32":
            found = [b for b in (directed_broadcast(ip, mask) for ip, mask in _windows_pairs()) if b]
        else:
            found = parse_ip_output(_run(["ip", "-o", "-4", "addr", "show"])) or parse_ifconfig_output(_run(["ifconfig"]))
    except (OSError, AttributeError, ValueError):
        found = []
    unique: list[str] = []
    for address in found:
        if address != LIMITED_BROADCAST and address not in unique:
            unique.append(address)
    return unique
