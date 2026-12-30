# Limit Order Book Engine

A C++ limit order book with price-time priority matching. It receives orders over UDP, matches them, and publishes trades and new resting orders as 16-byte binary packets. A live web dashboard rebuilds the order book from that feed.

**[Try the dashboard demo](https://blackstone070.github.io/HFT-Order-Book-Engine/)** (the C++ engine runs in your browser, with simulated orders)

## How it works

```text
Trader.cpp ──UDP 12347──► main.cpp ──► OrderBook ──UDP 12346──► Dashboard.py ──► browser
```

| Part | Design |
|---|---|
| Price levels | `std::map`, best bid and best ask first |
| Time priority | FIFO `std::list` of orders at each price |
| Order lookup | `std::unordered_map` from order ID to order |
| Order memory | Free-list pool, 200,000 slots allocated at startup |
| Market data | 16-byte packed `TradePacket` over UDP |

The engine prints the time taken by each match call.

## Run it

The engine needs Windows (its networking uses Winsock) and MinGW g++. The dashboard needs only Python 3.9 or newer.

```powershell
g++ -std=c++17 -O3 main.cpp -o engine.exe -lws2_32
python Dashboard.py --engine engine.exe
```

Open http://localhost:8080 and press **Start test orders**, or send your own.

To place orders from a terminal instead, build and run the trader:

```powershell
g++ -std=c++17 -O3 Trader.cpp -o trader.exe -lws2_32
.\trader.exe
```

Enter `price quantity side`, where side is `1` for buy and `0` for sell. For example, `102 50 1` buys 50 at 102.

## Dashboard

- Order book, market depth, trade prices and recent trades, updated up to five times a second
- Match latency: median, 99th percentile and slowest, when started with `--engine`
- Order entry and a random test flow, both sent through the real engine

It listens only on your own computer. `python Dashboard.py --help` lists the port options, and `python test_dashboard.py` runs the tests.

## Online demo

The demo runs the same matching code as the desktop engine. `web/engine_web.cpp` includes `OrderBook.cpp` unchanged and swaps the UDP publisher for a memory buffer, because browsers cannot send UDP. It is compiled to WebAssembly.

Each push to `main` compiles the engine, tests it and publishes the page with GitHub Actions. The test sends 20,000 random orders and compares every packet with a simple reference matcher.

To build it yourself, with Python and Node.js installed:

```sh
pip install ziglang==0.17.1
sh web/build.sh
node web/test_engine.mjs
```

## Limits

- Cancellation finds the order in constant time on average, but removing it from its price level is linear in the orders at that price. Storing list iterators would fix this. Cancels are not yet available over the network.
- Orders come from the pool, but price levels, list nodes and map entries still use the heap.
- Match timing includes sending the UDP packets. There is no benchmark suite yet.
- The feed has no snapshot, so the dashboard must start before the first order to show the full book. It warns you if it missed any.
- Order IDs must be 3 or higher, because the feed uses 1 and 2 to mark resting orders. Restarting `Trader.cpp` reuses its IDs.
- `MarketWatcher.cpp` listens on port 12345, while the engine publishes on 12346.
