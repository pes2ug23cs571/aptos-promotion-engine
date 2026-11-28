"""Bounded deterministic payload cache; eligibility is always supplied by caller."""
import json
from collections import OrderedDict, namedtuple
from threading import Lock
from app.pricing import price

CacheInfo = namedtuple('CacheInfo', 'hits misses maxsize currsize')

class PayloadCache:
    def __init__(self):
        self.data = OrderedDict()
        self.lock = Lock()
        self.hits = self.misses = 0

    def peek(self, key):
        with self.lock:
            if key in self.data:
                self.hits += 1
                self.data.move_to_end(key)
                return self.data[key]
        return None

    def __call__(self, *key, compiled=None):
        hit = self.peek(key)
        if hit is not None:
            return hit
        version, cart_json, visits, blocked, rules_json = key
        result = json.dumps(price(json.loads(cart_json), compiled if compiled is not None else json.loads(rules_json), version, visits, blocked), ensure_ascii=False, separators=(',', ':'))
        with self.lock:
            self.misses += 1
            self.data[key] = result
            self.data.move_to_end(key)
            if len(self.data) > 256:
                self.data.popitem(last=False)
        return result

    def cache_clear(self):
        with self.lock:
            self.data.clear()
            self.hits = self.misses = 0

    def cache_info(self):
        with self.lock:
            return CacheInfo(self.hits, self.misses, 256, len(self.data))

_encoded = PayloadCache()

def quote_key(cart, rules, version, visits, blocked):
    return (version, json.dumps(cart, sort_keys=True, separators=(',', ':')),
            visits, tuple(sorted(set(blocked))),
            rules.cache_key if hasattr(rules, 'cache_key') else json.dumps(rules, sort_keys=True, separators=(',', ':')))

def encode_quote(cart, rules, version, visits, blocked):
    return _encoded(*quote_key(cart, rules, version, visits, blocked),
                    compiled=rules if hasattr(rules, "cache_key") else None)
