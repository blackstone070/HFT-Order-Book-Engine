// Browser build of the matching engine.
//
// OrderBook.cpp, MemoryManager.hpp and Types.hpp are compiled unchanged. Only the
// Publisher is replaced: browsers cannot send UDP, so the same TradePackets go into
// a buffer that the page reads after each order.
#include <cstdint>
#include <vector>
#include "../Types.hpp"

#define PUBLISHER_HPP  // Skip the Winsock publisher
class Publisher {
public:
    std::vector<TradePacket> packets;

    void broadcastTrade(uint32_t bId, uint32_t sId, uint32_t p, uint32_t q) {
        packets.push_back({bId, sId, p, q});
    }
};

#include "../MemoryManager.hpp"
#include "../OrderBook.cpp"

static MemoryManager manager;
static Publisher publisher;
static OrderBook book(manager, &publisher);

// Handles one order the way main.cpp does, and returns how many packets it produced.
extern "C" __attribute__((export_name("place_order")))
uint32_t place_order(uint32_t id, int32_t price, uint32_t qty, uint32_t is_buy) {
    publisher.packets.clear();
    Order* order = new (manager.allocate()) Order{id, price, qty, is_buy != 0};

    book.match(order);
    if (order->qty > 0) {
        book.insertOrder(order);
    } else {
        order->~Order();
        manager.deallocate(order);
    }
    return static_cast<uint32_t>(publisher.packets.size());
}

extern "C" __attribute__((export_name("packets")))
const TradePacket* packets() {
    return publisher.packets.data();
}
