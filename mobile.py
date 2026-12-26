"""Opt-in, room-scoped phone access. Never route phone requests to the admin handler."""

import errno
import ipaddress
import json
import math
import re
import secrets
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from engine import CHANGED, LOCK, MemberView, check

WEB = Path(__file__).resolve().parent / "web"
ASSETS = {
    "/": ("mobile.html", "text/html"),
    "/mobile.js": ("mobile.js", "text/javascript"),
    "/receipts.js": ("receipts.js", "text/javascript"),
    "/mobile.css": ("mobile.css", "text/css"),
    "/style.css": ("style.css", "text/css"),
    "/themes.css": ("themes.css", "text/css"),
    "/locales.json": ("locales.json", "application/json"),
    "/stone.svg": ("stone.svg", "image/svg+xml"),
    "/iris.svg": ("iris.svg", "image/svg+xml"),
}
TAIL = ipaddress.ip_network("100.64.0.0/10")
PRIVATE = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
SHARES = {}


def output(*argv):
    try:
        return subprocess.check_output(
            argv, stderr=subprocess.DEVNULL, timeout=2, text=True
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def interfaces():
    """Select IPv4 LAN subnets on physical interfaces and an authenticated Tailscale address."""
    choices = {}
    local = output("/usr/sbin/scutil", "--get", "LocalHostName")
    for part in re.split(r"(?m)^(?=\w+: flags)", output("/sbin/ifconfig")):
        if not re.match(r"(en|bridge)\d+: flags", part) or "status: inactive" in part:
            continue
        for addr, mask in re.findall(r"inet ([\d.]+) netmask (0x[\da-fA-F]+)", part):
            subnet = ipaddress.ip_network(
                (addr, str(ipaddress.ip_address(int(mask, 16)))), strict=False
            )
            if any(subnet.subnet_of(n) for n in PRIVATE):
                choices[addr] = dict(
                    kind="lan", net=str(subnet), alias=local + ".local" if local else ""
                )
    cli = shutil.which("tailscale") or "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
    try:
        info = json.loads(output(cli, "status", "--json"))
        if info.get("BackendState") == "Running":
            for addr in info["Self"]["TailscaleIPs"]:
                if ipaddress.ip_address(addr) in TAIL:
                    choices[addr] = dict(
                        kind="tail",
                        net=str(TAIL),
                        alias=info["Self"].get("DNSName", "").rstrip("."),
                    )
    except (TypeError, ValueError, KeyError, AttributeError):
        pass
    return choices


def authority(addr, alias, port):
    hosts = [addr]
    if alias:
        check(
            len(alias) <= 253
            and all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s) for s in alias.split(".")
            )
            and not alias.split(".")[-1].isdigit(),
            "Invalid hostname",
        )
        hosts.append(alias)
        if alias.endswith(".ts.net"):
            hosts.append(alias.split(".")[0])
    return [f"{h}:{port}" for h in dict.fromkeys(hosts)]


class Gateway(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, room, addr, port, interface, alias):
        self.room = room
        self.kind = interface["kind"]
        self.net = ipaddress.ip_network(interface["net"])
        self.hosts = authority(addr, alias, port)
        self.enabled = True
        self.token = self.code = ""
        self.expires = self.until = 0
        self.attempts = 0
        self.slots = threading.BoundedSemaphore(16)
        super().__init__((addr, port), Phone)
        self.hosts = authority(addr, alias, self.server_port)
        self.issue()
        threading.Thread(target=self.serve_forever, args=(0.1,), daemon=True).start()

    def verify_request(self, request, address):
        return (
            self.enabled
            and ipaddress.ip_address(address[0]) in self.net
            and self.slots.acquire(False)
        )

    def process_request_thread(self, *args):
        try:
            super().process_request_thread(*args)
        finally:
            self.slots.release()

    def issue(self):
        self.token = ""
        self.view = MemberView()
        self.ticket_id = secrets.token_hex(8)
        # Avoid reusing a live code across rooms or on immediate rotation.
        reserved = {gateway.code for gateway in SHARES.values()}
        reserved.add(getattr(self, "previous_code", None))
        while True:
            self.code = f"{secrets.randbelow(10**8):08d}"
            if self.code not in reserved:
                break
        self.previous_code = self.code
        self.until = time.monotonic() + 180
        self.attempts = 0
        self.room.touch()

    def state(self):
        if self.valid(self.token):
            return "paired"
        if self.code and time.monotonic() < self.until:
            return self.ticket_id
        return "expired"

    def describe(self):
        return dict(
            state=self.state(),
            urls=["http://" + h for h in self.hosts],
            paired=self.valid(self.token),
            seconds=max(0, math.ceil(self.until - time.monotonic())) if self.code else 0,
            code=self.code if time.monotonic() < self.until else "",
        )

    def valid(self, token):
        return bool(
            self.enabled
            and self.token
            and time.monotonic() < self.expires
            and secrets.compare_digest(token, self.token)
        )

    def stop(self):
        self.enabled = False
        self.code = self.token = ""
        self.room.touch()
        self.shutdown()
        self.server_close()

    def handle_phone(self, op, token, req):
        if not self.enabled:
            raise PermissionError()
        r = self.room
        if op == "pair":
            check(self.code and time.monotonic() < self.until, "Request a new code on the Mac")
            self.attempts += 1
            supplied = req.get("code")
            if not (
                isinstance(supplied, str)
                and supplied.isascii()
                and secrets.compare_digest(self.code, supplied)
            ):
                if self.attempts >= 5:
                    self.code = ""
                    self.room.touch()
                raise ValueError("Invalid pairing code")
            self.code = ""
            self.token = secrets.token_urlsafe(32)
            self.expires = time.monotonic() + 12 * 3600
            r.touch()
            return dict(token=self.token)
        if not self.valid(token):
            raise PermissionError()
        if op == "leave":
            self.token = ""
            r.touch()
            return {}
        if op == "post":
            mid = req["nonce"]
            check(isinstance(mid, str) and re.fullmatch(r"[a-f0-9]{32}", mid))
            check(isinstance(req["dm"], str) and isinstance(req["command"], bool))
            return r.admin(
                self.view.request(
                    dict(
                        op="post", dm=req["dm"], text=req["text"], command=req["command"], nonce=mid
                    )
                )
            )
        check(op == "state")
        version = req.get("version")
        CHANGED.wait_for(lambda: version != r.version or not self.valid(token), 10)
        if not self.valid(token):
            raise PermissionError()
        if r.version == version:
            return {"same": True}
        dm = req.get("dm", "")
        check(isinstance(dm, str))
        if dm:
            dm = self.view.resolve(dm)
        if dm and dm not in r.members:
            return dict(removed=True)
        # Send only the selected channel. No desktop paths, credentials or invitations.
        log = []
        more = False
        for msg in reversed(r.d["log"]):
            if msg["dm"] == dm:
                if len(log) == 60:
                    more = True
                    break
                msg = self.view.message(msg)
                log.append(
                    {
                        k: msg[k]
                        for k in (
                            "id",
                            "sender",
                            "name",
                            "time",
                            "kind",
                            "text",
                            "receipts",
                            "mode",
                        )
                        if k in msg
                    }
                )
        return dict(
            name=r.d["name"],
            version=r.version,
            ended=r.ended,
            paused=r.paused,
            active=r.members[r.active["who"]]["name"] if r.active and r.active["dm"] == dm else "",
            members={self.view.ref(k): m["name"] for k, m in r.members.items()},
            roles={self.view.ref(k): m["role"] for k, m in r.members.items()},
            log=log[::-1],
            more=more,
        )


class Phone(BaseHTTPRequestHandler):
    timeout = 15
    server_version = "Ensemble"
    sys_version = ""

    def log_message(self, *args):
        pass

    def reply(self, status, data, mime="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def do_GET(self):
        if self.headers.get("Host", "").lower() not in self.server.hosts or self.path not in ASSETS:
            return self.reply(404, {})
        filename, mime = ASSETS[self.path]
        self.reply(200, (WEB / filename).read_bytes(), mime)

    def do_POST(self):
        host = self.headers.get("Host", "").lower()
        if (
            host not in self.server.hosts
            or self.headers.get("Origin") != "http://" + host
            or self.path != "/phone"
            or self.headers.get("Content-Type") != "application/json"
            or self.headers.get("Transfer-Encoding")
        ):
            return self.reply(403, {})
        try:
            n = int(self.headers["Content-Length"])
            check(0 < n <= 160000)
            req = json.loads(self.rfile.read(n))
            token = self.headers.get("Authorization", "").removeprefix("Bearer ")
            with LOCK:
                result = self.server.handle_phone(req["op"], token, req)
        except PermissionError:
            return self.reply(401, {})
        except ValueError as e:
            errors = {
                "Room paused",
                "Start the conversation first",
                "Unknown mention. Add a space after the name.",
                "Request a new code on the Mac",
                "Invalid pairing code",
                "Select a member",
            }
            return self.reply(400, dict(error=str(e) if str(e) in errors else "Invalid request"))
        except (TypeError, KeyError, RecursionError, AttributeError, IndexError):
            return self.reply(400, {})
        except Exception:
            return self.reply(500, {})
        self.reply(200, result)


def close(room):
    for key in list(SHARES):
        if key[0] is room:
            SHARES.pop(key).stop()


def control(room, req, choices):
    action = req.get("action", "list")
    kind = req.get("kind")
    key = (room, kind)
    if action == "on":
        check(kind in ("lan", "tail") and key not in SHARES)
        addr = req["addr"]
        interface = choices.get(addr)
        check(interface and interface["kind"] == kind, "Network unavailable")
        requested = req.get("port")
        port = int(requested or 8765)
        check(1024 <= port <= 65535)
        alias = req.get("alias", "").strip().lower()
        check(kind != "tail" or alias in ("", interface["alias"].lower()))
        try:
            SHARES[key] = Gateway(room, addr, port, interface, alias)
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
            if requested:
                raise ValueError("Port in use. Leave it blank for automatic selection.") from exc
            # A second room can use the same network without manual configuration.
            SHARES[key] = Gateway(room, addr, 0, interface, alias)
    elif action == "off":
        if key in SHARES:
            SHARES.pop(key).stop()
    elif action == "renew":
        check(key in SHARES)
        SHARES[key].issue()
    else:
        check(action == "list")
    return dict(
        choices=choices, shares={k: s.describe() for (r, k), s in SHARES.items() if r is room}
    )
