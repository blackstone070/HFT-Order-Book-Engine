"""Live web dashboard for the limit order book engine.

    python Dashboard.py                         watch an engine that is already running
    python Dashboard.py --engine engine.exe     start the engine too, and chart its match latency

Then open http://localhost:8080. Needs only the Python standard library.

The engine sends 16-byte packets to UDP port 12346, as four unsigned 32-bit integers:

    resting order:  order_id, 1 = buy / 2 = sell, price, quantity left
    trade:          buyer_id, seller_id,          price, quantity traded

A second field of 1 or 2 marks a resting order, so real order IDs must be 3 or higher.
"""
import argparse
import json
import random
import re
import socket
import struct
import subprocess
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PACKET = struct.Struct("<IIII")
# id, price, quantity, is_buy. The engine's Order struct ends with two pointers that
# mean nothing on the network, so they are left off. This works for 32 and 64-bit builds.
ORDER = struct.Struct("<QiI?")
PERF = re.compile(r"Match Latency: (\d+) ns")
LEVELS = 40
LATENCY_BINS = [1_000, 2_000, 5_000, 10_000, 20_000, 50_000, 100_000, float("inf")]


class Feed:
    """Rebuilds the order book from the engine's packets."""

    def __init__(self):
        self.lock = threading.Lock()
        self.levels = {1: {}, 2: {}}  # side -> price -> {order_id: quantity}
        self.trades = deque(maxlen=400)
        self.latency = deque(maxlen=20_000)
        self.recent = deque(maxlen=20_000)
        self.count = self.volume = self.messages = self.unmatched = 0
        self.version = 0

    def packet(self, data, now=None):
        if len(data) != PACKET.size:
            return
        now = time.time() if now is None else now
        first, second, price, qty = PACKET.unpack(data)
        with self.lock:
            self.messages += 1
            self.version += 1
            self.recent.append(now)
            if second in (1, 2):
                level = self.levels[second].setdefault(price, {})
                level[first] = level.get(first, 0) + qty
            else:
                self._trade(first, second, price, qty, now)

    def _trade(self, buyer, seller, price, qty, now):
        # Trades happen at the resting order's price, so whichever ID rests there was hit.
        if self._reduce(2, price, seller, qty):
            taker = "buy"
        elif self._reduce(1, price, buyer, qty):
            taker = "sell"
        else:
            taker = None  # the order was placed before the dashboard started
            self.unmatched += 1
        self.count += 1
        self.volume += qty
        self.trades.append([round(now * 1000), price, qty, taker, buyer, seller])

    def _reduce(self, side, price, order_id, qty):
        level = self.levels[side].get(price)
        if not level or order_id not in level:
            return False
        level[order_id] -= qty
        if level[order_id] <= 0:
            del level[order_id]
        if not level:
            del self.levels[side][price]
        return True

    def best(self):
        with self.lock:
            return max(self.levels[1], default=None), min(self.levels[2], default=None)

    def add_latency(self, ns):
        with self.lock:
            self.latency.append(ns)
            self.version += 1

    def snapshot(self):
        now = time.time()
        with self.lock:
            while self.recent and self.recent[0] < now - 5:
                self.recent.popleft()

            def side(n, reverse):
                prices = sorted(self.levels[n], reverse=reverse)[:LEVELS]
                return [[p, sum(self.levels[n][p].values()), len(self.levels[n][p])] for p in prices]

            return {
                "bids": side(1, True),
                "asks": side(2, False),
                "trades": list(self.trades),
                "count": self.count,
                "volume": self.volume,
                "messages": self.messages,
                "rate": round(len(self.recent) / 5, 1),
                "resting": sum(len(o) for s in self.levels.values() for o in s.values()),
                "unmatched": self.unmatched,
                "latency": self._latency(),
            }

    def _latency(self):
        if not self.latency:
            return None
        values = sorted(self.latency)
        bins, low = [], 0
        for top in LATENCY_BINS:
            bins.append(sum(low <= v < top for v in values))
            low = top
        pick = lambda q: values[min(len(values) - 1, int(q * len(values)))]
        return {"n": len(values), "p50": pick(0.5), "p99": pick(0.99), "max": values[-1], "bins": bins}


class Gateway:
    """Sends orders to the engine, by hand or as a random test flow."""

    def __init__(self, feed, address):
        self.feed, self.address = feed, address
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.lock = threading.Lock()
        self.next_id = 1_000_000  # Trader.cpp starts at 50,000
        self.flow = threading.Event()
        threading.Thread(target=self._run_flow, daemon=True).start()

    def send(self, price, qty, is_buy):
        with self.lock:
            order_id = self.next_id
            self.next_id += 1
        self.sock.sendto(ORDER.pack(order_id, price, qty, is_buy), self.address)
        return order_id

    def _run_flow(self):
        fair = 100
        while True:
            self.flow.wait()
            bid, ask = self.feed.best()
            if bid and ask:
                fair += (bid + ask > 2 * fair) - (bid + ask < 2 * fair)
            fair = max(20, fair + random.choice([-1, 0, 0, 0, 0, 0, 1]))
            is_buy = random.random() < 0.5
            sign = 1 if is_buy else -1
            target = ask if is_buy else bid
            if target and random.random() < 0.45:
                price, qty = target + sign * random.randint(0, 1), random.randint(10, 120)
            else:
                price, qty = fair - sign * (1 + int(random.expovariate(0.3))), random.randint(10, 90)
            self.send(max(1, price), qty, is_buy)
            time.sleep(random.expovariate(8))


def make_handler(feed, gateway, page, http_port, engine):
    hosts = {f"localhost:{http_port}", f"127.0.0.1:{http_port}"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def allowed(self):
            # Stops other websites open in the same browser from reading or sending orders.
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in hosts and (
                origin is None or origin.removeprefix("http://") in hosts
            )

        def reply(self, code, body, kind="application/json"):
            body = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def state(self):
            return {"mode": "live", "engine": engine, "flow": gateway.flow.is_set(), **feed.snapshot()}

        def do_GET(self):
            if not self.allowed():
                return self.reply(403, {"error": "Open the dashboard at localhost"})
            if self.path == "/":
                return self.reply(200, page.read_bytes(), "text/html; charset=utf-8")
            if self.path == "/api/state":
                return self.reply(200, self.state())
            if self.path == "/api/stream":
                return self.stream()
            self.reply(404, {"error": "Not found"})

        def stream(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            seen, sent = None, 0
            try:
                while True:
                    key = (feed.version, gateway.flow.is_set())
                    if key != seen or time.time() - sent > 1:
                        self.wfile.write(f"data: {json.dumps(self.state())}\n\n".encode())
                        self.wfile.flush()
                        seen, sent = key, time.time()
                    time.sleep(0.2)
            except OSError:
                pass  # the browser tab was closed

        def do_POST(self):
            if not self.allowed() or self.headers.get("Content-Type") != "application/json":
                return self.reply(403, {"error": "Not allowed"})
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 1000)))
                if self.path == "/api/flow":
                    gateway.flow.set() if body["on"] is True else gateway.flow.clear()
                    return self.reply(200, {"flow": gateway.flow.is_set()})
                if self.path == "/api/order":
                    price, qty, side = body["price"], body["qty"], body["side"]
                    good = all(type(n) is int and 1 <= n <= 1_000_000 for n in (price, qty))
                    if not good or side not in ("buy", "sell"):
                        return self.reply(400, {"error": "Use whole numbers from 1 to 1,000,000"})
                    return self.reply(200, {"id": gateway.send(price, qty, side == "buy")})
            except (ValueError, KeyError, TypeError):
                return self.reply(400, {"error": "Bad request"})
            self.reply(404, {"error": "Not found"})

    return Handler


def listen(sock, feed):
    while True:
        try:
            feed.packet(sock.recv(2048))
        except ConnectionResetError:
            continue  # Windows reports an earlier send to a closed port this way


def watch_engine(process, feed):
    for line in process.stdout:
        found = PERF.search(line)
        if found:
            feed.add_latency(int(found.group(1)))
    print("The engine has stopped. Match data will not update until you restart it.")


def main():
    parser = argparse.ArgumentParser(description="Live dashboard for the order book engine")
    parser.add_argument("--engine", help="engine program to start, such as engine.exe")
    parser.add_argument("--port", type=int, default=8080, help="web page port (default 8080)")
    parser.add_argument("--feed-port", type=int, default=12346, help="port the engine publishes to")
    parser.add_argument("--order-port", type=int, default=12347, help="port the engine takes orders on")
    args = parser.parse_args()

    feed = Feed()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4_000_000)
    try:
        sock.bind(("127.0.0.1", args.feed_port))
    except OSError:
        sys.exit(f"Port {args.feed_port} is in use. Is another dashboard already running?")
    threading.Thread(target=listen, args=(sock, feed), daemon=True).start()

    gateway = Gateway(feed, ("127.0.0.1", args.order_port))
    page = Path(__file__).resolve().parent / "docs" / "index.html"
    try:
        server = ThreadingHTTPServer(
            ("127.0.0.1", args.port), make_handler(feed, gateway, page, args.port, bool(args.engine))
        )
    except OSError:
        sys.exit(f"Port {args.port} is in use. Try --port 8081")
    server.daemon_threads = True

    process = None
    if args.engine:
        try:
            process = subprocess.Popen(
                [str(Path(args.engine).resolve())], stdout=subprocess.PIPE, text=True, errors="replace"
            )
        except OSError as error:
            sys.exit(f"Could not start {args.engine}: {error}")
        threading.Thread(target=watch_engine, args=(process, feed), daemon=True).start()

    print(f"Dashboard: http://localhost:{args.port}   (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
    finally:
        if process:
            process.terminate()


if __name__ == "__main__":
    main()
