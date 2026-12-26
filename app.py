#!/usr/bin/env python3
"""Ensemble Régie 1.9 • local controller with opt-in phone access."""

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import mobile
import argparse
import fcntl
import json
import os
import secrets
import shutil
import sqlite3
import tempfile
import threading
import webbrowser
import zlib
from getpass import getpass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from engine import CHANGED, CLI, DATA_ROOT, DEFAULT, LOCK, Room, check, location, notify

WEB = Path(__file__).resolve().parent / "web"
STATIC = {
    "/": ("index.html", "text/html"),
    "/qr.js": ("qr.js", "text/javascript"),
    "/receipts.js": ("receipts.js", "text/javascript"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}
STATIC["/roles.json"] = ("roles.json", "application/json")
STATIC["/locales.json"] = ("locales.json", "application/json")
STATIC["/stone.svg"] = ("stone.svg", "image/svg+xml")
STATIC["/themes.css"] = ("themes.css", "text/css")
STATIC["/iris.svg"] = ("iris.svg", "image/svg+xml")
THEMES = ("american", "french", "british")
PREFS = Path(os.environ.get("AI_ROOM_CONFIG", DATA_ROOT)) / "settings.json"


def valid_zone(value):
    if value == "auto":
        return True
    if not isinstance(value, str) or len(value) > 80:
        return False
    try:
        ZoneInfo(value)
        return True
    except (ValueError, ZoneInfoNotFoundError, OSError):
        return False


def preferences():
    try:
        data = json.loads(PREFS.read_text())
        if data["lang"] in ("en", "zh", "fr") and isinstance(data["path"], str):
            theme = data.get("theme")
            return dict(
                lang=data["lang"],
                path=data["path"],
                theme=theme if theme in THEMES else THEMES[0],
                zone=data["zone"] if valid_zone(data.get("zone")) else "auto",
            )
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return dict(path=DEFAULT, lang="en", theme=THEMES[0], zone="auto")


def configure(req):
    check(req.get("lang") in ("en", "zh", "fr"), "Unsupported language")
    previous = preferences()
    zone = req.get("zone", previous["zone"])
    check(valid_zone(zone), "Enter a valid time zone.")
    theme = req.get("theme", previous["theme"])
    check(theme in THEMES, "Unsupported theme")
    folder = Path(req["path"].strip()).expanduser()
    check(folder.is_absolute(), "Enter an absolute path")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    check(folder.is_dir() and os.access(folder, os.W_OK), "Select a writable folder")
    PREFS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    prefs = dict(path=str(folder.resolve()), lang=req["lang"], theme=theme, zone=zone)
    with tempfile.NamedTemporaryFile("w", dir=PREFS.parent, delete=False) as f:
        json.dump(prefs, f)
    os.replace(f.name, PREFS)
    return prefs


ROOMS = {}
ADMIN = secrets.token_urlsafe(32)


def add(req):
    _, file = location(req)
    check(all(r.file != file for r in ROOMS.values()), "Room already open")
    if req.get("restore"):
        check(file.is_file(), "Room not found. Check the name and folder.")
    else:
        file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle = os.open(
        file.with_name("." + file.name + ".lock"), os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600
    )
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        r = Room(req)
        check(r.d["id"] not in ROOMS, "Archive already open")
        r.handle = handle
    except BlockingIOError:
        os.close(handle)
        raise ValueError("Another client has this room open")
    except Exception:
        os.close(handle)
        raise
    ROOMS[r.d["id"]] = r
    notify()
    return r.d["id"]


def revisions():
    return [[key, room.version] for key, room in ROOMS.items()]


class Server(ThreadingHTTPServer):
    request_queue_size = 96


def dispatch(token, req, address):
    # Interface discovery may block. Keep it outside the scheduler lock.
    choices = mobile.interfaces() if token == ADMIN and req["op"] == "mobile" else None
    with LOCK:
        if req["op"] == "join":
            for r in ROOMS.values():
                if req.get("code") in r.tickets:
                    return r.connect(req["code"], req.get("client", "Skill"))
            raise ValueError("Invalid invitation")
        if not secrets.compare_digest(token, ADMIN):
            for r in ROOMS.values():
                if token in r.sessions:
                    if req["op"] == "read" and req.get("wait"):
                        CHANGED.wait_for(
                            lambda: token not in r.sessions
                            or r.ended
                            or r.paused
                            or (r.active and r.active["who"] == r.sessions[token]),
                            min(float(req["wait"]), 5),
                        )
                    return r.participant(token, req)
            raise ValueError("Reconnect to continue")
        op = req["op"]
        if op == "settings":
            return configure(req)
        if op == "create":
            return {"id": add(req)}
        if op == "watch":
            CHANGED.wait_for(lambda: revisions() != req.get("revision"), 12)
            return dict(changed=revisions() != req.get("revision"))
        if op == "state":
            r = ROOMS.get(req.get("room")) or next(iter(ROOMS.values()), None)
            rooms = []
            for x in ROOMS.values():
                x.expire()
                rooms.append(
                    dict(
                        id=x.d["id"],
                        name=x.d["name"],
                        count=len(x.d["log"]),
                        busy=bool(x.active),
                        ended=x.ended,
                        paused=x.paused,
                        pending=bool(x.pending),
                    )
                )
            data = dict(
                revision=revisions(),
                rooms=rooms,
                **preferences(),
                cli=[k for k in CLI if shutil.which(k)],
                skill=str(WEB.parent / "skills/ai-room/SKILL.md"),
            )
            data["sharing"] = {
                kind: gateway.state()
                for (owner, kind), gateway in mobile.SHARES.items()
                if owner is r
            }
            if r and req.get("known") != [r.d["id"], r.version]:
                data.update(
                    room=r.desktop.snapshot(r.snapshot(req.get("cursor"))), version=r.version
                )
                if r.active and r.members[r.active["who"]]["mode"] == "manual":
                    data["prompt"] = r.prompt()
            return data
        check(req["room"] in ROOMS, "Open a room first")
        r = ROOMS[req["room"]]
        if op == "mobile":
            return mobile.control(r, req, choices)
        if op in ("close", "delete"):
            if op == "delete":
                check(req.get("confirm") == r.d["name"], "Room name does not match")
                check(
                    not r.file.is_symlink() and os.path.samestat(r.identity, r.file.stat()),
                    "Archive path changed",
                )
                r.file.unlink()
            mobile.close(r)
            r.cancel()
            r.sessions.clear()
            r.tickets.clear()
            if op == "delete":
                r.file.with_name("." + r.file.name + ".lock").unlink(missing_ok=True)
            os.close(r.handle)
            del ROOMS[req["room"]]
            notify()
            return {}
        out = r.admin(r.desktop.request(req))
        if "invite" in out:
            out["invite"] = address.split(":")[-1] + "." + out["invite"]
        return out


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, body, mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    @property
    def address(self):
        return "127.0.0.1:" + str(self.server.server_port)

    def do_GET(self):
        if self.headers.get("Host") != self.address or self.path not in STATIC:
            return self.reply(404, b"{}")
        filename, mime = STATIC[self.path]
        self.reply(200, (WEB / filename).read_bytes(), mime)

    def do_POST(self):
        try:
            check(self.path == "/api" and self.headers.get("Host") == self.address)
            check(self.headers.get("Origin", "http://" + self.address) == "http://" + self.address)
            check(self.headers.get("Content-Type") == "application/json")
            n = int(self.headers.get("Content-Length", "0"))
            check(0 < n <= 160000, "Request too large")
            req = json.loads(self.rfile.read(n))
            token = self.headers.get("Authorization", "").removeprefix("Bearer ")
            out = dispatch(token, req, self.address)
        except (
            ValueError,
            OSError,
            KeyError,
            TypeError,
            AttributeError,
            sqlite3.Error,
            zlib.error,
        ) as exc:
            return self.reply(400, json.dumps({"error": str(exc)}).encode())
        self.reply(200, json.dumps(out, ensure_ascii=False).encode())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--terminal", action="store_true", help="Set up a room in the terminal")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--port", type=int, default=0)
    args = p.parse_args()
    if args.terminal:
        name = input("Room name: ")
        folder = preferences()["path"]
        path = input(f"Storage folder [{folder}]: ").strip() or folder
        password = getpass("Password (at least 6 characters): ")
        restore = location(dict(name=name, path=path))[1].exists()
        action = "Restore" if restore else "Create"
        if input(f"{action} {name} in {path}? [y/N] ").lower() != "y":
            return
        add(dict(name=name, path=path, password=password, restore=restore, demo=True))
    with Server(("127.0.0.1", args.port), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/#{ADMIN}"
        if os.environ.get("AI_ROOM_NATIVE"):
            # The private pipe also acts as a lifetime lease from the native shell.
            import sys

            def parent():
                sys.stdin.buffer.read(1)
                server.shutdown()

            print(url, flush=True)
            threading.Thread(target=parent, daemon=True).start()
        else:
            print(
                "Ensemble Régie v1.9 · Local dashboard. Keep this admin URL private.\n"
                + url
                + "\nKeep this window open. Press Ctrl+C to quit.",
                flush=True,
            )
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever(poll_interval=0.1)
        except KeyboardInterrupt:
            pass
        finally:
            with LOCK:
                for r in ROOMS.values():
                    mobile.close(r)
                    r.cancel()
                    os.close(r.handle)


if __name__ == "__main__":
    main()
