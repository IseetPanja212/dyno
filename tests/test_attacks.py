"""Model files and networks built to do harm. Each of these once worked."""
import http.server
import os
import struct
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from showdown import client, gguf, monitor  # noqa: E402


def text(b: bytes) -> bytes:
    return struct.pack("<Q", len(b)) + b


def head(tensors: int, meta: int) -> bytes:
    return struct.pack("<IIQQ", 0x46554747, 3, tensors, meta)


def look(b: bytes) -> dict:
    return gguf.summarize([gguf.read_with(lambda n: b[:n], len(b), "x")])


class ModelFiles(unittest.TestCase):
    def test_impossible_shapes_are_refused(self):
        for b in (head(0, 1) + text(b"k") + struct.pack("<I", 9) + struct.pack("<IQ", 9, 1) * 100000,
                  head(1, 0) + text(b"t") + struct.pack("<I", 300) + struct.pack("<Q", 2 ** 63) * 300 + struct.pack("<IQ", 0, 0)):
            with self.assertRaises(gguf.NotGGUF):
                look(b)

    def test_wrong_kinds_of_value_are_ignored(self):
        arch = text(b"general.architecture") + struct.pack("<I", 8) + text(b"x")
        self.assertEqual(look(head(0, 1) + text(b"general.alignment") + struct.pack("<I", 8) + text(b"abc"))["layers"], 0)
        self.assertEqual(look(head(0, 2) + arch + text(b"x.block_count") + struct.pack("<I", 8) + text(b"9" * 50))["layers"], 0)
        self.assertEqual(look(head(0, 2) + arch + text(b"x.block_count") + struct.pack("<II", 4, 32))["layers"], 32)


class Computer(unittest.TestCase):
    def test_a_planted_nvidia_smi_is_never_run(self):
        with mock.patch.object(monitor.sys, "platform", "win32"), mock.patch.object(monitor.shutil, "which", side_effect=AssertionError("asked by name")), \
                mock.patch.object(monitor.os.path, "isfile", return_value=True):
            self.assertIn("System32", monitor.nvidia_smi())

    def test_prompts_never_go_through_a_proxy(self):
        got = []

        class Proxy(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                got.append(self.requestline)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *a):
                pass

        s = http.server.HTTPServer(("127.0.0.1", 0), Proxy)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        addr = f"http://127.0.0.1:{s.server_port}"
        with mock.patch.dict(os.environ, {"http_proxy": addr, "HTTP_PROXY": addr, "no_proxy": "", "NO_PROXY": ""}):
            with self.assertRaises(OSError):
                client._json("http://localhost:9/v1/chat/completions", {"messages": "private"})
        s.shutdown()
        s.server_close()
        self.assertEqual(got, [])


if __name__ == "__main__":
    unittest.main()
