#!/usr/bin/env python3
"""Local room client. Standard input MCP or one-shot CLI commands."""

import argparse
import json
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(port, token, **data):
    url = "http://127.0.0.1:%d/api" % int(port)
    req = urllib.request.Request(
        url,
        json.dumps(data).encode(),
        {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    try:
        with OPENER.open(req, timeout=8) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise ValueError(json.load(e)["error"]) from None


def action(session, op, **args):
    if op == "join":
        port, code = args["invite"].split(".", 1)
        if not port.isdigit() or not re.fullmatch(r"[\w-]{28,36}", code):
            raise ValueError("Enter a valid invitation")
        if session:
            raise ValueError("Leave the current session first")
        result = call(port, "", op="join", code=code, client=args.get("client", "Ensemble Régie"))
        if result["state"] == "connected":
            session.update(port=port, token=result.pop("session"))
        return result
    if not session:
        raise ValueError("Join a room first")
    stop = time.monotonic() + min(int(args.pop("wait", 0)), 45)
    while True:
        result = call(
            session["port"], session["token"], op=op, wait=max(0, stop - time.monotonic()), **args
        )
        if op != "read" or result["state"] != "idle" or time.monotonic() >= stop:
            break

    # Confirm only after receiving and decoding the entire assigned context.
    if op == "read" and result.pop("confirm", False):
        call(session["port"], session["token"], op="ack", turn=result["context"]["turn"])
    if op == "leave":
        session.clear()
    return result


def cli():
    p = argparse.ArgumentParser()
    p.add_argument("op", choices=["join", "read", "send", "pass", "leave"])
    p.add_argument("--invite")
    p.add_argument("--client", default="CLI Skill")
    p.add_argument("--link", help="Local session ID returned by join")
    p.add_argument("--turn")
    p.add_argument("--wait", type=int, default=0)
    args = vars(p.parse_args())
    op = args.pop("op")
    link = args.pop("link")
    root = Path(os.environ.get("TMPDIR", "/tmp")) / ("airoom-" + str(os.getuid()))
    root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
        raise ValueError("Use a private temporary directory")
    if op == "join":
        link = secrets.token_hex(12)
    if not link or not re.fullmatch("[a-f0-9]{24}", link):
        raise ValueError("Specify --link")
    path = root / link
    session = {} if op == "join" else json.loads(path.read_text())
    if op == "send":
        args["text"] = sys.stdin.read()
    result = action(session, op, **args)
    if op == "join" and session:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            json.dump(session, f)
        result["link"] = link
    if op == "leave":
        path.unlink(missing_ok=True)
    print(json.dumps(result, ensure_ascii=False))


def mcp():
    specs = {
        "join": (
            "Request access. Repeat after user approves in Ensemble Régie.",
            ["invite"],
            ["client"],
        ),
        "read": (
            "Claim one assignment. Only ready authorizes work. Never repeat in_progress. Wait up to 45 seconds.",
            [],
            ["wait"],
        ),
        "send": (
            "Commit one reply. Retry only the same turn and identical text after a lost response.",
            ["turn", "text"],
            [],
        ),
        "pass": ("Skip current turn.", ["turn"], []),
        "leave": ("Disconnect this participant.", [], []),
    }
    tools = []
    for op, (description, required, optional) in specs.items():
        props = {x: {"type": "integer" if x == "wait" else "string"} for x in required + optional}
        tools.append(
            dict(
                name="room_" + op,
                description=description,
                inputSchema=dict(
                    type="object", properties=props, required=required, additionalProperties=False
                ),
            )
        )
    for t in tools:
        if t["name"] != "room_join":
            t["inputSchema"]["properties"]["link"] = {"type": "string"}
            t["inputSchema"]["required"].append("link")
    sessions = {}
    for line in sys.stdin:
        msg = {}
        try:
            msg = json.loads(line)
            if "id" not in msg:
                continue
            method = msg["method"]
            params = msg.get("params", {})
            if method == "initialize":
                result = dict(
                    protocolVersion=params.get("protocolVersion", "2025-06-18"),
                    capabilities={"tools": {}},
                    serverInfo={"name": "ai-room", "version": "1.9.0"},
                )
            elif method == "tools/list":
                result = {"tools": tools}
            elif method == "ping":
                result = {}
            elif method == "tools/call":
                try:
                    name = params["name"]
                    if name not in [t["name"] for t in tools]:
                        raise ValueError("Unknown tool")
                    args = dict(params.get("arguments", {}))
                    if name == "room_join":
                        session = {}
                        res = action(session, "join", **args)
                        if session:
                            link = secrets.token_hex(12)
                            sessions[link] = session
                            res["link"] = link
                    else:
                        link = args.pop("link")
                        res = action(sessions[link], name[5:], **args)
                        if name == "room_leave":
                            del sessions[link]
                    result = {
                        "content": [dict(type="text", text=json.dumps(res, ensure_ascii=False))]
                    }
                except Exception as e:
                    result = {"isError": True, "content": [dict(type="text", text=str(e))]}
            else:
                raise ValueError("Unsupported method")
            reply = {"result": result}
        except Exception as e:
            reply = {"error": {"code": -32601, "message": str(e)}}
        print(json.dumps(dict(jsonrpc="2.0", id=msg.get("id"), **reply)), flush=True)


if __name__ == "__main__":
    try:
        mcp() if sys.argv[1:] == ["mcp"] else cli()
    except (ValueError, OSError, KeyError) as e:
        sys.exit(str(e))
