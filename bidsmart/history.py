"""Every uploaded file kept as a session: what it made, for as long as it is useful."""
import json
import pickle
import re
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from bidsmart.latest import Latest, load_latest

KEEP_DAYS = 90
# What a session id looks like. Anything else never reaches the disk.
_ID = re.compile(r"\d{8}-\d{6}(-\d{1,3})?")


class SessionStore:
    """One folder; each session is a .pkl of its results and a small .json to list it by."""

    def __init__(self, folder: Path):
        self._folder = folder
        self._lock = threading.RLock()
        self._loaded: tuple[str, int, Latest] | None = None

    def add(self, files: tuple[str, ...], latest: Latest, uploaded: datetime | None = None) -> str:
        uploaded = (uploaded or datetime.now()).replace(microsecond=0)
        with self._lock:
            key = self._free_id(uploaded)
            self._write(key, files, latest, uploaded)
            self._prune(uploaded.date())
            return key

    def update(self, key: str, latest: Latest) -> None:
        with self._lock:
            meta = self._meta(key)
            if meta:
                self._write(key, tuple(meta["files"]), latest, datetime.fromisoformat(meta["uploaded"]))

    def get(self, key: str) -> Latest | None:
        if not _ID.fullmatch(key):
            return None
        path = self._folder / f"{key}.pkl"
        with self._lock:
            try:
                stamp = path.stat().st_mtime_ns
            except OSError:
                return None
            if self._loaded and self._loaded[:2] == (key, stamp):
                return self._loaded[2]
            latest = load_latest(path)
            self._loaded = (key, stamp, latest) if latest else None
            return latest

    def delete(self, key: str) -> bool:
        if not _ID.fullmatch(key):
            return False
        with self._lock:
            found = (self._folder / f"{key}.pkl").exists()
            for suffix in (".pkl", ".json"):
                (self._folder / f"{key}{suffix}").unlink(missing_ok=True)
            self._loaded = None
            return found

    def list(self, today: date) -> list[dict]:
        """Newest upload first. A damaged entry is skipped."""
        with self._lock:
            items = [meta for path in self._folder.glob("*.json")
                     if _ID.fullmatch(path.stem) and (meta := self._meta(path.stem))]
        items.sort(key=lambda meta: (meta["uploaded"], meta["id"]), reverse=True)
        return [_summary(meta, today) for meta in items]

    def import_single_run(self, path: Path) -> str | None:
        """Keep the one run an earlier version saved, as a session. The file is renamed, not deleted."""
        latest = load_latest(path)
        if latest is None:
            return None
        key = self.add((latest.file,), latest, datetime.fromtimestamp(path.stat().st_mtime))
        path.replace(path.with_name(path.name + ".imported"))
        return key

    def _free_id(self, uploaded: datetime) -> str:
        base, number = f"{uploaded:%Y%m%d-%H%M%S}", 1
        key = base
        while (self._folder / f"{key}.json").exists():
            number += 1
            key = f"{base}-{number}"
        return key

    def _write(self, key: str, files: tuple[str, ...], latest: Latest, uploaded: datetime) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        meta = {
            "id": key, "uploaded": uploaded.isoformat(), "files": list(files),
            "read": len(latest.results), "shortlisted": len(latest.shortlist.cars),
            "auctions": sorted({result.car.auction for result in latest.results}),
            "sales": sorted(line.result.car.event_date.isoformat()
                            for line in latest.shortlist.cars if line.result.car.event_date),
        }
        # The results first: a listed session can always be opened.
        _replace(self._folder / f"{key}.pkl", pickle.dumps(latest))
        _replace(self._folder / f"{key}.json", json.dumps(meta).encode("utf-8"))
        self._loaded = None

    def _meta(self, key: str) -> dict | None:
        try:
            meta = json.loads((self._folder / f"{key}.json").read_text(encoding="utf-8"))
            datetime.fromisoformat(meta["uploaded"])
            return meta if meta["id"] == key else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _prune(self, today: date) -> None:
        cutoff = datetime.combine(today - timedelta(days=KEEP_DAYS), datetime.min.time()).isoformat()
        for path in self._folder.glob("*.json"):
            meta = self._meta(path.stem) if _ID.fullmatch(path.stem) else None
            if meta and meta["uploaded"] < cutoff:
                self.delete(path.stem)


def _summary(meta: dict, today: date) -> dict:
    sales = meta["sales"]
    ahead = sum(day >= today.isoformat() for day in sales)
    state = "undated" if not sales else "ahead" if ahead == len(sales) else "past" if not ahead else "some"
    return {**{k: meta[k] for k in ("id", "files", "uploaded", "read", "shortlisted")},
            "auctions": meta.get("auctions", ["Manheim"]),  # saved before BCA files were read
            "state": state, "first_sale": sales[0] if sales else None,
            "last_sale": sales[-1] if sales else None}


def _replace(path: Path, data: bytes) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)
