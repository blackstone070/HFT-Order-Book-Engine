# Limit Order Book Engine

A C++ limit order book with price-time priority matching. It receives orders over UDP, matches them, and publishes trades and new resting orders as 16-byte binary packets. A Python dashboard draws the market depth from that feed.

## How it works

```text
Trader.cpp ──UDP 12347──► main.cpp ──► OrderBook ──UDP 12346──► Dashboard.py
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

Needs Windows (the networking uses Winsock), MinGW g++, and Python 3 with `matplotlib`.

```powershell
g++ -std=c++17 -O3 main.cpp -o engine.exe -lws2_32
g++ -std=c++17 -O3 Trader.cpp -o trader.exe -lws2_32
```

Start each of these in its own terminal:

```powershell
python Dashboard.py
.\engine.exe
.\trader.exe
```

In the trader terminal, enter `price quantity side`, where side is `1` for buy and `0` for sell. For example, `102 50 1` buys 50 at 102.

## Limits

- Cancellation finds the order in constant time on average, but removing it from its price level is linear in the orders at that price. Storing list iterators would fix this. Cancels are not yet available over the network.
- Orders come from the pool, but price levels, list nodes and map entries still use the heap.
- Match timing includes sending the UDP packets. There is no benchmark suite yet.
- The dashboard adds resting orders but does not yet subtract matched volume.
- `MarketWatcher.cpp` listens on port 12345, while the engine publishes on 12346.
