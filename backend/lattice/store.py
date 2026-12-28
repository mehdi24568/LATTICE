"""Local persistence (SQLite records + files) and a single-worker background job queue."""
from __future__ import annotations

import json
import logging
import math
import os
import queue
import re
import sqlite3
import threading
import time
import traceback
import uuid
import zipfile
from pathlib import Path

log = logging.getLogger("lattice")
KINDS = ("project", "material", "simulation", "dataset", "model", "pinn", "curve", "optimization",
         "robustness", "report", "verification", "experiment", "validation", "revision",
         "network", "plan", "decision")


def default_home() -> Path:
    return Path(os.environ.get("LATTICE_HOME") or Path.home() / ".lattice" / "data")


def clean(o):
    """JSON-safe copy: numpy scalars become Python numbers, non-finite floats become null."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [clean(v) for v in o]
    if hasattr(o, "tolist"):
        return clean(o.tolist())
    if isinstance(o, float) and not math.isfinite(o):
        return None
    return o


class NotFound(KeyError):
    pass


class Store:
    def __init__(self, home: Path | None = None):
        self.home = Path(home or default_home()).resolve()
        self.home.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.home / "lattice.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS records(
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, project TEXT, name TEXT NOT NULL,
                created REAL NOT NULL, refs TEXT NOT NULL, summary TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS by_kind ON records(kind, project, created);
            CREATE TABLE IF NOT EXISTS jobs(
                id TEXT PRIMARY KEY, kind TEXT, project TEXT, title TEXT, status TEXT, created REAL,
                started REAL, finished REAL, done REAL, total REAL, note TEXT, result TEXT, error TEXT);
        """)
        self.db.execute("UPDATE jobs SET status='interrupted', finished=?, error='The application closed "
                        "before this job finished.' WHERE status IN ('queued','running')", (time.time(),))
        self.db.commit()

    def new_id(self, kind):
        return f"{kind[:3]}-{time.strftime('%y%m%d')}-{uuid.uuid4().hex[:6]}"

    def folder(self, rid) -> Path:
        if not re.fullmatch(r"[a-z]{3}-\d{6}-[0-9a-f]{6}", rid):
            raise NotFound(rid)
        p = self.home / "artifacts" / rid
        p.mkdir(parents=True, exist_ok=True)
        return p

    def put(self, kind, name, summary, project=None, refs=None, body=None, rid=None, created=None):
        assert kind in KINDS
        rid = rid or self.new_id(kind)
        if body is not None:
            tmp = self.folder(rid) / "body.json.tmp"
            tmp.write_text(json.dumps(clean(body)), "utf-8")
            tmp.replace(tmp.with_suffix(""))
        with self._lock:
            self.db.execute("INSERT INTO records VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                            "name=excluded.name, summary=excluded.summary, refs=excluded.refs",
                            (rid, kind, project, name, created or time.time(), json.dumps(refs or {}),
                             json.dumps(clean(summary))))
            self.db.commit()
        return rid

    def _row(self, r):
        return {**dict(r), "refs": json.loads(r["refs"]), "summary": json.loads(r["summary"])}

    def get(self, rid, kind=None, body=False):
        with self._lock:
            r = self.db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
        if r is None or (kind and r["kind"] != kind):
            raise NotFound(rid)
        out = self._row(r)
        if body:
            p = self.folder(rid) / "body.json"
            out["body"] = json.loads(p.read_text("utf-8")) if p.exists() else None
        return out

    def list(self, kind=None, project=None, limit=500):
        q, a = "SELECT * FROM records WHERE 1=1", []
        for c, v in (("kind", kind), ("project", project)):
            if v:
                q += f" AND {c}=?"
                a.append(v)
        with self._lock:
            return [self._row(r) for r in self.db.execute(q + " ORDER BY created DESC LIMIT ?", (*a, limit))]

    def backup(self, target: Path) -> dict:
        """One zip with a consistent copy of the database and every stored file."""
        target = Path(target)
        if target.exists():
            raise ValueError(f"{target} already exists; choose another name")
        target.parent.mkdir(parents=True, exist_ok=True)
        snap, tmp = target.with_suffix(".db.tmp"), target.with_suffix(".zip.tmp")
        copy = sqlite3.connect(snap)
        try:
            with self._lock:
                self.db.backup(copy)
            copy.close()
            files = 0
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(snap, "lattice.db")
                for p in sorted((self.home / "artifacts").rglob("*")):
                    if p.is_file() and p.suffix != ".tmp":
                        z.write(p, p.relative_to(self.home).as_posix())
                        files += 1
            with zipfile.ZipFile(tmp) as z:
                if z.testzip() is not None:
                    raise OSError("the backup file is damaged")
            tmp.replace(target)
        finally:
            copy.close()
            snap.unlink(missing_ok=True)
            tmp.unlink(missing_ok=True)
        return {"path": str(target), "files": files, "bytes": target.stat().st_size, "records": len(self.list(limit=10**9))}

    # ------------------------------------------------------------ jobs
    def job_set(self, jid, **kw):
        with self._lock:
            self.db.execute(f"UPDATE jobs SET {', '.join(k + '=?' for k in kw)} WHERE id=?", (*kw.values(), jid))
            self.db.commit()

    def jobs(self, limit=50):
        with self._lock:
            rows = self.db.execute("SELECT * FROM jobs ORDER BY created DESC LIMIT ?", (limit,)).fetchall()
        return [{**dict(r), "result": json.loads(r["result"]) if r["result"] else None} for r in rows]

    def job(self, jid):
        with self._lock:
            r = self.db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
        if r is None:
            raise NotFound(jid)
        return {**dict(r), "result": json.loads(r["result"]) if r["result"] else None}

    def close(self):
        with self._lock:
            self.db.close()


def restore(archive: Path, home: Path) -> int:
    """Unpack a backup into a new, empty results folder. An existing workspace is never overwritten."""
    archive, home = Path(archive), Path(home).resolve()
    if home.exists() and any(home.iterdir()):
        raise ValueError(f"{home} is not empty; choose a new folder")
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        if "lattice.db" not in names:
            raise ValueError("this is not a LATTICE backup")
        for n in names:
            if n != "lattice.db" and not re.fullmatch(r"artifacts/[a-z]{3}-\d{6}-[0-9a-f]{6}/[^:\\]+", n) or ".." in Path(n).parts:
                raise ValueError(f"unexpected file in the backup: {n}")
        home.mkdir(parents=True, exist_ok=True)
        z.extractall(home)
    s = Store(home)
    n = len(s.list(limit=10**9))
    s.close()
    return n


class Jobs:
    """Runs one heavy computation at a time; progress is written by the computation itself."""

    def __init__(self, store: Store):
        self.store, self.q, self.flags = store, queue.Queue(), {}
        self.thread = threading.Thread(target=self._loop, daemon=True, name="lattice-jobs")
        self.thread.start()

    def submit(self, kind, title, fn, project=None):
        """fn(progress, cancelled) -> JSON-safe result."""
        jid = self.store.new_id("job")
        with self.store._lock:
            self.store.db.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,NULL,NULL,0,1,'',NULL,NULL)",
                                  (jid, kind, project, title, "queued", time.time()))
            self.store.db.commit()
        self.flags[jid] = threading.Event()
        self.q.put((jid, fn))
        return self.store.job(jid)

    def cancel(self, jid):
        j = self.store.job(jid)
        if j["status"] in ("queued", "running") and jid in self.flags:
            self.flags[jid].set()
            if j["status"] == "queued":
                self.store.job_set(jid, status="cancelled", finished=time.time())
        return self.store.job(jid)

    def _loop(self):
        from .data import Cancelled
        while True:
            item = self.q.get()
            if item is None:
                return
            jid, fn = item
            flag, last = self.flags[jid], [0.0]
            if flag.is_set():
                continue

            def progress(done, total, note=""):
                now = time.time()
                if now - last[0] > 0.2 or done >= total:
                    last[0] = now
                    self.store.job_set(jid, done=float(done), total=float(total), note=note)

            self.store.job_set(jid, status="running", started=time.time())
            log.info(json.dumps({"event": "job_start", "job": jid}))
            t = time.perf_counter()
            try:
                res = fn(progress, flag.is_set)
                self.store.job_set(jid, status="done", finished=time.time(), result=json.dumps(clean(res)))
                state = "done"
            except Cancelled:
                self.store.job_set(jid, status="cancelled", finished=time.time())
                state = "cancelled"
            except Exception as e:
                log.error(traceback.format_exc())
                self.store.job_set(jid, status="failed", finished=time.time(), error=f"{type(e).__name__}: {e}")
                state = "failed"
            log.info(json.dumps({"event": "job_end", "job": jid, "status": state,
                                 "seconds": round(time.perf_counter() - t, 3)}))

    def stop(self, timeout=20):
        for f in self.flags.values():
            f.set()
        self.q.put(None)
        self.thread.join(timeout=timeout)
