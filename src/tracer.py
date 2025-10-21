import logging
import time
from collections import deque
from typing import Deque, List, Optional
from uuid import uuid4
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO, format="%(message)s")

# === トレース保存（最新200件リングバッファ） ===
TRACES: Deque[dict] = deque(maxlen=200)

# === Swagger用の出力モデル ===
class TraceStepOut(BaseModel):
    name: str
    status: str   # "ok" or "err"
    message: Optional[str] = None

class TraceRecordOut(BaseModel):
    rid: str
    route: str
    steps: List[TraceStepOut]
    status: str         # "SUCCESS" | "FAIL"
    duration_ms: float
    started_at: float   # epoch秒

class RailTracer:
    def __init__(self, route: str):
        self.rid = str(uuid4())[:8]
        self.route = route
        self.steps: list[tuple[str, str, str]] = []  # (name, "ok"/"err", msg)
        self.t0 = time.time()

    def start(self):
        logging.info(f"[{self.rid}] 🚦 START {self.route}")

    def ok(self, name: str):
        self.steps.append((name, "ok", ""))

    def err(self, name: str, msg: str):
        self.steps.append((name, "err", msg))

    def _compute_status(self) -> str:
        return "FAIL" if any(st == "err" for _, st, _ in self.steps) else "SUCCESS"

    def _duration_ms(self) -> float:
        return (time.time() - self.t0) * 1000.0

    def to_record(self) -> dict:
        return {
            "rid": self.rid,
            "route": self.route,
            "steps": [{"name": n, "status": st, "message": (m or None)} for (n, st, m) in self.steps],
            "status": self._compute_status(),
            "duration_ms": round(self._duration_ms(), 1),
            "started_at": self.t0,
        }

    def render(self):
        names = [n for (n, _, _) in self.steps]
        line = " ┌─ " + " ── ".join(names)
        marks = []
        stopped = False
        for (n, st, msg) in self.steps:
            if st == "ok":
                marks.append("✔")
            else:
                marks.append(f"✘ {msg}")
                stopped = True
                break
        mark_line = " ├─ " + " ── ".join(marks) if marks else " ├─"
        end = "SUCCESS" if not stopped and self.steps and self.steps[-1][1] == "ok" else "FAIL"
        dur = f"{self._duration_ms():.1f}ms"
        tail = f" └─ [{end}] ({dur})"
        logging.info(f"[{self.rid}] {line}")
        logging.info(f"[{self.rid}] {mark_line}")
        logging.info(f"[{self.rid}] {tail}")
        # ★ ここで保存（Swaggerから見れるようにする）
        TRACES.append(self.to_record())
