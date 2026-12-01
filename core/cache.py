"""Bounded cache for display text with no session or permission data."""

from collections import OrderedDict
from time import monotonic


class DisplayCache:
    def __init__(self, ttl, capacity=2048, clock=monotonic):
        self.ttl = ttl
        self.capacity = capacity
        self.clock = clock
        self._entries = OrderedDict()

    def get(self, key, make_value):
        if not self.ttl:
            return make_value()
        now = self.clock()
        cached = self._entries.get(key)
        if cached is not None and now < cached[0]:
            self._entries.move_to_end(key)
            return cached[1]
        value = make_value()
        self._entries[key] = (now + self.ttl, value)
        self._entries.move_to_end(key)
        if len(self._entries) > self.capacity:
            self._entries.popitem(last=False)
        return value

    def clear(self):
        self._entries.clear()
