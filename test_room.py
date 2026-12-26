"""Offline regression checks. No provider requests or credentials."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import mobile
from engine import CATALOG, CLI, DUTIES, LOCK, Room, london_time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

BRIDGE = Path(__file__).resolve().parent / "skills/ai-room/scripts/bridge.py"


def edit(room, name, mode="manual", priority=50, **extra):
    req = dict(op="edit", name=name, role="Member", icon="★", priority=priority, mode=mode, **extra)
    room.admin(req)
    return next(k for k, m in room.members.items() if m["name"] == name)


class TestRoom(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.req = dict(name="one", path=self.tmp.name, password="password-123")
        self.r = Room(self.req)

    def test_concurrent_post_read_and_reply(self):
        r = self.r
        member = edit(r, "Reviewer", "window")
        r.sessions["agent"] = member
        host = dict(op="post", nonce="1" * 32, text="Review", command=True)

        def race(fn):
            def run(_):
                with LOCK:
                    return fn()

            with ThreadPoolExecutor(max_workers=12) as workers:
                return list(workers.map(run, range(32)))

        posts = race(lambda: r.admin(host))
        self.assertEqual(sum(bool(x.get("duplicate")) for x in posts), 31)
        reads = race(lambda: r.participant("agent", dict(op="read")))
        self.assertEqual(sum(x["state"] == "in_progress" for x in reads), 31)
        (ctx,) = (x["context"] for x in reads if x["state"] == "ready")
        self.assertEqual(ctx["request_kind"], "command")
        self.assertEqual(ctx["history"], [])
        self.assertEqual(ctx["timezone"], "Europe/London")
        self.assertNotIn(host["nonce"], json.dumps(r.desktop.snapshot(r.snapshot())))
        send = dict(op="send", turn=ctx["turn"], text="Once")
        replies = race(lambda: r.participant("agent", send))
        self.assertEqual(sum(bool(x.get("duplicate")) for x in replies), 31)
        self.assertEqual([x["text"] for x in r.d["log"]], ["Review", "Once"])
        self.assertIsNone(r.active)
        with self.assertRaises(ValueError):
            r.participant("agent", dict(send, text="twice"))
        with self.assertRaises(ValueError):
            r.participant("agent", dict(op="pass", turn=ctx["turn"]))
        restored = Room(dict(self.req, restore=True))
        self.assertTrue(restored.admin(host)["duplicate"])
        self.assertEqual(len(restored.d["log"]), 2)
        self.assertIsNone(restored.active)
        with self.assertRaises(ValueError):
            restored.admin(dict(host, command=False))
        r.admin(dict(host, nonce="2" * 32))
        self.assertNotEqual(r.active["id"], ctx["turn"])
        self.assertTrue(r.participant("agent", send)["duplicate"])
        self.assertEqual(len(r.d["log"]), 3)

    def test_paused_turn_keeps_its_claim_and_does_not_see_later_tasks(self):
        r = self.r
        key = edit(r, "A", "window")
        r.sessions["agent"] = key
        r.admin(dict(op="post", text="Original request"))
        r.admin(dict(op="post", text="Do this later"))
        r.admin(dict(op="pause"))
        self.assertEqual(r.participant("agent", dict(op="read"))["state"], "paused")
        r.admin(dict(op="pause"))
        ctx = r.participant("agent", dict(op="read"))["context"]
        self.assertNotIn("Do this later", str(ctx))
        r.admin(dict(op="pause"))
        r.admin(dict(op="pause"))
        self.assertEqual(r.participant("agent", dict(op="read"))["state"], "in_progress")
        r.admin(dict(op="pause"))
        skip = dict(op="pass", turn=ctx["turn"])
        r.participant("agent", skip)
        self.assertTrue(r.participant("agent", skip)["duplicate"])
        self.assertIsNone(r.active)
        r.admin(dict(op="pause"))
        self.assertEqual(
            r.participant("agent", dict(op="read"))["context"]["request"], "Do this later"
        )

    def test_failed_reply_write_keeps_turn_for_same_submission(self):
        r = self.r
        key = edit(r, "A", "window")
        r.sessions["agent"] = key
        r.admin(dict(op="post", text="Task"))
        turn = r.participant("agent", dict(op="read"))["context"]["turn"]
        r.participant("agent", dict(op="ack", turn=turn))
        send = dict(op="send", turn=turn, text="Answer")
        with patch.object(r, "save", side_effect=OSError("Disk full")):
            with self.assertRaises(OSError):
                r.participant("agent", send)
        self.assertEqual(r.active["id"], turn)
        self.assertEqual(len(r.d["log"]), 1)
        self.assertEqual(r.participant("agent", dict(op="read"))["state"], "in_progress")
        r.participant("agent", send)
        self.assertEqual(len(Room(dict(self.req, restore=True)).d["log"]), 2)

    def test_skip_cannot_be_undone_by_handoff(self):
        r = self.r
        edit(r, "A", priority=80)
        edit(r, "B", priority=60)
        r.admin(dict(op="post", text="Review together"))
        r.admin(dict(op="skip", turn=r.active["id"]))
        r.finish(r.active["id"], "@A another review")
        self.assertIsNone(r.active)

    def test_london_clock_and_context(self):
        for utc, local in [
            ("2025-03-30T00:59:59+00:00", "2025-03-30 00:59:59 GMT"),
            ("2025-03-30T01:00:00+00:00", "2025-03-30 02:00:00 BST"),
            ("2025-10-26T00:30:00+00:00", "2025-10-26 01:30:00 BST"),
            ("2025-10-26T01:30:00+00:00", "2025-10-26 01:30:00 GMT"),
            ("2025-07-01T23:30:00+00:00", "2025-07-02 00:30:00 BST"),
        ]:
            self.assertEqual(london_time(datetime.fromisoformat(utc).timestamp() * 1000), local)
        r = self.r
        edit(r, "A", priority=80)
        edit(r, "B", priority=70)
        r.admin(dict(op="post", text="First"))
        r.finish(r.active["id"], "@B hello")
        context = r.context(r.active)
        self.assertEqual(context["history"], [])
        self.assertEqual(context["handoffs"][0]["time"], london_time(r.d["log"][1]["time"]))
        r.finish(r.active["id"], "Done")
        r.admin(dict(op="post", text="Next"))
        context = r.context(r.active)
        self.assertEqual(context["history"][-1]["time"], london_time(r.d["log"][2]["time"]))
        self.assertEqual(context["request_time"], london_time(r.d["log"][3]["time"]))

    def test_second_zone_migration_validation_and_persistence(self):
        with patch.object(app, "PREFS", Path(self.tmp.name) / "prefs.json"):
            self.assertEqual(app.preferences()["zone"], "auto")
            prefs = dict(path=self.tmp.name, lang="fr", theme="french", zone="Asia/Kathmandu")
            app.configure(prefs)
            self.assertEqual(app.preferences()["zone"], "Asia/Kathmandu")
            for bad in ("Not/AZone", "../zone", None, 123, ""):
                with self.assertRaises(ValueError):
                    app.configure(dict(prefs, zone=bad))
            self.assertEqual(app.preferences()["zone"], "Asia/Kathmandu")
            app.configure(dict(prefs, zone="auto"))
            self.assertEqual(app.preferences()["zone"], "auto")

    def test_presets_and_localized_duties(self):
        self.assertEqual([len(g) for g in CATALOG.values()], [5, 5, 5, 5])
        self.assertEqual(len(DUTIES), 20)
        labels = json.loads((app.WEB / "locales.json").read_text())
        for text in [*CATALOG, *DUTIES, *DUTIES.values()]:
            self.assertEqual(len(labels[text]), 2)
        r = self.r
        key = edit(r, "A")
        for role, brief in DUTIES.items():
            pre = [r.members[key]["name"], r.members[key]["role"]]
            r.admin(dict(op="profile", id=key, before=pre, name="A", role=role, preset=role))
            r.admin(dict(op="post", text="Test"))
            self.assertEqual(r.context(r.active)["duties"], brief)
            r.admin(dict(op="skip", turn=r.active["id"]))
        with self.assertRaises(ValueError):
            r.admin(
                dict(op="profile", id=key, before=["A", role], name="A", role=role, preset="Other")
            )

    def test_only_host_can_adopt_private_title(self):
        r = self.r
        brief = "Examine sample selection and missing data."
        a = edit(r, "A", "window", brief=brief)
        b = edit(r, "B", "window")
        r.sessions = {"first": a, "second": b}
        r.admin(dict(op="post", text="Confidential", dm=b))
        ctx = r.participant("second", dict(op="read"))["context"]
        self.assertNotIn(brief, str(ctx))
        r.participant("second", dict(op="pass", turn=ctx["turn"]))
        req = dict(op="suggest", id=a, previousBrief=brief)
        with self.assertRaises(ValueError):
            r.participant("first", req)
        r.admin(req)
        with self.assertRaises(ValueError):
            r.admin(req)
        self.assertEqual(r.participant("second", dict(op="read"))["state"], "idle")
        ctx = r.participant("first", dict(op="read"))["context"]
        self.assertEqual(ctx["request_kind"], "role_title")
        self.assertEqual(ctx["duties"], brief)
        self.assertNotIn("Confidential", str(ctx))
        self.assertEqual(ctx["members"], [])
        self.assertEqual(r.participant("first", dict(op="read"))["state"], "in_progress")
        send = dict(op="send", turn=ctx["turn"], text="Sampling Reviewer")
        r.participant("first", send)
        self.assertTrue(r.participant("first", send)["duplicate"])
        self.assertEqual(r.members[a]["role"], "Member")
        self.assertEqual(len(r.d["log"]), 1)
        self.assertEqual(r.suggestions[a], send["text"])
        update = dict(
            op="profile",
            name="A",
            id=a,
            role=send["text"],
            before=["A", "Member"],
            review=send["text"],
            brief=brief,
        )
        with self.assertRaises(ValueError):
            r.participant("first", update)
        r.admin(update)
        self.assertNotIn(a, r.suggestions)
        restored = Room(dict(self.req, restore=True))
        self.assertEqual(restored.members[a]["role"], "Sampling Reviewer")
        self.assertEqual(restored.members[a]["brief"], brief)
        r.admin(dict(op="post", dm=a, text="Proceed"))
        self.assertEqual(r.context(r.active)["duties"], brief)

    def test_title_is_not_a_command_and_stale_proposal_is_discarded(self):
        r = self.r
        key = edit(r, "A", brief="Review requirements.")
        edit(r, "B")
        req = dict(op="suggest", id=key, previousBrief="Review requirements.")
        for invalid in ("@B do this", "a\nb", "x" * 33):
            r.admin(req)
            r.admin(dict(op="manual", turn=r.active["id"], text=invalid))
            self.assertFalse(r.active or r.suggestions or r.d["log"])
        r.admin(req)
        r.admin(
            dict(
                op="profile",
                id=key,
                name="A",
                before=["A", "Member"],
                role="New",
                brief="Updated duties",
            )
        )
        r.admin(dict(op="manual", turn=r.active["id"], text="Old title"))
        self.assertFalse(r.suggestions)
        self.assertEqual(r.members[key]["role"], "New")
        with self.assertRaises(ValueError):
            r.admin(req)

    def test_preferences_are_separate(self):
        path = Path(self.tmp.name) / "settings.json"
        with patch.object(app, "PREFS", path):
            prefs = dict(
                lang="fr", theme="british", path=str(Path(self.tmp.name).resolve() / "new rooms")
            )
            app.configure(prefs)
            self.assertEqual(app.preferences(), dict(prefs, zone="auto"))
            self.assertTrue(self.r.file.exists())
            self.assertFalse(list(Path(prefs["path"]).iterdir()))
            with self.assertRaises(ValueError):
                app.configure(dict(prefs, lang="unknown"))

    def test_theme_preferences_and_migration(self):
        path = Path(self.tmp.name) / "settings.json"
        legacy = dict(lang="zh", path=self.tmp.name)
        path.write_text(json.dumps(legacy))
        with patch.object(app, "PREFS", path):
            self.assertEqual(app.preferences(), dict(legacy, theme="american", zone="auto"))
            for theme in app.THEMES:
                app.configure(dict(legacy, theme=theme))
                self.assertEqual(app.preferences()["theme"], theme)
                self.assertEqual(app.preferences()["lang"], "zh")
            with self.assertRaises(ValueError):
                app.configure(dict(legacy, theme="unknown"))
            self.assertEqual(app.preferences()["theme"], "british")

    def test_end_clear_and_start(self):
        r = self.r
        key = edit(r, "Sample")
        r.admin(dict(op="post", text="direct", dm=key))
        r.finish(r.active["id"], "private reply")
        r.admin(dict(op="post", text="group"))
        old = r.active["id"]
        r.admin(dict(op="stop"))
        with self.assertRaises(ValueError):
            r.admin(dict(op="post", text="rejected"))
        r.finish(old, "discarded")
        cursor = [r.generation, len(r.d["log"])]
        r.admin(dict(op="clear", dm="", confirm=r.d["id"]))
        self.assertEqual(r.snapshot(cursor)["offset"], 0)
        reopened = Room(dict(self.req, restore=True))
        self.assertTrue(reopened.ended)
        self.assertEqual([m["text"] for m in reopened.d["log"]], ["direct", "private reply"])
        reopened.admin(dict(op="start"))
        reopened.admin(dict(op="post", text="new"))
        self.assertEqual(reopened.d["log"][-1]["id"], 3)

    def test_delete_only_the_confirmed_archive(self):
        key = app.add(dict(self.req, name="remove"))
        file = app.ROOMS[key].file
        req = dict(op="delete", room=key, confirm="wrong")
        with self.assertRaises(ValueError):
            app.dispatch(app.ADMIN, req, "test")
        self.assertTrue(file.exists())
        app.dispatch(app.ADMIN, dict(req, confirm="remove"), "test")
        self.assertNotIn(key, app.ROOMS)
        self.assertFalse(file.exists())
        self.assertTrue(self.r.file.exists())

    def test_old_json(self):
        path = Path(self.tmp.name) / "legacy.airoom.json"
        path.write_text(json.dumps(dict(self.r.d, name="legacy")))
        legacy = Room(dict(self.req, restore=True, name="legacy"))
        legacy.admin(dict(op="post", text="old archive"))
        self.assertEqual(json.loads(path.read_text())["log"][0]["text"], "old archive")

    def test_reopen(self):
        r = self.r
        edit(r, "ABC")
        r.admin(dict(op="post", text="persist"))
        self.assertNotIn(self.req["password"].encode(), r.file.read_bytes())
        self.assertEqual(r.file.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(ValueError):
            Room(self.req)
        with self.assertRaises(ValueError):
            Room(dict(self.req, restore=True, password="invalid"))
        new = Room(dict(self.req, restore=True))
        self.assertEqual(new.d, r.d)
        self.assertIsNone(new.active)

    def test_priorities_and_revoke(self):
        r = self.r
        a = edit(r, "A", priority=20)
        b = edit(r, "B", priority=60)
        c = edit(r, "C", priority=40)
        r.admin(dict(op="post", text="all"))
        self.assertEqual(r.active["who"], b)
        edit(r, "A", priority=100, id=a)
        r.admin(dict(op="manual", turn=r.active["id"], text="review"))
        self.assertEqual(r.active["who"], a)
        stale = r.active["id"]
        r.admin(dict(op="pause"))
        self.assertEqual(r.active["id"], stale)
        r.admin(dict(op="pause"))
        self.assertEqual(r.active["id"], stale)
        r.admin(dict(op="remove", id=a))
        r.finish(stale, "should be discarded")
        self.assertEqual(len(r.d["log"]), 2)
        self.assertEqual(r.active["who"], c)
        r.admin(dict(op="stop"))
        self.assertFalse(r.active)
        self.assertFalse(r.queue)

    def test_mentions_and_direct(self):
        r = self.r
        a = edit(r, "Alpha")
        b = edit(r, "Beta")
        r.admin(dict(op="post", text="secret", dm=a))
        r.finish(r.active["id"], "@Beta private")
        self.assertIsNone(r.active)
        r.admin(dict(op="post", text="@Beta unique-group-message"))
        self.assertEqual(r.active["who"], b)
        self.assertNotIn("secret", r.prompt())
        r.finish(r.active["id"], "@Alpha Next")
        self.assertEqual(r.active["who"], a)
        r.finish(r.active["id"], "@Beta Next")
        self.assertEqual(r.d["log"][-1]["receipts"], {})
        self.assertIsNone(r.active)
        r.admin(dict(op="post", text="only private", dm=b))
        self.assertNotIn("unique-group-message", r.prompt())
        self.assertNotIn("secret", r.prompt())
        other = Room(dict(self.req, name="two"))
        edit(other, "Alpha")
        other.admin(dict(op="post", text="other"))
        r.admin(dict(op="stop"))
        self.assertTrue(other.active)
        self.assertNotIn("only private", other.prompt())

    def test_local_runner(self):
        r = self.r
        fake = [
            sys.executable,
            "-c",
            'import sys;print("seen" if "input test" in sys.stdin.read() else "bad")',
        ]
        with (
            patch.dict(CLI, {"testcli": fake}),
            patch("engine.MODES", ["testcli"]),
            patch("engine.shutil.which", return_value=sys.executable),
        ):
            with self.assertRaises(ValueError):
                edit(r, "runner", "testcli", enable=True)
            edit(r, "runner", "testcli", enable=True, confirmed=True)
            with LOCK:
                r.admin(dict(op="post", text="input test"))
            for _ in range(100):
                if not r.active:
                    break
                time.sleep(0.03)
            with LOCK:
                self.assertEqual(r.d["log"][-1]["text"], "seen")

    def test_exclusive_lock(self):
        req = dict(self.req, name="locked")
        key = app.add(req)
        opened = app.ROOMS.pop(key)
        try:
            with self.assertRaisesRegex(ValueError, "Another client"):
                app.add(dict(req, restore=True))
        finally:
            os.close(opened.handle)
        key = app.add(dict(req, restore=True))
        app.dispatch(app.ADMIN, dict(op="close", room=key), "127.0.0.1:9999")

    def test_remove_during_exchange_and_reuse_name(self):
        r = self.r
        x = edit(r, "Taylor", priority=90)
        y = edit(r, "Sam", priority=40)
        r.admin(dict(op="edge", edge=[x, y, "Guide"]))
        r.admin(dict(op="post", dm=x, text="private-original"))
        old = r.active["id"]
        r.admin(dict(op="post", text="for everyone"))
        r.admin(dict(op="remove", id=x))
        self.assertEqual(r.d["edges"], [])
        self.assertEqual(r.active["who"], y)
        r.finish(old, "stale response")
        self.assertEqual(len(r.d["log"]), 2)
        r.finish(r.active["id"], "current response")
        other = edit(r, "Taylor")
        self.assertNotEqual(x, other)
        r.admin(dict(op="post", dm=other, text="new-private"))
        self.assertNotIn("private-original", r.prompt())
        reopened = Room(dict(self.req, restore=True))
        self.assertNotIn(x, reopened.members)
        self.assertIn(other, reopened.members)
        self.assertEqual(reopened.d["log"][0]["text"], "private-original")

    def test_remove_revokes_pending_invite(self):
        r = self.r
        x = edit(r, "Guest", "window")
        code = r.admin(dict(op="invite", id=x))["invite"]
        r.connect(code, "Assistant")
        r.admin(dict(op="approve", id=x))
        r.admin(dict(op="remove", id=x))
        self.assertFalse(r.pending)
        with self.assertRaises(ValueError):
            r.connect(code, "Assistant")

    def test_access(self):
        r = self.r
        k = edit(r, "mentor", "window")
        code = r.admin(dict(op="invite", id=k))["invite"]
        self.assertEqual(r.connect(code, "approved")["state"], "waiting")
        self.assertEqual(r.connect(code, "a")["state"], "waiting")
        r.admin(dict(op="approve", id=k))
        token = r.connect(code, "a")["session"]
        with self.assertRaises(ValueError):
            r.connect(code, "a")
        with self.assertRaises(ValueError):
            r.participant(token, dict(op="pause"))
        r.admin(dict(op="remove", id=k))
        with self.assertRaises(ValueError):
            r.participant(token, dict(op="read"))

    def test_group_handoff_and_receipt_storage(self):
        r = self.r
        a = edit(r, "Lead", priority=90)
        b = edit(r, "Reader", priority=80)
        c = edit(r, "Offline", "window")
        r.admin(dict(op="post", command=True, text="Broadcast"))
        self.assertFalse(any("at" in x for x in r.d["log"][0]["receipts"].values()))
        r.finish(r.active["id"], "@Reader Read this")
        cursor = [r.generation, 2, r.version]
        self.assertEqual(r.context(r.active)["handoffs"][0]["text"], "@Reader Read this")
        self.assertEqual(r.active["sources"], [1, 2])
        r.finish(r.active["id"], "Confirmed")
        patches = r.snapshot(cursor)["patches"]
        self.assertIn("at", patches[1][a])
        self.assertIn("at", patches[1][b])
        self.assertIn("at", patches[2][b])
        self.assertNotIn("at", patches[1][c])
        self.assertIsNone(r.active)
        r.admin(dict(op="remove", id=b))
        edit(r, "Reader")
        self.assertEqual(Room(dict(self.req, restore=True)).d["log"], r.d["log"])

    def test_explicit_window_ack(self):
        r = self.r
        a = edit(r, "One", "window")
        b = edit(r, "Two", "window")
        r.sessions = {"first": a, "second": b}
        r.admin(dict(op="post", text="Private", dm=a))
        ctx = r.participant("first", dict(op="read"))["context"]
        ack = dict(op="ack", turn=ctx["turn"])
        with self.assertRaises(ValueError):
            r.participant("second", ack)
        self.assertNotIn("at", r.d["log"][0]["receipts"][a])
        r.participant("first", ack)
        last = r.version
        r.participant("first", ack)
        self.assertEqual(last, r.version)
        self.assertIn("at", r.d["log"][0]["receipts"][a])
        r.admin(dict(op="skip", turn=ctx["turn"]))
        with self.assertRaises(ValueError):
            r.participant("first", ack)
        r.admin(dict(op="post", text="Second", dm=b))
        r.admin(dict(op="stop"))
        self.assertNotIn("at", r.d["log"][-1]["receipts"][b])

    def test_discovery(self):
        devices = """en0: flags=2
        inet 192.168.4.5 netmask 0xffffff00
        status: active
utun7: flags=2
        inet 10.8.1.2 netmask 0xffffff00"""
        ts = json.dumps(
            {
                "BackendState": "Running",
                "Self": {
                    "DNSName": "regie.example.ts.net.",
                    "TailscaleIPs": ["100.100.4.5", "fd00::1"],
                },
            }
        )
        with patch("mobile.output", side_effect=["regie", devices, ts]):
            found = mobile.interfaces()
        self.assertEqual(set(found), {"192.168.4.5", "100.100.4.5"})
        self.assertEqual(found["192.168.4.5"]["net"], "192.168.4.0/24")
        self.assertEqual(found["100.100.4.5"]["kind"], "tail")
        self.assertIn(
            "regie:8765", mobile.authority("100.100.4.5", found["100.100.4.5"]["alias"], 8765)
        )
        with self.assertRaises(ValueError):
            mobile.authority("192.168.4.5", "bad/path", 8765)

    def test_independent_join_cards_and_auto_ports(self):
        first = self.r
        second = Room(dict(self.req, name="other"))
        choices = {"127.0.0.1": dict(kind="lan", net="127.0.0.0/8", alias="regie.local")}
        req = dict(action="on", kind="lan", addr="127.0.0.1", alias="regie.local", port="")
        for room in (first, second):
            self.addCleanup(mobile.close, room)
        with LOCK:
            card = mobile.control(first, req, choices)["shares"]["lan"]
            a = mobile.SHARES[first, "lan"]
            with self.assertRaisesRegex(ValueError, "Port in use"):
                mobile.control(second, dict(req, port=str(a.server_port)), choices)
            other = mobile.control(second, req, choices)["shares"]["lan"]
            b = mobile.SHARES[second, "lan"]
            self.assertNotEqual(a.server_port, b.server_port)
            self.assertNotEqual(card["code"], other["code"])
            self.assertNotIn(card["code"], str(first.d))
            self.assertNotIn(card["code"], str(card["urls"]))
            with self.assertRaises(ValueError):
                b.handle_phone("pair", "", dict(code=card["code"]))
            a.issue()
            with self.assertRaises(ValueError):
                a.handle_phone("pair", "", dict(code=card["code"]))
            token = a.handle_phone("pair", "", dict(code=a.code))["token"]
            self.assertEqual(a.state(), "paired")
            self.assertFalse(a.describe()["code"])
            with self.assertRaises(PermissionError):
                b.handle_phone("state", token, {})
            mobile.close(first)
            self.assertNotIn((first, "lan"), mobile.SHARES)
            self.assertFalse(a.valid(token))
            self.assertTrue(b.handle_phone("pair", "", dict(code=other["code"]))["token"])

    def test_mobile_scope_and_revocation(self):
        import http.client

        r = self.r
        member = edit(r, "Alpha")
        r.admin(dict(op="post", text="private detail", dm=member))
        r.admin(dict(op="stop"))
        r.admin(dict(op="start"))
        self.assertFalse(mobile.SHARES)
        srv = mobile.Gateway(
            r, "127.0.0.1", 0, {"kind": "lan", "net": "127.0.0.0/8"}, "regie.local"
        )
        self.addCleanup(srv.stop)
        host = "regie.local:" + str(srv.server_port)

        def send(op, token="", origin="http://" + host, target=host, **data):
            conn = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=3)
            try:
                conn.request(
                    "POST",
                    "/phone",
                    json.dumps(dict(op=op, **data)),
                    {
                        "Host": target,
                        "Origin": origin,
                        "Content-Type": "application/json",
                        "Authorization": "Bearer " + token,
                    },
                )
                res = conn.getresponse()
                return res.status, json.load(res)
            finally:
                conn.close()

        self.assertEqual(send("state", app.ADMIN)[0], 401)
        self.assertEqual(send("pair", origin="http://untrusted.invalid", code=srv.code)[0], 403)
        self.assertEqual(send("pair", target="untrusted.invalid", code=srv.code)[0], 403)
        code = srv.code
        for _ in range(5):
            self.assertEqual(send("pair", code="wrong")[0], 400)
        self.assertEqual(send("pair", code=code)[0], 400)
        srv.issue()
        srv.until = 0
        self.assertEqual(send("pair", code=srv.code)[0], 400)
        srv.issue()
        code = srv.code
        token = send("pair", code=code)[1]["token"]
        self.assertEqual(send("pair", code=code)[0], 400)
        for op in (
            "remove",
            "delete",
            "edit",
            "profile",
            "settings",
            "mobile",
            "clear",
            "pause",
            "invite",
        ):
            self.assertEqual(send(op, token)[0], 400)
        post = dict(dm="", text="command", command=True, nonce="c" * 32, room="different")
        self.assertEqual(send("post", token, **post)[0], 200)
        retry = send("post", token, **post)
        self.assertEqual(retry, (200, {"duplicate": True}))
        self.assertEqual(send("post", token, **dict(post, text="changed"))[0], 400)
        state = send("state", token)[1]
        self.assertEqual(len(state["log"]), 1)
        self.assertNotIn(member, json.dumps(state))
        self.assertEqual(send("state", token, dm=member)[0], 400)
        self.assertEqual(
            send("post", token, **dict(post, text="/rename @Alpha Bad", nonce="b" * 32))[0], 200
        )
        self.assertEqual(r.members[member]["name"], "Alpha")
        self.assertNotIn("private detail", str(state))
        for k in ("path", "hash", "pending", "cli", "prompt", "token"):
            self.assertNotIn(k, state)
        self.assertEqual(
            send("state", token, dm=next(iter(state["members"])))[1]["log"][0]["text"],
            "private detail",
        )
        srv.issue()
        self.assertEqual(send("state", token)[0], 401)
        token = send("pair", code=srv.code)[1]["token"]
        self.assertEqual(send("leave", token)[0], 200)
        self.assertEqual(send("state", token)[0], 401)

    def test_two_gpt_windows_live_profiles_and_private_ids(self):
        r = self.r
        app.ROOMS[r.d["id"]] = r
        self.addCleanup(app.ROOMS.clear)

        def host(op, **args):
            return app.dispatch(app.ADMIN, dict(op=op, room=r.d["id"], **args), "127.0.0.1:5000")

        def state():
            return host("state")["room"]

        def join(ref):
            invite = host("invite", id=ref)["invite"].split(".", 1)[1]
            r.connect(invite, "GPT")
            host("approve", id=ref)
            return r.connect(invite, "GPT")["session"]

        for name in ("Alpha", "Beta"):
            host("edit", name=name, role="Member", mode="window", icon="A", priority=50)
        a, b = r.members
        x, y = [m["id"] for m in state()["members"]]
        self.assertEqual(len({a, b, x, y}), 4)
        host("edge", edge=[x, y, "Guide"])
        first, second = join(x), join(y)
        self.assertNotEqual(first, second)
        host("post", text="private one", dm=x)
        ctx = r.participant(first, dict(op="read"))["context"]
        self.assertEqual(r.participant(second, dict(op="read"))["state"], "idle")
        for key in (a, b):
            self.assertNotIn(key, json.dumps(ctx))
            self.assertNotIn(key, json.dumps(state()))
        args = dict(id=x, before=["Alpha", "Member"], name="Muse", role="Lead reviewer")
        for token in (first, second):
            with self.assertRaises(ValueError):
                app.dispatch(token, dict(op="profile", **args), "test")
        for invalid in [
            dict(args, name="Beta"),
            dict(args, name="admin"),
            dict(args, id=a),
            dict(args, role=""),
        ]:
            with self.assertRaises(ValueError):
                host("profile", **invalid)
        host("profile", **args)
        with self.assertRaises(ValueError):
            host("profile", **args)
        self.assertEqual(len(r.d["log"]), 1)
        before = r.participant(first, dict(op="read"))
        self.assertEqual(before, dict(state="in_progress", member="Muse", role="Lead reviewer"))
        self.assertEqual(r.context(r.active)["relations"], [["Muse", "Guide", "Beta"]])
        r.participant(first, dict(op="send", turn=ctx["turn"], text="/profile @Beta Bad Owner"))
        self.assertEqual(r.members[b]["name"], "Beta")
        self.assertEqual(r.d["log"][-1]["name"], "Muse")
        self.assertEqual(r.d["log"][-1]["dm"], a)
        self.assertEqual(r.d["log"][0]["receipts"][a]["name"], "Alpha")
        host("post", dm=y, text="private two")
        other = r.participant(second, dict(op="read"))["context"]
        self.assertNotIn("private one", str(other))
        self.assertEqual(other["you"], "Beta")
        self.assertEqual(r.participant(first, dict(op="read"))["member"], "Muse")
        with self.assertRaises(ValueError):
            r.participant(first, dict(op="send", turn=other["turn"], text="wrong window"))
        r.participant(second, dict(op="pass", turn=other["turn"]))
        host("post", text="@Muse Next")
        self.assertEqual(r.active["who"], a)
        host("disconnect", id=x)
        self.assertIn(second, r.sessions)
        for key in (a, b):
            self.assertNotIn(
                key, json.dumps(host("state", cursor=[r.generation, len(r.d["log"]), 0]))
            )
        restored = Room(dict(self.req, restore=True))
        self.assertEqual(restored.members[a]["name"], "Muse")
        self.assertEqual(restored.members[a]["role"], "Lead reviewer")
        self.assertEqual(restored.d["edges"], [[a, b, "Guide"]])
        self.assertNotEqual(restored.desktop.ref(a), x)
        self.assertFalse(restored.sessions)

    def test_rename_during_handoff_cannot_redirect_to_reused_alias(self):
        r = self.r
        a = edit(r, "Lead")
        b = edit(r, "Peer")
        r.admin(dict(op="post", text="@Lead Ask Peer"))
        self.assertEqual(r.active["who"], a)
        self.assertNotIn(b, r.prompt())
        r.admin(
            dict(op="profile", id=b, before=["Peer", "Member"], name="Renamed", role="Reviewer")
        )
        replacement = edit(r, "Peer")
        r.finish(r.active["id"], "@Peer please review")
        self.assertEqual(r.active["who"], b)
        self.assertNotEqual(r.active["who"], replacement)
        self.assertEqual(r.context(r.active)["you"], "Renamed")

    def test_profile_legacy_json_and_save_failure(self):
        path = Path(self.tmp.name) / "legacy.airoom.json"
        identifier = "0123456789abcdef"
        member = dict(
            id=identifier,
            name="Old",
            icon="G",
            mode="manual",
            role="Member",
            muted=False,
            priority=40,
        )
        path.write_text(json.dumps(dict(self.r.d, name="legacy", members={identifier: member})))
        r = Room(dict(self.req, restore=True, name="legacy"))
        command = dict(
            op="profile", id=identifier, before=["Old", "Member"], name="New", role="Builder"
        )
        with patch.object(r, "save", side_effect=OSError("Disk unavailable")):
            with self.assertRaises(OSError):
                r.admin(command)
        self.assertEqual(r.members[identifier], member)
        r.admin(command)
        self.assertEqual(json.loads(path.read_text())["members"][identifier]["role"], "Builder")

    def test_skill_channels(self):
        r = self.r
        app.ROOMS[r.d["id"]] = r
        self.addCleanup(app.ROOMS.clear)
        srv = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        addr = "127.0.0.1:" + str(srv.server_port)

        def admin(op, **data):
            for field in ("id", "dm"):
                if field in data:
                    data[field] = r.desktop.ref(data[field])
            return app.dispatch(app.ADMIN, dict(op=op, room=r.d["id"], **data), addr)

        def cli(*args, text=""):
            result = subprocess.run(
                [sys.executable, str(BRIDGE), *args],
                env=dict(os.environ, TMPDIR=self.tmp.name),
                text=True,
                capture_output=True,
                input=text,
                timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        k = edit(r, "X", "window")
        invite = admin("invite", id=k)["invite"]
        self.assertEqual(cli("join", "--invite", invite)["state"], "waiting")
        admin("approve", id=k)
        link = cli("join", "--invite", invite)["link"]
        admin("post", dm=k, text="private")
        turn = cli("read", "--link", link)["context"]["turn"]
        self.assertIn("at", r.d["log"][0]["receipts"][k])
        self.assertEqual(cli("read", "--link", link)["state"], "in_progress")
        cli("send", "--link", link, "--turn", turn, text="private answer")
        self.assertTrue(
            cli("send", "--link", link, "--turn", turn, text="private answer")["duplicate"]
        )
        self.assertEqual(r.d["log"][-1]["dm"], k)
        cli("leave", "--link", link)
        invite = admin("invite", id=k)["invite"]
        with subprocess.Popen(
            [sys.executable, str(BRIDGE), "mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as proc:

            def rpc(method, **params):
                print(
                    json.dumps(dict(id=1, jsonrpc="2.0", method=method, params=params)),
                    file=proc.stdin,
                    flush=True,
                )
                return json.loads(proc.stdout.readline())["result"]

            def tool(name, **args):
                result = rpc("tools/call", name="room_" + name, arguments=args)
                self.assertFalse(result.get("isError"), result)
                return json.loads(result["content"][0]["text"])

            self.assertIn("tools", rpc("initialize")["capabilities"])
            self.assertEqual(len(rpc("tools/list")["tools"]), 5)
            self.assertEqual(tool("join", invite=invite, client="GPT")["state"], "waiting")
            admin("approve", id=k)
            link = tool("join", invite=invite, client="GPT")["link"]
            peer = edit(r, "Other", "window")
            another = admin("invite", id=peer)["invite"]
            self.assertEqual(tool("join", invite=another, client="GPT")["state"], "waiting")
            admin("approve", id=peer)
            link2 = tool("join", invite=another, client="GPT")["link"]
            self.assertNotEqual(link, link2)
            admin("profile", id=peer, before=["Other", "Member"], name="Delta", role="Guide")
            admin("post", text="public")
            self.assertEqual(tool("read", link=link2)["member"], "Delta")
            ctx = tool("read", link=link)["context"]
            self.assertNotIn("private answer", str(ctx))
            self.assertIn("at", r.d["log"][-1]["receipts"][k])
            self.assertEqual(tool("read", link=link)["state"], "in_progress")
            tool("send", link=link, turn=ctx["turn"], text="MCP success")
            self.assertTrue(
                tool("send", link=link, turn=ctx["turn"], text="MCP success")["duplicate"]
            )
            self.assertEqual(r.d["log"][-1]["text"], "MCP success")
            tool("leave", link=link)
            next_ctx = tool("read", link=link2)["context"]
            self.assertEqual((next_ctx["you"], next_ctx["role"]), ("Delta", "Guide"))
            self.assertNotIn("private answer", str(next_ctx))
            tool("send", link=link2, turn=next_ctx["turn"], text="Second answer")
            self.assertEqual(r.d["log"][-1]["sender"], peer)
            tool("leave", link=link2)
            proc.stdin.close()
            proc.wait(timeout=5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
