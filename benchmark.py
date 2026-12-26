"""Run a loopback benchmark with synthetic messages and no model calls."""

import http.client
import json
import os
import statistics
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import app


def main():
    with (
        tempfile.TemporaryDirectory() as folder,
        app.Server(("127.0.0.1", 0), app.Handler) as server,
    ):
        app.PREFS = Path(folder) / "settings.json"
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def request(op, **args):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
            start = time.perf_counter()
            try:
                conn.request(
                    "POST",
                    "/api",
                    json.dumps(dict(op=op, **args)),
                    {"Authorization": "Bearer " + app.ADMIN, "Content-Type": "application/json"},
                )
                response = conn.getresponse()
                data = json.load(response)
                assert response.status == 200, data
                return data, (time.perf_counter() - start) * 1000
            finally:
                conn.close()

        rooms = [
            request("create", path=folder, name=f"Room{i}", password=os.urandom(14).hex())[0]["id"]
            for i in range(4)
        ]

        def timed(job):
            index, op = job
            room = rooms[index % 4]
            if op == "post":
                return request(
                    op, room=room, text=f"Test {index} " + ("This is a synthetic message. " * 10)
                )[1]
            return request(op, room=room, known=[room, app.ROOMS[room].version])[1]

        for op in ("post", "state"):
            with ThreadPoolExecutor(max_workers=16) as pool:
                start = time.perf_counter()
                samples = sorted(pool.map(timed, ((i, op) for i in range(400))))
                duration = time.perf_counter() - start
                print(
                    f"{op}: 4 rooms, 16 clients, {len(samples)} requests, "
                    f"{len(samples) / duration:.0f} req/s, median {statistics.median(samples):.2f} ms, "
                    f"p95 {samples[379]:.2f} ms"
                )
        for room in rooms:
            assert len(app.ROOMS[room].d["log"]) == 100

        def size():
            return sum(f.stat().st_size for f in Path(folder).iterdir())

        print("Archive bytes:", size())
        for room in rooms:
            request("clear", room=room, dm="", confirm=room)
        print("After clearing all channels:", size())
        for i, room in enumerate(rooms):
            request("delete", room=room, confirm=f"Room{i}")
        print("After deleting all rooms:", size())
        assert not list(Path(folder).iterdir())
        server.shutdown()


if __name__ == "__main__":
    main()
