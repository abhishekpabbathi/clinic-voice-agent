import os
import json

try:
    import redis
except ImportError:
    redis = None

class MemoryStore:
    def __init__(self):
        self.session_cache = {}
        self.persistent_cache = {}
        self.redis_client = None
        if redis is not None:
            redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
            try:
                self.redis_client = redis.from_url(redis_url, decode_responses=True)
                self.redis_client.ping()
            except Exception:
                self.redis_client = None

    def _get_store(self, key):
        if self.redis_client:
            value = self.redis_client.get(key)
            if value:
                return json.loads(value)
            return None
        return self.session_cache.get(key) if key.startswith("session:") else self.persistent_cache.get(key)

    def _set_store(self, key, value, ttl=None):
        if self.redis_client:
            self.redis_client.set(key, json.dumps(value), ex=ttl)
            return
        if key.startswith("session:"):
            self.session_cache[key] = value
        else:
            self.persistent_cache[key] = value

    def read_session(self, session_id):
        return self._get_store(f"session:{session_id}") or {}

    def write_session(self, session_id, data):
        self._set_store(f"session:{session_id}", data, ttl=3600)

    def read_patient(self, patient_id):
        return self._get_store(f"patient:{patient_id}") or {}

    def write_patient(self, patient_id, data):
        self._set_store(f"patient:{patient_id}", data)
