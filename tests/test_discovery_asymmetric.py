import queue
import socket
import time
import unittest
from unittest import mock

import discovery
from discovery import Discovery
from peer_store import PeerStore

BROADCASTS = {"255.255.255.255", "192.168.1.255"}


class Network:
    def __init__(self, can_broadcast):
        self.hosts = {}
        self.can_broadcast = can_broadcast

    def socket_for(self, ip):
        host = HostSocket(self, ip)
        self.hosts[ip] = host
        return host


class HostSocket:
    def __init__(self, network, ip):
        self.network = network
        self.ip = ip
        self.incoming = queue.Queue()
        self.closed = False

    def sendto(self, data, address):
        target = address[0]
        if target in BROADCASTS:
            if not self.network.can_broadcast[self.ip]:
                return len(data)
            for ip, host in self.network.hosts.items():
                if ip != self.ip:
                    host.incoming.put((data, (self.ip, address[1])))
        elif target in self.network.hosts:
            self.network.hosts[target].incoming.put((data, (self.ip, address[1])))
        return len(data)

    def recvfrom(self, size):
        try:
            return self.incoming.get(timeout=0.05)
        except queue.Empty:
            raise socket.timeout() from None

    def settimeout(self, value):
        pass

    def close(self):
        self.closed = True

    def setsockopt(self, *args):
        pass


class OneWayBroadcastTests(unittest.TestCase):
    def build(self, reply):
        network = Network({"10.0.0.1": True, "10.0.0.2": False})
        stores, services = {}, {}
        patches = [
            mock.patch.object(discovery, "HELLO_INTERVAL", 0.2),
            mock.patch.object(discovery, "PEER_TIMEOUT", 1.0),
            mock.patch.object(discovery, "CLEANUP_INTERVAL", 0.1),
            mock.patch.object(discovery, "directed_broadcasts", return_value=[]),
        ]
        if not reply:
            patches.append(mock.patch.object(Discovery, "_queue_reply", lambda self, ip: None))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        for ip, peer_id, name in (("10.0.0.1", "a1b2c3d4", "Khanh"), ("10.0.0.2", "b2c3d4e5", "Friend")):
            stores[ip] = PeerStore()
            services[ip] = Discovery(peer_id, name, 5000, stores[ip], queue.Queue(), 9999, "255.255.255.255")
            sock = network.socket_for(ip)
            services[ip]._create_socket = lambda sock=sock: sock
        for service in services.values():
            service.start()
            self.addCleanup(service.stop)
        return stores

    def wait_for(self, store, peer_id, timeout=3.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if store.get(peer_id) is not None:
                return True
            time.sleep(0.05)
        return False

    def test_without_reply_the_silent_sender_is_never_seen(self):
        stores = self.build(reply=False)
        self.assertTrue(self.wait_for(stores["10.0.0.2"], "a1b2c3d4"))
        self.assertFalse(self.wait_for(stores["10.0.0.1"], "b2c3d4e5", timeout=1.5))

    def test_reply_makes_the_silent_sender_visible_and_keeps_it_online(self):
        stores = self.build(reply=True)
        self.assertTrue(self.wait_for(stores["10.0.0.2"], "a1b2c3d4"))
        self.assertTrue(self.wait_for(stores["10.0.0.1"], "b2c3d4e5"))
        time.sleep(2.0)
        self.assertIsNotNone(stores["10.0.0.1"].get("b2c3d4e5"))
        self.assertIsNotNone(stores["10.0.0.2"].get("a1b2c3d4"))


class ReplyRuleTests(unittest.TestCase):
    def make(self):
        return Discovery("a1b2c3d4", "Khanh", 5000, PeerStore(), queue.Queue(), 9999, "255.255.255.255")

    def test_reply_is_sent_once_per_interval(self):
        service = self.make()
        service._queue_reply("192.168.1.9")
        service._queue_reply("192.168.1.9")
        data, ip = service._outbox.get_nowait()
        self.assertEqual(ip, "192.168.1.9")
        self.assertTrue(data.startswith(b"HELLO|a1b2c3d4|Khanh|5000|online"))
        self.assertTrue(service._outbox.empty())

    def test_other_hosts_get_their_own_reply(self):
        service = self.make()
        service._queue_reply("192.168.1.9")
        service._queue_reply("192.168.1.10")
        self.assertEqual(service._outbox.qsize(), 2)

    def test_loopback_senders_get_no_reply(self):
        service = self.make()
        service._queue_reply("127.0.0.1")
        self.assertTrue(service._outbox.empty())

    def test_reply_carries_current_status(self):
        service = self.make()
        service._status = "away"
        service._queue_reply("192.168.1.9")
        data, _ = service._outbox.get_nowait()
        self.assertTrue(data.endswith(b"|away"))


if __name__ == "__main__":
    unittest.main()
