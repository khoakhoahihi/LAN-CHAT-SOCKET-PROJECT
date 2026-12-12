import os
import queue
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import protocol as p
import transport
from file_transfer import _open_part
from peer_store import Peer
from transport import NotConnected, Transport


class ControlCharacterTests(unittest.TestCase):
    def test_incoming_msg_with_terminal_escape_is_rejected(self):
        for text in ("\x1b[2J", "hi\x1b[31m", "bell\x07", "nul\x00", "del\x7f", "c1\x9b"):
            with self.subTest(text=text), self.assertRaises(p.ProtocolError):
                p.decode_msg(text.encode("utf-8"))

    def test_plain_text_and_tab_are_accepted(self):
        self.assertEqual(p.decode_msg("xin chào 👍\tok".encode("utf-8")), "xin chào 👍\tok")

    def test_outgoing_msg_with_control_characters_is_refused(self):
        with self.assertRaises(ValueError):
            p.encode_msg("\x1b[2J")


class NameRuleTests(unittest.TestCase):
    def test_names_that_break_log_files_or_fake_system_lines_are_rejected(self):
        for name in ("a/b", "a\b", "a:b", "a?b", "a*b", 'a"b', "a<b", "a>b", "!", "con", "NUL", "com1", "lpt9.txt", "a."):
            with self.subTest(name=name):
                self.assertFalse(p.is_valid_name(name))

    def test_normal_names_still_work(self):
        for name in ("Quan", "Đăng", "Nguyễn_Văn-A", "a.b", "user_1", "x" * 20):
            with self.subTest(name=name):
                self.assertTrue(p.is_valid_name(name))


class PartFileTests(unittest.TestCase):
    def test_same_file_id_never_reuses_a_part_file(self):
        with tempfile.TemporaryDirectory() as folder:
            first_path, first = _open_part(folder, "aabbccdd")
            second_path, second = _open_part(folder, "aabbccdd")
            first.close()
            second.close()
            self.assertNotEqual(first_path, second_path)
            self.assertTrue(first_path.endswith("aabbccdd.part"))
            self.assertEqual(len({first_path, second_path}), 2)


class HugeIntroTests(unittest.TestCase):
    def test_intro_filling_the_whole_frame_gets_a_short_error_and_no_thread_crash(self):
        crashes = []
        old_hook = threading.excepthook
        threading.excepthook = lambda args: crashes.append(args.exc_type.__name__)
        service = Transport("a1b2c3d4", "Srv", 0, queue.Queue(), lambda *args: None)
        service.start()
        try:
            sock = socket.create_connection(("127.0.0.1", service.port), timeout=3)
            head = b"CHAT|aabbccdd|"
            p.send_frame(sock, "INTRO", head + b"x" * (p.MAX_FRAME_PAYLOAD - len(head)))
            sock.settimeout(3)
            ftype, payload = p.recv_frame(sock)
            self.assertEqual(ftype, "INTRO_ERR")
            self.assertLess(len(payload), 400)
            sock.close()
            time.sleep(0.3)
        finally:
            service.stop()
            threading.excepthook = old_hook
        self.assertEqual(crashes, [])


class FrozenPeerTests(unittest.TestCase):
    def test_leave_does_not_hang_when_the_peer_stops_reading(self):
        service = Transport("a1b2c3d4", "Me", 0, queue.Queue(), lambda *args: None)
        listener = socket.socket()
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        held = []

        def frozen_peer():
            conn, _ = listener.accept()
            held.append(conn)
            p.recv_frame(conn)
            p.send_frame(conn, "INTRO_OK", p.make_intro_ok("beefbeef", "Frozen"))

        threading.Thread(target=frozen_peer, daemon=True).start()
        self.addCleanup(listener.close)
        with patch.object(transport, "SEND_TIMEOUT", 1.0), patch.object(transport, "BYE_WAIT", 0.5):
            service.start()
            self.addCleanup(service.stop)
            service.connect_chat(Peer("beefbeef", "Frozen", "127.0.0.1", listener.getsockname()[1], "online", time.monotonic()))
            outcome = []

            def spam():
                try:
                    while True:
                        service.send_chat("beefbeef", "x" * 60000)
                except NotConnected:
                    outcome.append("not-connected")

            sender = threading.Thread(target=spam, daemon=True)
            sender.start()
            time.sleep(0.6)
            started = time.monotonic()
            leaver = threading.Thread(target=lambda: service.disconnect_chat("beefbeef"), daemon=True)
            leaver.start()
            leaver.join(6)
            sender.join(6)
        for conn in held:
            conn.close()
        self.assertFalse(leaver.is_alive())
        self.assertFalse(sender.is_alive())
        self.assertEqual(outcome, ["not-connected"])
        self.assertLess(time.monotonic() - started, 6)


if __name__ == "__main__":
    unittest.main()
