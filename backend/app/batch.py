"""Processes CSV rows in the background, a few at a time."""
import asyncio
import uuid

from .config import BATCH_CONCURRENCY, ROW_ATTEMPTS
from .db import store
from .models import IngestRequest
from .pipeline import process
from .util import now

_slots = asyncio.Semaphore(BATCH_CONCURRENCY)   # shared by all uploads
_tasks: set[asyncio.Task] = set()
active: set[str] = set()


async def start(rows: list[dict]) -> dict:
    batch = {"batch_id": str(uuid.uuid4()), "state": "RUNNING", "created_at": now(), "rows": rows}
    await store.insert("batches", {"id": batch["batch_id"], "created_at": batch["created_at"],
                                   "data": batch})
    active.add(batch["batch_id"])
    task = asyncio.create_task(_run(batch))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return batch


async def _run(batch: dict) -> None:
    write = asyncio.Lock()

    async def persist():
        async with write:
            try:
                await store.update("batches", {"id": batch["batch_id"]}, {"data": batch})
            except Exception as e:
                print(f"could not save batch progress: {type(e).__name__}")

    async def one(row):
        async with _slots:
            row["status"] = "PROCESSING"
            await persist()
            for attempt in range(1, ROW_ATTEMPTS + 1):
                try:
                    lead, duplicate = await process(IngestRequest(**row["input"]), "csv")
                    # on a retry, the "duplicate" is our own earlier half-finished save
                    row.update(status="DUPLICATE" if duplicate and attempt == 1 else "DONE",
                               lead_id=lead["lead_id"], lead_status=lead["status"], error=None)
                    break
                except Exception as e:   # one bad row must not stop the others
                    row.update(status="FAILED",
                               error=f"processing error after {attempt} attempt(s): {type(e).__name__}")
                    if attempt < ROW_ATTEMPTS:
                        await asyncio.sleep(2 * attempt)
            await persist()

    try:
        await asyncio.gather(*(one(r) for r in batch["rows"] if r["status"] == "PENDING"))
        batch["state"] = "COMPLETED"
        await persist()
    finally:
        active.discard(batch["batch_id"])
