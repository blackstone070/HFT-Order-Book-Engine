"""Run with: python test_dashboard.py"""
import unittest

from Dashboard import ORDER, PACKET, Feed


def feed(*packets):
    result = Feed()
    for packet in packets:
        result.packet(PACKET.pack(*packet), now=0)
    return result


class FeedTest(unittest.TestCase):
    def test_resting_orders_add_up_at_each_price(self):
        s = feed((10, 1, 99, 30), (11, 1, 99, 20), (12, 2, 101, 5)).snapshot()
        self.assertEqual(s["bids"], [[99, 50, 2]])
        self.assertEqual(s["asks"], [[101, 5, 1]])

    def test_trade_reduces_the_order_that_was_resting(self):
        s = feed((10, 2, 101, 30), (11, 2, 101, 20), (50, 10, 101, 30), (50, 11, 101, 5)).snapshot()
        self.assertEqual(s["asks"], [[101, 15, 1]])
        self.assertEqual([t[3] for t in s["trades"]], ["buy", "buy"])
        self.assertEqual((s["count"], s["volume"], s["resting"]), (2, 35, 1))

    def test_seller_crossing_the_spread_hits_the_bid(self):
        s = feed((10, 1, 99, 30), (10, 60, 99, 30)).snapshot()
        self.assertEqual(s["bids"], [])
        self.assertEqual(s["trades"][0][3], "sell")

    def test_best_prices_come_first(self):
        s = feed((10, 1, 98, 1), (11, 1, 99, 1), (12, 2, 102, 1), (13, 2, 101, 1)).snapshot()
        self.assertEqual([r[0] for r in s["bids"]], [99, 98])
        self.assertEqual([r[0] for r in s["asks"]], [101, 102])

    def test_trade_with_an_unseen_order_is_flagged(self):
        s = feed((70, 80, 100, 5)).snapshot()
        self.assertEqual((s["unmatched"], s["count"]), (1, 1))

    def test_wrong_size_packets_are_ignored(self):
        f = Feed()
        f.packet(b"short")
        self.assertEqual(f.snapshot()["messages"], 0)

    def test_order_layout_matches_the_packed_c_struct(self):
        self.assertEqual(ORDER.size, 8 + 4 + 4 + 1)


if __name__ == "__main__":
    unittest.main()
