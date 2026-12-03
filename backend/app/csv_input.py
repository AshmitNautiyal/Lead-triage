"""Reads an uploaded CSV. Bad rows are reported one by one; good rows continue."""
import csv
import io

from pydantic import ValidationError

from .config import MAX_CSV_ROWS
from .models import IngestRequest


def parse_csv(data: bytes) -> list[dict]:
    """Raises ValueError only when the whole file is unusable."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("file must be UTF-8 encoded text")
    if "\x00" in text:
        raise ValueError("file is not a text CSV")
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = [h.strip().lower() for h in next(reader, [])]
        missing = {"source", "raw_text"} - set(header)
        if missing:
            raise ValueError(f"missing required column(s): {', '.join(sorted(missing))}")
        rows = []
        for values in reader:
            if not any(v.strip() for v in values):
                continue
            if len(rows) >= MAX_CSV_ROWS:
                raise ValueError(f"too many rows (maximum {MAX_CSV_ROWS})")
            row = {"row": len(rows) + 1, "status": "PENDING", "lead_id": None,
                   "error": None, "input": None}
            rows.append(row)
            if len(values) != len(header):
                row.update(status="FAILED", error=f"expected {len(header)} columns, got {len(values)}")
                continue
            item = dict(zip(header, values))
            try:
                row["input"] = IngestRequest(
                    source=item["source"].strip().lower(), raw_text=item["raw_text"],
                    external_id=item.get("external_id", "").strip() or None).model_dump()
            except ValidationError as e:
                err = e.errors()[0]
                row.update(status="FAILED", error=f"{err['loc'][0]}: {err['msg']}")
    except csv.Error as e:
        raise ValueError(f"malformed CSV: {e}")
    if not rows:
        raise ValueError("file has no data rows")
    return rows
