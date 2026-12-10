"""Append-only storage for recorded market data.

Written for the one failure that would hurt most: losing a day because the
process died mid-write. Records go in as one JSON object per line, so a crash
can damage at most the final line, and a reader that meets a broken line stops
there rather than throwing the file away.

Partitioned by stream, symbol and date. A day's file is only ever appended to,
never rewritten, which means a running recorder and a backtest reading the same
history cannot collide.

Deduplication is by timestamp, so re-running after an outage backfills the gap
instead of doubling the overlap. That makes the recorder restartable without
anyone having to reason about what it already has.
"""

import json
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(os.getenv("MARKET_DATA_DIR") or Path(__file__).resolve().parents[1] / "market_data")


def _identity(record):
    """What makes a record unique: its own key if it has one, else its timestamp."""
    return record.get("key") or record["ts"]


class Store:
    def __init__(self, root=None):
        self.root = Path(root) if root else ROOT
        self._seen = defaultdict(set)

    def path(self, stream, symbol, day):
        folder = self.root / stream / symbol.upper()
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{day.isoformat()}.jsonl"

    def _key(self, stream, symbol, day):
        return (stream, symbol.upper(), day.isoformat())

    def _known(self, stream, symbol, day):
        """Timestamps already on disk for this partition, read once and cached."""
        key = self._key(stream, symbol, day)
        if key in self._seen:
            return self._seen[key]
        stamps = {_identity(record) for record in self.read(stream, symbol, day)
                  if "ts" in record}
        self._seen[key] = stamps
        return stamps

    def append(self, stream, symbol, records):
        """Add records that are not already stored, returning how many were new.

        Flushed and synced on every batch. A recorder that buffers politely is a
        recorder that loses the afternoon when the laptop sleeps.
        """
        by_day = defaultdict(list)
        for record in records:
            moment = record.get("ts")
            if not moment:
                continue
            day = datetime.fromisoformat(moment).date()
            by_day[day].append(record)

        written = 0
        for day, batch in by_day.items():
            known = self._known(stream, symbol, day)
            fresh = [record for record in batch if _identity(record) not in known]
            if not fresh:
                continue
            with open(self.path(stream, symbol, day), "a", encoding="utf-8") as handle:
                for record in fresh:
                    handle.write(json.dumps(record, separators=(",", ":")) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            known.update(_identity(record) for record in fresh)
            written += len(fresh)
        return written

    def read(self, stream, symbol, day):
        """Every intact record for one day.

        A truncated final line is expected after a hard stop and is skipped in
        silence. A broken line in the middle means something worse, so reading
        halts there rather than quietly serving a hole to a backtest.
        """
        target = self.root / stream / symbol.upper() / f"{day.isoformat()}.jsonl"
        if not target.exists():
            return []
        records = []
        with open(target, encoding="utf-8") as handle:
            lines = handle.readlines()
        for position, line in enumerate(lines):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except ValueError:
                if position == len(lines) - 1:
                    break          # Torn tail from a crash. Nothing is lost but this.
                raise ValueError(
                    f"{target} is damaged at line {position + 1}, not at its end. "
                    f"Repair or remove it rather than reading past the gap.")
        return records

    def sessions(self, stream, symbol):
        folder = self.root / stream / symbol.upper()
        if not folder.exists():
            return []
        return sorted(datetime.strptime(item.stem, "%Y-%m-%d").date()
                      for item in folder.glob("*.jsonl"))

    def load_range(self, stream, symbol, start=None, end=None):
        """Every record across the stored days, in order. The backtest entry point."""
        out = []
        for day in self.sessions(stream, symbol):
            if (start and day < start) or (end and day > end):
                continue
            out.extend(self.read(stream, symbol, day))
        return out

    def summary(self):
        """What has been collected so far, for a recorder you have left running."""
        report = []
        if not self.root.exists():
            return report
        for stream_dir in sorted(self.root.iterdir()):
            if not stream_dir.is_dir():
                continue
            for symbol_dir in sorted(stream_dir.iterdir()):
                days = self.sessions(stream_dir.name, symbol_dir.name)
                if not days:
                    continue
                records = sum(1 for day in days
                              for _ in self.read(stream_dir.name, symbol_dir.name, day))
                report.append({
                    "stream": stream_dir.name, "symbol": symbol_dir.name,
                    "sessions": len(days), "records": records,
                    "first": days[0].isoformat(), "last": days[-1].isoformat(),
                })
        return report
