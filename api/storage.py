"""
Storage layer for MiniCloud on Vercel.

Vercel Functions are stateless/serverless — nothing written to local disk survives
between invocations. So instead of local JSON files (the Node/Express version's
approach), everything here goes through Redis.

Set REDIS_URL (any Redis-compatible provider works, e.g. Upstash, which pairs
commonly with Vercel) and all data persists properly in production.

If REDIS_URL isn't set, this falls back to an in-memory dict. That's fine for local
development with `vercel dev` or `python api/index.py` (the process stays warm), but
in production on Vercel WITHOUT Redis, state will NOT reliably persist between
requests — different invocations can hit different, isolated function instances.
"""
import os
import json
import time
import fnmatch

_redis_client = None
_redis_checked = False


def _get_redis():
    global _redis_client, _redis_checked
    if _redis_checked:
        return _redis_client
    _redis_checked = True
    url = os.environ.get("REDIS_URL") or os.environ.get("KV_URL")
    if url:
        try:
            import redis
            _redis_client = redis.from_url(url, decode_responses=True)
            _redis_client.ping()
        except Exception:
            _redis_client = None
    return _redis_client


# ---- in-memory fallback state (per warm process only) ----
_mem_kv = {}
_mem_hash = {}
_mem_set = {}
_mem_list = {}
_mem_expiry = {}


class Store:
    def __init__(self):
        self.r = _get_redis()

    @property
    def backend(self):
        return "redis" if self.r else "memory (non-persistent across cold starts)"

    # ---- simple string keys (with optional TTL, used for rate limiting) ----
    def incr(self, key, ex=None):
        if self.r:
            v = self.r.incr(key)
            if ex:
                self.r.expire(key, ex)
            return v
        now = time.time()
        if key in _mem_expiry and _mem_expiry[key] < now:
            _mem_kv[key] = 0
        _mem_kv[key] = _mem_kv.get(key, 0) + 1
        if ex:
            _mem_expiry[key] = now + ex
        return _mem_kv[key]

    # ---- hash operations (used for most resources: field -> JSON value) ----
    def hset(self, name, field, value):
        if self.r:
            self.r.hset(name, field, json.dumps(value))
        else:
            _mem_hash.setdefault(name, {})[field] = value

    def hget(self, name, field):
        if self.r:
            v = self.r.hget(name, field)
            return json.loads(v) if v is not None else None
        return _mem_hash.get(name, {}).get(field)

    def hgetall(self, name):
        if self.r:
            d = self.r.hgetall(name)
            return {k: json.loads(v) for k, v in d.items()}
        return dict(_mem_hash.get(name, {}))

    def hdel(self, name, field):
        if self.r:
            self.r.hdel(name, field)
        else:
            _mem_hash.get(name, {}).pop(field, None)

    def hlen(self, name):
        if self.r:
            return self.r.hlen(name)
        return len(_mem_hash.get(name, {}))

    def hincrby(self, name, field, amount=1):
        if self.r:
            return self.r.hincrby(name, field, amount)
        _mem_hash.setdefault(name, {})
        _mem_hash[name][field] = _mem_hash[name].get(field, 0) + amount
        return _mem_hash[name][field]

    def delete_hash(self, name):
        if self.r:
            self.r.delete(name)
        else:
            _mem_hash.pop(name, None)

    # ---- set operations (used for bucket/queue/table name registries) ----
    def sadd(self, name, member):
        if self.r:
            self.r.sadd(name, member)
        else:
            _mem_set.setdefault(name, set()).add(member)

    def srem(self, name, member):
        if self.r:
            self.r.srem(name, member)
        else:
            _mem_set.get(name, set()).discard(member)

    def smembers(self, name):
        if self.r:
            return set(self.r.smembers(name))
        return set(_mem_set.get(name, set()))

    def sismember(self, name, member):
        if self.r:
            return bool(self.r.sismember(name, member))
        return member in _mem_set.get(name, set())

    # ---- list operations (used for the append-only monitor log) ----
    def lpush(self, name, value):
        if self.r:
            self.r.lpush(name, json.dumps(value))
        else:
            _mem_list.setdefault(name, []).insert(0, value)

    def ltrim(self, name, start, end):
        if self.r:
            self.r.ltrim(name, start, end)
        else:
            lst = _mem_list.get(name, [])
            if end == -1:
                end = len(lst) - 1
            _mem_list[name] = lst[start:end + 1]

    def lrange(self, name, start, end):
        if self.r:
            items = self.r.lrange(name, start, end)
            return [json.loads(i) for i in items]
        lst = _mem_list.get(name, [])
        if end == -1:
            end = len(lst) - 1
        return lst[start:end + 1]

    # ---- raw string get/set (object storage content, base64) ----
    def set_raw(self, key, value):
        if self.r:
            self.r.set(key, value)
        else:
            _mem_kv[key] = value

    def get_raw(self, key):
        if self.r:
            return self.r.get(key)
        return _mem_kv.get(key)

    def delete_raw(self, key):
        if self.r:
            self.r.delete(key)
        else:
            _mem_kv.pop(key, None)


store = Store()
