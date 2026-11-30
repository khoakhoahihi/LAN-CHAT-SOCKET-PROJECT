import queue
import sys
import unittest
from unittest import mock

import discovery
import netaddr
from discovery import Discovery
from peer_store import PeerStore

IP_OUTPUT = """1: lo    inet 127.0.0.1/8 scope host lo
2: wlan0    inet 192.168.1.38/24 brd 192.168.1.255 scope global dynamic wlan0
3: docker0    inet 172.17.0.1/16 brd 172.17.255.255 scope global docker0
"""

IFCONFIG_OUTPUT = """en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
	inet 192.168.1.5 netmask 0xffffff00 broadcast 192.168.1.255
lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384
	inet 127.0.0.1 netmask 0xff000000
"""


class FakeSocket:
    def __init__(self):
        self.sent = []

    def sendto(self, data, address):
        self.sent.append(address)
        return len(data)


class DirectedBroadcastTests(unittest.TestCase):
    def test_common_masks(self):
        self.assertEqual(netaddr.directed_broadcast("192.168.1.38", "255.255.255.0"), "192.168.1.255")
        self.assertEqual(netaddr.directed_broadcast("172.20.10.2", "255.255.255.240"), "172.20.10.15")
        self.assertEqual(netaddr.directed_broadcast("10.1.2.3", "255.255.0.0"), "10.1.255.255")

    def test_unusable_interfaces_are_skipped(self):
        self.assertIsNone(netaddr.directed_broadcast("127.0.0.1", "255.0.0.0"))
        self.assertIsNone(netaddr.directed_broadcast("169.254.3.4", "255.255.0.0"))
        self.assertIsNone(netaddr.directed_broadcast("0.0.0.0", "0.0.0.0"))
        self.assertIsNone(netaddr.directed_broadcast("1.2.3.4", "255.255.255.255"))
        self.assertIsNone(netaddr.directed_broadcast("not-an-ip", "255.255.255.0"))

    def test_parse_ip_output(self):
        self.assertEqual(netaddr.parse_ip_output(IP_OUTPUT), ["192.168.1.255", "172.17.255.255"])

    def test_parse_ifconfig_output(self):
        self.assertEqual(netaddr.parse_ifconfig_output(IFCONFIG_OUTPUT), ["192.168.1.255"])

    def test_directed_broadcasts_are_unique_and_exclude_limited(self):
        with mock.patch.object(netaddr, "_run", return_value=IP_OUTPUT + IP_OUTPUT), \
                mock.patch.object(netaddr.sys, "platform", "linux"):
            self.assertEqual(netaddr.directed_broadcasts(), ["192.168.1.255", "172.17.255.255"])

    def test_failure_returns_empty_list(self):
        with mock.patch.object(netaddr, "_run", return_value=""), mock.patch.object(netaddr.sys, "platform", "linux"):
            self.assertEqual(netaddr.directed_broadcasts(), [])

    @unittest.skipUnless(sys.platform == "win32", "Windows adapter table")
    def test_windows_adapter_table_gives_valid_addresses(self):
        found = netaddr.directed_broadcasts()
        self.assertIsInstance(found, list)
        for address in found:
            self.assertRegex(address, r"^\d+\.\d+\.\d+\.\d+$")
            self.assertNotEqual(address, netaddr.LIMITED_BROADCAST)


class SendTargetsTests(unittest.TestCase):
    def make(self, broadcast):
        service = Discovery("11223344", "Minh", 5001, PeerStore(), queue.Queue(), 19999, broadcast)
        service._socket = FakeSocket()
        return service

    def test_default_broadcast_also_reaches_every_adapter(self):
        service = self.make("255.255.255.255")
        with mock.patch.object(discovery, "directed_broadcasts", return_value=["192.168.1.255", "172.27.95.255"]):
            service._send_datagram(b"HELLO")
        self.assertEqual(service._socket.sent, [
            ("255.255.255.255", 19999), ("192.168.1.255", 19999), ("172.27.95.255", 19999),
        ])

    def test_explicit_broadcast_is_respected(self):
        service = self.make("127.255.255.255")
        with mock.patch.object(discovery, "directed_broadcasts", return_value=["192.168.1.255"]) as scan:
            service._send_datagram(b"HELLO")
        self.assertEqual(service._socket.sent, [("127.255.255.255", 19999)])
        scan.assert_not_called()

    def test_adapter_list_is_cached_between_sends(self):
        service = self.make("255.255.255.255")
        with mock.patch.object(discovery, "directed_broadcasts", return_value=["192.168.1.255"]) as scan:
            service._send_datagram(b"HELLO")
            service._send_datagram(b"HELLO")
        self.assertEqual(scan.call_count, 1)

    def test_failing_extra_target_does_not_break_primary(self):
        service = self.make("255.255.255.255")
        real = service._socket.sendto

        def flaky(data, address):
            if address[0] == "192.168.1.255":
                raise OSError("unreachable")
            return real(data, address)

        service._socket.sendto = flaky
        with mock.patch.object(discovery, "directed_broadcasts", return_value=["192.168.1.255", "10.0.0.255"]):
            service._send_datagram(b"HELLO")
        self.assertEqual([a[0] for a in service._socket.sent], ["255.255.255.255", "10.0.0.255"])
        self.assertTrue(service.events.empty())


if __name__ == "__main__":
    unittest.main()
