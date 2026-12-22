#!/usr/bin/env python3
"""Copy the flash memory of your own ZTE router over telnet. Python 3.8+, no dependencies.

  zte_router_dump.py                                    guided menu
  zte_router_dump.py telnet-config on telnet_on.bin     build a config file that enables telnet
  zte_router_dump.py list                               show the flash partitions
  zte_router_dump.py dump                               copy the system partitions
  zte_router_dump.py dump --private                     copy everything, secrets included
  zte_router_dump.py decrypt mtd2_tags.bin config.bin config.xml

The router is only read, never written.
"""
import argparse
import getpass
import hashlib
import http.server
import os
import re
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time
import zlib

FACTORY_USER, FACTORY_PASSWORD = "admin", "Haikui_V2"
MAGIC = 0x01020304
# Only partitions matching this are treated as shareable. Anything unknown counts as private.
SYSTEM = re.compile(r"^(kernel|rootfs)\d*$")
WHOLE = re.compile(r"whole|^all$", re.I)
PRIVATE_DIR = "PRIVATE-do-not-share"


class Error(Exception):
    pass


# ---------------------------------------------------------------- config files

def build_telnet_config(enable):
    """Unencrypted (type 0) incremental config that only touches the TelnetCfg table."""
    on = int(enable)
    fields = [("TS_Enable", on), ("Wan_Enable", 0), ("Lan_Enable", on), ("TS_Port", 23),
              ("Max_Con_Num", 5), ("ProcType", 0 if enable else 1), ("Level", 3)]
    xml = '<DB Attr="Inc">\n<Tbl name="TelnetCfg" RowCount="1">\n<Row No="0">\n'
    xml += "".join('<DM name="%s" val="%s"/>\n' % f for f in fields)
    xml = (xml + "</Row>\n</Tbl>\n</DB>\n").encode()
    body = zlib.compress(xml, 9)
    head = struct.pack(">6I", MAGIC, 0, len(xml), 60, 0x10000, zlib.crc32(body))
    head += struct.pack(">I", zlib.crc32(head)) + bytes(32)
    return head + struct.pack(">3I", len(xml), len(body), 0) + body


def parse_tags(data):
    if len(data) < 12 or struct.unpack("<I", data[:4])[0] != 0x33333333:
        raise Error("this does not look like a tags partition")
    end, pos, tags = 12 + struct.unpack("<I", data[4:8])[0], 12, {}
    while pos + 18 <= min(end, len(data)):
        size, tag = struct.unpack("<I", data[pos + 4:pos + 8])[0], struct.unpack("<H", data[pos + 16:pos + 18])[0]
        tags.setdefault(tag, data[pos + 18:pos + 18 + size])
        pos += 18 + size
    return tags


def _aes_tables():
    sbox, p, q = [0] * 256, 1, 1
    while True:
        p ^= ((p << 1) ^ (0x1B if p & 0x80 else 0)) & 0xFF
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q
        for s in (1, 2, 3, 4):
            x ^= ((q << s) | (q >> (8 - s))) & 0xFF
        sbox[p] = x ^ 0x63
        if p == 1:
            break
    sbox[0] = 0x63
    inverse = [0] * 256
    for i, v in enumerate(sbox):
        inverse[v] = i

    def mul(a, b):
        r = 0
        while b:
            if b & 1:
                r ^= a
            a = (a << 1) ^ (0x11B if a & 0x80 else 0)
            b >>= 1
        return r
    return sbox, inverse, {m: [mul(i, m) for i in range(256)] for m in (9, 11, 13, 14)}


def aes256_cbc_decrypt(key, iv, data):
    """Small pure Python AES, so that the tool needs no packages. Fine for config files."""
    sbox, inverse, m = _aes_tables()
    words, rcon = [list(key[i:i + 4]) for i in range(0, 32, 4)], 1
    for i in range(8, 60):
        t = list(words[i - 1])
        if i % 8 == 0:
            t = [sbox[b] for b in t[1:] + t[:1]]
            t[0] ^= rcon
            rcon <<= 1
        elif i % 8 == 4:
            t = [sbox[b] for b in t]
        words.append([a ^ b for a, b in zip(words[i - 8], t)])
    keys = [sum(words[i:i + 4], []) for i in range(0, 60, 4)]
    order = [0, 13, 10, 7, 4, 1, 14, 11, 8, 5, 2, 15, 12, 9, 6, 3]
    m9, m11, m13, m14, out, previous = m[9], m[11], m[13], m[14], bytearray(), iv
    for pos in range(0, len(data), 16):
        block = data[pos:pos + 16]
        s = [a ^ b for a, b in zip(block, keys[14])]
        for r in range(13, -1, -1):
            s = [inverse[s[i]] ^ k for i, k in zip(order, keys[r])]
            if r:
                n = []
                for c in range(0, 16, 4):
                    a, b, d, e = s[c:c + 4]
                    n += [m14[a] ^ m11[b] ^ m13[d] ^ m9[e], m9[a] ^ m14[b] ^ m11[d] ^ m13[e],
                          m13[a] ^ m9[b] ^ m14[d] ^ m11[e], m11[a] ^ m13[b] ^ m9[d] ^ m14[e]]
                s = n
        out += bytes(a ^ b for a, b in zip(s, previous))
        previous = block
    return bytes(out)


def decrypt_config(tags_data, config):
    tags = parse_tags(tags_data)
    if 0x1004 not in tags or 0x200 not in tags:
        raise Error("the tags partition has no key (0x1004) or no serial (0x200)")
    if len(config) < 0x48 or struct.unpack(">2I", config[:8]) != (MAGIC, 4):
        raise Error("not a type 4 config.bin")
    key = hashlib.sha256(tags[0x1004] + tags[0x200].replace(b"\0", b"") + b"Mcd5c46e").digest()
    plain, size = struct.unpack(">2I", config[0x3C:0x44])
    encrypted = config[0x48:0x48 + size]
    if len(encrypted) != size or size % 16:
        raise Error("config.bin is truncated")
    # The IV formula is unknown. It only affects the first 16 bytes, which are rebuilt below.
    data = aes256_cbc_decrypt(key, bytes(16), encrypted)[:plain]
    xml, crc, pos, last = b"", 0, 60, 60
    try:
        while True:
            _, size, more = struct.unpack(">3I", data[pos:pos + 12])
            chunk = data[pos + 12:pos + 12 + size]
            xml, crc, last, pos = xml + zlib.decompress(chunk), zlib.crc32(chunk, crc), pos, pos + 12 + size
            if not more:
                break
    except (struct.error, zlib.error):
        raise Error("wrong key: are the tags and config.bin from the same router?")
    head = struct.pack(">4I", MAGIC, 0, len(xml), last) + data[16:24]
    if struct.unpack(">2I", data[20:28]) != (crc, zlib.crc32(head)):
        raise Error("checksum mismatch, the result would not be reliable")
    return xml


# ---------------------------------------------------------------------- telnet

class Telnet:
    IAC, DONT, DO, WONT, WILL, SB, SE = 255, 254, 253, 252, 251, 250, 240

    def __init__(self, host, port, timeout=15):
        try:
            self.sock = socket.create_connection((host, port), timeout)
        except OSError as e:
            raise Error("cannot open telnet on %s:%d (%s). Is telnet enabled?" % (host, port, e))
        self.raw, self.text = b"", b""

    def _pump(self, wait):
        self.sock.settimeout(max(wait, 0.05))
        try:
            data = self.sock.recv(65536)
        except socket.timeout:
            return
        except OSError as e:
            raise Error("telnet connection lost (%s)" % e)
        if not data:
            raise Error("the router closed the telnet connection")
        self.raw += data
        while self.raw:
            at = self.raw.find(b"\xff")
            if at:
                cut = len(self.raw) if at < 0 else at
                self.text, self.raw = self.text + self.raw[:cut], self.raw[cut:]
                continue
            if len(self.raw) < 2:
                return
            c = self.raw[1]
            if c in (self.DO, self.DONT, self.WILL, self.WONT):
                if len(self.raw) < 3:
                    return
                option = self.raw[2]
                if c == self.WILL:
                    self.sock.sendall(bytes([self.IAC, self.DO if option in (1, 3) else self.DONT, option]))
                elif c == self.DO:
                    self.sock.sendall(bytes([self.IAC, self.WILL if option == 3 else self.WONT, option]))
                self.raw = self.raw[3:]
            elif c == self.SB:
                end = self.raw.find(b"\xff\xf0")
                if end < 0:
                    return
                self.raw = self.raw[end + 2:]
            else:
                if c == self.IAC:
                    self.text += b"\xff"
                self.raw = self.raw[2:]

    def expect(self, pattern, timeout):
        limit = time.monotonic() + timeout
        while True:
            found = re.search(pattern, self.text, re.S)
            if found:
                self.text = self.text[found.end():]
                return found
            if time.monotonic() > limit:
                raise Error("no answer from the router")
            self._pump(limit - time.monotonic())

    def send(self, line):
        self.sock.sendall(line.encode() + b"\r\0")

    def login(self, user, password):
        self.expect(rb"ogin: ?$", 15)
        self.send(user)
        self.expect(rb"assword: ?$", 15)
        self.send(password)
        if self.expect(rb"(incorrect|[#$] ?$)", 15).group(1) == b"incorrect":
            raise Error("telnet login refused. Do not retry many times: the router locks itself for a while")

    def run(self, command, timeout=30):
        """Runs a command, returns (exit code, output). Markers are split so the echo never matches."""
        mark = secrets.token_hex(4)
        self.text = b""
        self.send('echo "B""%s"; %s; echo "E""%s:$?"' % (mark, command, mark))
        tag = mark.encode()
        found = self.expect(b"B" + tag + rb"\r?\n(.*?)E" + tag + rb":(\d+)", timeout)
        return int(found.group(2)), found.group(1).decode("latin-1").replace("\r", "")

    def close(self):
        self.sock.close()


# ------------------------------------------------------------------- receivers

class Sink:
    """Writes one incoming file, with a size limit and a running CRC."""

    def __init__(self, path, size, progress=None):
        self.path, self.size, self.count, self.crc, self.progress = path, size, 0, 0, progress
        self.file = os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb")

    def write(self, data):
        if self.count + len(data) > self.size:
            raise Error("the router sent more data than expected")
        self.file.write(data)
        self.crc = zlib.crc32(data, self.crc)
        self.count += len(data)
        if self.progress:
            self.progress(self.count, self.size)

    def close(self):
        self.file.close()


class HttpReceiver:
    """Accepts a single PUT, only from the router and only on a random path."""

    def __init__(self, bind, router, sink):
        outer, self.done, self.error = self, threading.Event(), None
        self.token = secrets.token_hex(8)

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 60

            def _allowed(self):
                return self.client_address[0] == router and self.path == "/" + outer.token

            def handle_expect_100(self):
                if not self._allowed():
                    self.close_connection = True
                    self.send_error(403)
                    return False
                return super().handle_expect_100()

            def do_PUT(self):
                self.close_connection = True
                if not self._allowed() or outer.done.is_set():
                    self.send_error(403)
                    return
                try:
                    if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
                        while True:
                            left = int(self.rfile.readline(64).split(b";")[0], 16)
                            if not left:
                                break
                            self._copy(left)
                            self.rfile.readline(8)
                    else:
                        self._copy(int(self.headers["Content-Length"]))
                    self.send_response(200)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                except (Error, OSError, ValueError, TypeError) as e:
                    outer.error = str(e) or type(e).__name__
                outer.done.set()

            def _copy(self, left):
                while left:
                    data = self.rfile.read(min(left, 65536))
                    if not data:
                        raise Error("transfer interrupted")
                    sink.write(data)
                    left -= len(data)

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer((bind, 0), Handler)
        self.server.daemon_threads = True
        self.url = "http://%s:%d/%s" % (bind, self.server.server_address[1], self.token)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def command(self, device):
        return "curl -s -S --connect-timeout 15 -T %s %s" % (device, self.url)

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class TftpReceiver:
    """Fallback for routers without curl. Slower, one 512 byte block at a time."""

    def __init__(self, bind, router, sink):
        self.bind, self.router, self.sink = bind, router, sink
        self.done, self.error, self.token = threading.Event(), None, secrets.token_hex(8)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((bind, 0))
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def command(self, device):
        return "tftp -p -l %s -r %s %s %d" % (device, self.token, self.bind, self.port)

    def _serve(self):
        try:
            while True:
                request, peer = self.sock.recvfrom(1024)
                if peer[0] == self.router and request[:2] == b"\0\2" and request[2:].split(b"\0")[0] == self.token.encode():
                    break
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.bind((self.bind, 0))
                s.connect(peer)
                s.settimeout(2)
                block, tries = 0, 0
                s.send(struct.pack(">2H", 4, 0))
                while True:
                    try:
                        packet = s.recv(1024)
                    except socket.timeout:
                        tries += 1
                        if tries > 10:
                            raise Error("transfer interrupted")
                        s.send(struct.pack(">2H", 4, block & 0xFFFF))
                        continue
                    op, number = struct.unpack(">2H", packet[:4])
                    if op == 5:
                        raise Error("the router stopped the transfer")
                    if op == 3 and number == (block + 1) & 0xFFFF:
                        self.sink.write(packet[4:])
                        block, tries = block + 1, 0
                    s.send(struct.pack(">2H", 4, block & 0xFFFF))
                    if op == 3 and len(packet) < 516:
                        break
        except (Error, OSError, struct.error) as e:
            self.error = str(e)
        self.done.set()

    def close(self):
        self.sock.close()


# -------------------------------------------------------------------- commands

def parse_mtd(text):
    rows = re.findall(r'^mtd(\d+): ([0-9a-f]+) [0-9a-f]+ "([^"]*)"', text, re.M)
    if not rows:
        raise Error("no flash partitions found in /proc/mtd")
    return [(int(n), int(size, 16), name) for n, size, name in rows]


def file_name(number, name):
    return "mtd%d_%s.bin" % (number, re.sub(r"[^A-Za-z0-9._-]+", "_", name) or "unnamed")


def show_progress(done, total, state={"t": 0}):
    if sys.stderr.isatty() and (done == total or time.monotonic() - state["t"] > 0.5):
        state["t"] = time.monotonic()
        sys.stderr.write("\r  %5.1f%%  %.1f of %.1f MB " % (100 * done / total, done / 2 ** 20, total / 2 ** 20))
        sys.stderr.flush()


def copy_partition(telnet, number, size, path, bind, router, method):
    device, partial = "/dev/mtdblock%d" % number, path + ".part"
    sink = Sink(partial, size, show_progress)
    receiver = (HttpReceiver if method == "curl" else TftpReceiver)(bind, router, sink)
    try:
        code, output = telnet.run(receiver.command(device), 120 + size // 20000)
        receiver.done.wait(10)
        if receiver.error:
            raise Error(receiver.error)
        if code or not receiver.done.is_set():
            raise Error("the router could not send the data (%s). If a firewall on this computer asked for "
                        "permission, allow this program on private networks and try again"
                        % (output.strip()[-200:] or "exit code %d" % code))
    finally:
        receiver.close()
        sink.close()
        if sys.stderr.isatty():
            sys.stderr.write("\r" + " " * 50 + "\r")
    if sink.count != size:
        raise Error("incomplete copy: %d of %d bytes" % (sink.count, size))
    code, output = telnet.run("crc32 " + device, 120 + size // 500000)
    remote = re.search(r"\b([0-9a-f]{8})\b", output)
    if code or not remote:
        verdict = "size ok, checksum not available on this router"
    elif int(remote.group(1), 16) == sink.crc:
        verdict = "checksum ok"
    else:
        verdict = "CHECKSUM DIFFERS (normal only if the partition was being written)"
    os.replace(partial, path)
    return verdict


def connect(args):
    user = args.user or input("Telnet user [%s]: " % FACTORY_USER).strip() or FACTORY_USER
    password = getpass.getpass("Telnet password [Enter = factory default]: ") or FACTORY_PASSWORD
    telnet = Telnet(args.host, args.port)
    try:
        telnet.login(user, password)
    except BaseException:
        telnet.close()
        raise
    return telnet


def command_list(args):
    telnet = connect(args)
    try:
        partitions = parse_mtd(telnet.run("cat /proc/mtd")[1])
    finally:
        telnet.close()
    for number, size, name in partitions:
        kind = "whole flash" if WHOLE.search(name) else "system" if SYSTEM.match(name) else "private"
        print("mtd%-3d %8.2f MB  %-14s %s" % (number, size / 2 ** 20, name, kind))


def command_dump(args):
    telnet = connect(args)
    try:
        router, bind = telnet.sock.getpeername()[0], telnet.sock.getsockname()[0]
        partitions = parse_mtd(telnet.run("cat /proc/mtd")[1])
        if getattr(args, "name", None):
            chosen = [p for p in partitions if p[2] == args.name]
            if not chosen:
                raise Error("this router has no '%s' partition" % args.name)
        elif args.only:
            wanted = {int(x) for x in re.findall(r"\d+", args.only)}
            missing = wanted - {p[0] for p in partitions}
            if missing or not wanted:
                raise Error("no such partition: %s" % (args.only))
            chosen = [p for p in partitions if p[0] in wanted]
        elif args.private:
            chosen = [p for p in partitions if not WHOLE.search(p[2])]
        else:
            chosen = [p for p in partitions if SYSTEM.match(p[2])]
        if not chosen:
            raise Error("no system partitions recognised. Run 'list' and choose with --only")
        method = args.method
        if method == "auto":
            method = "curl" if telnet.run("which curl")[0] == 0 else "tftp"
        os.makedirs(args.out, exist_ok=True)
        print("Copying %d partitions, %.0f MB, using %s" % (len(chosen), sum(p[1] for p in chosen) / 2 ** 20, method))
        failed, secret = 0, False
        for number, size, name in chosen:
            folder = args.out
            if not SYSTEM.match(name):
                folder, secret = os.path.join(args.out, PRIVATE_DIR), True
                os.makedirs(folder, mode=0o700, exist_ok=True)
            path = os.path.join(folder, file_name(number, name))
            if os.path.exists(path):
                print("%-24s already there, skipped" % os.path.basename(path))
                continue
            try:
                print("%-24s %s" % (os.path.basename(path),
                                    copy_partition(telnet, number, size, path, bind, router, method)), flush=True)
            except Error as e:
                failed += 1
                print("%-24s FAILED: %s" % (os.path.basename(path), e), flush=True)
                telnet.close()
                raise Error("stopped. Files already copied are kept, run the same command to continue")
    finally:
        telnet.close()
    if secret:
        print("\nFiles in %s contain your keys and passwords. Never share them." % PRIVATE_DIR)


def write_new(path, data):
    try:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(data)
    except FileExistsError:
        raise Error("%s already exists, not overwritten" % path)


def read(path):
    with open(path, "rb") as f:
        return f.read()


def open_folder(path):
    try:
        if os.name == "nt":
            os.startfile(path)
        else:
            subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", path],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


def ask_path(question):
    """Accepts a typed path or a file dragged onto the window."""
    path = input(question).strip()
    if len(path) > 1 and path[0] == path[-1] and path[0] in "'\"":
        path = path[1:-1]
    elif os.name != "nt":
        path = re.sub(r"\\(.)", r"\1", path)
    return os.path.expanduser(path)


def fresh(folder, name):
    """A file name that does not exist yet: name.ext, name-2.ext, ..."""
    base, extension = os.path.splitext(name)
    path, n = os.path.join(folder, name), 2
    while os.path.exists(path):
        path, n = os.path.join(folder, "%s-%d%s" % (base, n, extension)), n + 1
    return path


MENU = """
ZTE router dump
Copies the memory of YOUR router to this computer. The router is only read.

  1  Create the file that turns telnet ON   (do this first)
  2  Copy the system software               (kernel and rootfs)
  3  Copy everything                        (includes your keys and passwords)
  4  Decrypt my config.bin
  5  Create the file that turns telnet OFF
  0  Exit
"""


def guided(folder=None):
    folder = folder or os.path.join(os.path.expanduser("~"), "zte-router-dump")
    router = None
    while True:
        print(MENU)
        choice = input("Choose a number: ").strip()
        try:
            if choice == "0":
                return 0
            if choice not in ("1", "2", "3", "4", "5"):
                print("Please type a number from 0 to 5.")
                continue
            os.makedirs(folder, exist_ok=True)
            if choice in ("1", "5"):
                on = choice == "1"
                path = fresh(folder, "telnet_%s.bin" % ("on" if on else "off"))
                write_new(path, build_telnet_config(on))
                print("\nCreated: %s\n" % path)
                print("Now open your router's web page and log in, then:")
                if on:
                    print("  - FIRST download a normal configuration backup and keep it safe;")
                print("  - in the same section, restore the configuration using the file above;")
                print("  - the router restarts: wait until the internet is back.")
                if on:
                    print("Then come back here and choose 2, 3 or 4.")
                open_folder(folder)
                continue
            router = input("Router address [%s]: " % (router or "192.168.1.1")).strip() or router or "192.168.1.1"
            args = argparse.Namespace(host=router, port=23, user=None, out=folder, private=choice == "3",
                                      only=None, method="auto")
            if choice in ("2", "3"):
                print("This can take several minutes. Keep this window open.")
                command_dump(args)
                print("\nDone. Files are in: %s" % folder)
            else:
                config = read(ask_path("Drag your config.bin here and press Enter: "))
                private = os.path.join(folder, PRIVATE_DIR)
                found = [n for n in (os.listdir(private) if os.path.isdir(private) else []) if n.endswith("_tags.bin")]
                if not found:
                    print("The key is stored in the router, so it has to be copied first.")
                    args.name = "tags"
                    command_dump(args)
                    found = [n for n in os.listdir(private) if n.endswith("_tags.bin")]
                xml = decrypt_config(read(os.path.join(private, found[0])), config)
                path = fresh(private, "config.xml")
                write_new(path, xml)
                print("\nDone: %s\nThis file contains your passwords in clear text. Never share it." % path)
            open_folder(folder)
        except (Error, OSError) as e:
            print("\nError: %s" % e)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("telnet-config", help="build a config file that turns telnet on or off")
    p.add_argument("state", choices=["on", "off"])
    p.add_argument("output")
    for name, text in (("list", "show the flash partitions"), ("dump", "copy flash partitions")):
        p = commands.add_parser(name, help=text)
        p.add_argument("--host", default="192.168.1.1")
        p.add_argument("--port", type=int, default=23)
        p.add_argument("--user")
    p.add_argument("--out", default="router-dump", help="output folder (default: router-dump)")
    p.add_argument("--private", action="store_true", help="also copy partitions with your keys and passwords")
    p.add_argument("--only", metavar="N,N", help="copy only these mtd numbers")
    p.add_argument("--method", choices=["auto", "curl", "tftp"], default="auto")
    p = commands.add_parser("decrypt", help="decrypt a type 4 config.bin with the tags partition of the same router")
    p.add_argument("tags")
    p.add_argument("config")
    p.add_argument("output")
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        try:
            return guided()
        except (KeyboardInterrupt, EOFError):
            print()
            return 130
    args = parser.parse_args(argv)
    try:
        if args.command == "telnet-config":
            write_new(args.output, build_telnet_config(args.state == "on"))
            print("Written %s. Restore it from the router's web page, in the user configuration section." % args.output)
        elif args.command == "list":
            command_list(args)
        elif args.command == "dump":
            command_dump(args)
        else:
            xml = decrypt_config(read(args.tags), read(args.config))
            write_new(args.output, xml)
            print("OK, %d bytes. This file contains your passwords in clear text." % len(xml))
    except (Error, OSError) as e:
        print("Error: %s" % e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
