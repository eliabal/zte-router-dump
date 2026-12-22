"""Tests against a simulated router. Run with: python3 -m unittest discover tests"""
import contextlib
import http.client
import io
import os
import random
import re
import socket
import struct
import sys
import tempfile
import threading
import unittest
import zlib
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import zte_router_dump as z

PARTITIONS = [("whole flash", 400000), ("bootloader", 3000), ("tags", 4096), ("kernel1", 200000), ("rootfs1", 131072)]


class FakeRouter:
    def __init__(self, curl=True, password="secret", corrupt=False, cut=False):
        self.curl, self.password, self.corrupt, self.cut = curl, password, corrupt, cut
        self.flash = [random.Random(i).getrandbits(8 * n).to_bytes(n, "little") for i, (_, n) in enumerate(PARTITIONS)]
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while True:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self.session, args=(client,), daemon=True).start()

    def session(self, c):
        with c, contextlib.suppress(OSError, EOFError):
            c.sendall(bytes([255, 253, 1, 255, 253, 31, 255, 251, 1, 255, 251, 3]) + b"ROUTER\r\n\rLogin: ")
            reader = c.makefile("rb")

            def line():
                out = b""
                while not out.endswith(b"\r\0"):
                    b = reader.read(1)
                    if not b:
                        raise EOFError
                    if b == b"\xff":
                        reader.read(2)
                    else:
                        out += b
                return out[:-2].decode()
            c.sendall(line().encode() + b"\r\nPassword: ")
            if line() != self.password:
                c.sendall(b"\r\n\rUser name or Password is incorrect\r\n\r\n\r\n\rLogin: ")
                return
            c.sendall(b"\r\nBusyBox\r\n/ $ ")
            while True:
                text = line()
                c.sendall(re.sub(r"(.{74})", r"\1\r\n", text).encode() + b"\r\n")
                begin, command, end = re.fullmatch(r'echo "B""(\w+)"; (.*); echo "E""(\w+):\$\?"', text).groups()
                code, output = self.execute(command)
                c.sendall(("B%s\r\n%sE%s:%d\r\n/ $ " % (begin, output.replace("\n", "\r\n"), end, code)).encode())

    def execute(self, command):
        if command == "cat /proc/mtd":
            return 0, "dev:    size   erasesize  name\n" + "".join(
                'mtd%d: %08x 00020000 "%s"\n' % (i, n, name) for i, (name, n) in enumerate(PARTITIONS))
        if command == "which curl":
            return (0, "/bin/curl\n") if self.curl else (1, "")
        data = self.flash[int(re.search(r"mtdblock(\d+)", command).group(1))]
        if command.startswith("crc32"):
            return 0, "%08x /dev/mtdblock\n" % (zlib.crc32(data) ^ self.corrupt)
        if self.cut:
            data = data[:-1000]
        if command.startswith("curl"):
            host, port, path = re.search(r"http://([\d.]+):(\d+)(/\w+)", command).groups()
            h = http.client.HTTPConnection(host, int(port), timeout=10)
            h.request("PUT", path, iter([data[i:i + 5000] for i in range(0, len(data), 5000)]), encode_chunked=True,
                      headers={"Transfer-Encoding": "chunked"})
            with contextlib.closing(h):
                return (0 if h.getresponse().status == 200 else 22), ""
        name, host, port = re.search(r"-r (\w+) ([\d.]+) (\d+)", command).groups()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(10)
            s.sendto(b"\0\2" + name.encode() + b"\0octet\0", (host, int(port)))
            _, peer = s.recvfrom(100)
            for n in range(len(data) // 512 + 1):
                block = struct.pack(">2H", 3, (n + 1) & 0xFFFF) + data[n * 512:n * 512 + 512]
                s.sendto(block, peer)
                if n == 5:
                    s.sendto(block, peer)
                while s.recvfrom(100)[0][2:4] != block[2:4]:
                    pass
        return 0, ""

    def close(self):
        self.server.close()


def make_tags(tags_id=b"K" * 32, serial=b"SERIAL123456789"):
    """A tags partition with made-up values."""
    def record(tag, data):
        return struct.pack("<2I", 2, len(data)) + bytes(8) + struct.pack("<H", tag) + data
    body = record(0x100, bytes(6)) + record(0x200, serial) + record(0x1004, tags_id)
    return struct.pack("<3I", 0x33333333, len(body), 0) + body


class Dump(unittest.TestCase):
    def run_tool(self, router, *extra, password="secret"):
        self.addCleanup(router.close)
        out, err = io.StringIO(), io.StringIO()
        argv = ["dump", "--host", "127.0.0.1", "--port", str(router.port), "--user", "admin", "--out", self.dir] + list(extra)
        with mock.patch("getpass.getpass", return_value=password), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = z.main(argv)
        return code, out.getvalue() + err.getvalue()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = os.path.join(temp.name, "dump")

    def files(self):
        return sorted(os.path.relpath(os.path.join(d, f), self.dir) for d, _, fs in os.walk(self.dir) for f in fs)

    def content(self, name):
        with open(os.path.join(self.dir, name), "rb") as f:
            return f.read()

    def test_default_copies_only_system_partitions(self):
        for curl in (True, False):
            with self.subTest(curl=curl):
                self.dir += "x"
                router = FakeRouter(curl)
                code, text = self.run_tool(router)
                self.assertEqual((code, self.files()), (0, ["mtd3_kernel1.bin", "mtd4_rootfs1.bin"]), text)
                self.assertEqual(self.content("mtd3_kernel1.bin"), router.flash[3])
                self.assertEqual(self.content("mtd4_rootfs1.bin"), router.flash[4])
                self.assertEqual(text.count("checksum ok"), 2)

    def test_private_goes_to_its_own_folder_without_whole_flash(self):
        code, text = self.run_tool(FakeRouter(), "--private")
        private = z.PRIVATE_DIR + os.sep
        self.assertEqual(code, 0, text)
        self.assertEqual(self.files(), [private + "mtd1_bootloader.bin", private + "mtd2_tags.bin",
                                        "mtd3_kernel1.bin", "mtd4_rootfs1.bin"])
        self.assertIn("Never share", text)
        if os.name == "posix":
            self.assertEqual(os.stat(os.path.join(self.dir, private, "mtd2_tags.bin")).st_mode & 0o077, 0)

    def test_only_whole_flash_is_private(self):
        self.assertEqual(self.run_tool(FakeRouter(), "--only", "0")[0], 0)
        self.assertEqual(self.files(), [os.path.join(z.PRIVATE_DIR, "mtd0_whole_flash.bin")])

    def test_wrong_password(self):
        code, text = self.run_tool(FakeRouter(), password="nope")
        self.assertEqual(code, 1)
        self.assertIn("refused", text)

    def test_bad_checksum_is_reported(self):
        self.assertIn("CHECKSUM DIFFERS", self.run_tool(FakeRouter(corrupt=True))[1])

    def test_short_transfer_leaves_no_final_file(self):
        for curl in (True, False):
            code, text = self.run_tool(FakeRouter(curl, cut=True))
            self.assertEqual(code, 1)
            self.assertIn("incomplete", text)
            self.assertFalse([f for f in self.files() if f.endswith(".bin")])

    def test_resume_skips_existing(self):
        self.run_tool(FakeRouter(), "--only", "3")
        self.assertIn("skipped", self.run_tool(FakeRouter())[1])

    def test_strangers_cannot_upload(self):
        os.makedirs(self.dir)
        sink = z.Sink(os.path.join(self.dir, "x"), 10)
        for router, good_path in (("127.0.0.1", False), ("10.9.9.9", True)):
            receiver = z.HttpReceiver("127.0.0.1", router, sink)
            h = http.client.HTTPConnection("127.0.0.1", receiver.server.server_address[1], timeout=5)
            h.request("PUT", "/" + receiver.token if good_path else "/other", b"hello")
            self.assertEqual(h.getresponse().status, 403)
            h.close()
            receiver.close()
        sink.close()
        self.assertEqual(sink.count, 0)


class Guided(unittest.TestCase):
    def play(self, router, folder, *answers):
        real = z.Telnet
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=list(answers) + ["0"]), mock.patch("getpass.getpass", return_value="secret"), \
                mock.patch.object(z, "open_folder"), mock.patch.object(z, "Telnet", lambda h, p: real(h, router.port)), \
                contextlib.redirect_stdout(out):
            self.assertEqual(z.guided(folder), 0)
        return out.getvalue()

    def test_menu(self):
        router = FakeRouter()
        self.addCleanup(router.close)
        with tempfile.TemporaryDirectory() as folder:
            self.play(router, folder, "9", "1", "1", "5")
            self.assertEqual(sorted(os.listdir(folder)), ["telnet_off.bin", "telnet_on-2.bin", "telnet_on.bin"])
            self.assertEqual(z.read(os.path.join(folder, "telnet_on.bin")), z.build_telnet_config(True))
            self.assertIn("Done", self.play(router, folder, "2", "127.0.0.1", ""))
            self.assertIn("mtd3_kernel1.bin", os.listdir(folder))
            # option 4 fetches the tags by itself, then reports the unusable (random) data
            config = os.path.join(folder, "my config.bin")
            z.write_new(config, b"x" * 100)
            text = self.play(router, folder, "4", "127.0.0.1", "'%s'" % config, "")
            self.assertIn("checksum ok", text)
            self.assertIn("Error: this does not look like a tags partition", text)
            self.assertEqual(os.listdir(os.path.join(folder, z.PRIVATE_DIR)), ["mtd2_tags.bin"])


class Files(unittest.TestCase):
    def test_aes_known_answer(self):
        # NIST SP 800-38A, F.2.6 CBC-AES256.Decrypt
        key = bytes.fromhex("603deb1015ca71be2b73aef0857d77811f352c073b6108d72d9810a30914dff4")
        data = bytes.fromhex("f58c4c04d6e5f1ba779eabfb5f7bfbd69cfc4e967edb808d679f777bc6702c7d")
        self.assertEqual(z.aes256_cbc_decrypt(key, bytes(range(16)), data).hex(),
                         "6bc1bee22e409f96e93d7e117393172aae2d8a571e03ac9c9eb76fac45af8e51")

    def test_telnet_config_container(self):
        for on in (True, False):
            data = z.build_telnet_config(on)
            head = struct.unpack(">7I", data[:28])
            size, packed, more = struct.unpack(">3I", data[60:72])
            xml = zlib.decompress(data[72:])
            self.assertEqual((head[0], head[1], head[2], more), (z.MAGIC, 0, size, 0))
            self.assertEqual((len(xml), len(data) - 72), (size, packed))
            self.assertEqual((head[5], head[6]), (zlib.crc32(data[72:]), zlib.crc32(data[:24])))
            self.assertIn(b'name="Wan_Enable" val="0"', xml)
            self.assertIn(b'name="Lan_Enable" val="%d"' % on, xml)

    def test_tags_and_wrong_key(self):
        tags = z.parse_tags(make_tags())
        self.assertEqual((tags[0x1004], tags[0x200]), (b"K" * 32, b"SERIAL123456789"))
        config = struct.pack(">2I", z.MAGIC, 4) + bytes(0x34) + struct.pack(">3I", 60, 64, 0) + bytes(64)
        with self.assertRaises(z.Error):
            z.decrypt_config(make_tags(), config)
        with self.assertRaises(z.Error):
            z.parse_tags(bytes(100))

    def test_existing_output_is_kept(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stderr(io.StringIO()):
            path = os.path.join(d, "a")
            z.write_new(path, b"1")
            self.assertEqual(z.main(["telnet-config", "on", path]), 1)
            self.assertEqual(z.read(path), b"1")


if __name__ == "__main__":
    unittest.main()
