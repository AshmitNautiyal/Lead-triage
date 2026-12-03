"""Storage. Uses Supabase when configured, otherwise memory (data is lost on restart)."""
import copy

import httpx

from . import config

KEYS = {"leads": "id", "batches": "id", "settings": "key"}


class Conflict(Exception):
    pass


class MemoryStore:
    name = "memory"

    def __init__(self):
        self.tables = {t: {} for t in KEYS}

    async def insert(self, table, row):
        rows = self.tables[table]
        h = row.get("content_hash")
        if row[KEYS[table]] in rows or (h and any(r.get("content_hash") == h for r in rows.values())):
            raise Conflict()
        rows[row[KEYS[table]]] = copy.deepcopy(row)

    async def upsert(self, table, row):
        self.tables[table][row[KEYS[table]]] = copy.deepcopy(row)

    async def select(self, table, filters=None, limit=1000):
        found = [r for r in self.tables[table].values()
                 if all(r.get(k) == v for k, v in (filters or {}).items())]
        found.sort(key=lambda r: r.get("created_at", ""), reverse=True)
        return copy.deepcopy(found[:limit])

    async def update(self, table, filters, changes) -> bool:
        """Changes rows matching filters. Returns False if none matched."""
        matched = [r for r in self.tables[table].values()
                   if all(r.get(k) == v for k, v in filters.items())]
        for r in matched:
            r.update(copy.deepcopy(changes))
        return bool(matched)


class SupabaseStore:
    name = "supabase"

    async def _call(self, method, table, params=None, json=None, prefer=None):
        headers = {"apikey": config.SUPABASE_KEY}
        if config.SUPABASE_KEY.startswith("eyJ"):   # older JWT-style keys
            headers["Authorization"] = f"Bearer {config.SUPABASE_KEY}"
        if prefer:
            headers["Prefer"] = prefer
        async with httpx.AsyncClient(timeout=15) as client:
            res = await client.request(method, f"{config.SUPABASE_URL}/rest/v1/{table}",
                                       params=params, json=json, headers=headers)
        if res.status_code == 409:
            raise Conflict()
        res.raise_for_status()
        return res.json() if res.content else []

    async def insert(self, table, row):
        await self._call("POST", table, json=row)

    async def upsert(self, table, row):
        await self._call("POST", table, json=row, prefer="resolution=merge-duplicates")

    async def select(self, table, filters=None, limit=1000):
        params = {k: f"eq.{v}" for k, v in (filters or {}).items()}
        params["limit"] = str(limit)
        if table != "settings":
            params["order"] = "created_at.desc"
        return await self._call("GET", table, params=params)

    async def update(self, table, filters, changes) -> bool:
        params = {k: f"eq.{v}" for k, v in filters.items()}
        rows = await self._call("PATCH", table, params=params, json=changes,
                                prefer="return=representation")
        return bool(rows)


store = SupabaseStore() if config.SUPABASE_URL and config.SUPABASE_KEY else MemoryStore()
