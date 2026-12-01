import unittest

from .support import project_module

DisplayCache = project_module("core.cache").DisplayCache


class CacheTests(unittest.TestCase):
    def test_ttl_capacity_and_clear(self):
        now = [0]
        cache = DisplayCache(10, capacity=2, clock=lambda: now[0])
        self.assertEqual(cache.get("a", lambda: 1), 1)
        self.assertEqual(cache.get("a", lambda: 2), 1)
        now[0] = 10
        self.assertEqual(cache.get("a", lambda: 3), 3)
        cache.get("b", lambda: 0)
        cache.get("c", lambda: 0)
        self.assertEqual(cache.get("a", lambda: 4), 4)
        cache.clear()
        self.assertEqual(cache.get("a", lambda: 5), 5)

    def test_zero_disables_cache(self):
        cache = DisplayCache(0)
        self.assertEqual(cache.get("key", lambda: 1), 1)
        self.assertEqual(cache.get("key", lambda: 2), 2)
