from __future__ import annotations
from dataclasses import dataclass
from typing import Callable, Generic, TypeVar, Union, Awaitable, Optional, List
from fastapi import FastAPI, Depends, HTTPException, Query
from pydantic import BaseModel, field_validator
from sqlalchemy import String, Integer, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
import logging, time
from uuid import uuid4
from collections import deque
from typing import Deque, List, Optional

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

# =========================
# 0) インフラ（DBセットアップ）
# =========================
DATABASE_URL = "sqlite+aiosqlite:///./app.db"

engine = create_async_engine(DATABASE_URL, echo=False, future=True)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

class Item(Base):
    __tablename__ = "items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sku: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    qty: Mapped[int] = mapped_column(Integer, nullable=False)

async def get_session() -> AsyncSession:
    async with SessionLocal() as session:
        yield session

# =========================
# 1) ROP: Result / AsyncResult
# =========================
T = TypeVar("T")
U = TypeVar("U")
E = TypeVar("E")

class Result(Generic[T, E]):
    def is_ok(self) -> bool: ...
    def is_err(self) -> bool: ...
    def map(self, f: Callable[[T], U]) -> "Result[U, E]": ...
    def and_then(self, f: Callable[[T], "Result[U, E]"]) -> "Result[U, E]": ...
    def map_err(self, f: Callable[[E], U]) -> "Result[T, U]": ...
    def unwrap_or(self, default: T) -> T: ...

class Ok(Result[T, E]):
    __slots__ = ("value",)
    def __init__(self, value: T): self.value = value
    def is_ok(self) -> bool: return True
    def is_err(self) -> bool: return False
    def map(self, f: Callable[[T], U]) -> "Result[U, E]": return Ok(f(self.value))
    def and_then(self, f: Callable[[T], "Result[U, E]"]) -> "Result[U, E]": return f(self.value)
    def map_err(self, f: Callable[[E], U]) -> "Result[T, U]": return Ok(self.value)
    def unwrap_or(self, default: T) -> T: return self.value

class Err(Result[T, E]):
    __slots__ = ("error",)
    def __init__(self, error: E): self.error = error
    def is_ok(self) -> bool: return False
    def is_err(self) -> bool: return True
    def map(self, f: Callable[[T], U]) -> "Result[U, E]": return Err(self.error)
    def and_then(self, f: Callable[[T], "Result[U, E]"]) -> "Result[U, E]": return Err(self.error)
    def map_err(self, f: Callable[[E], U]) -> "Result[T, U]": return Err(f(self.error))
    def unwrap_or(self, default: T) -> T: return default

ResultT = Union[Ok[T, E], Err[T, E]]  # 補助

class AsyncResult(Generic[T, E]):
    def __init__(self, coro: Awaitable[Result[T, E]]):
        self._coro = coro
    async def run(self) -> Result[T, E]:
        return await self._coro
    def map(self, f: Callable[[T], U]) -> "AsyncResult[U, E]":
        async def _coro():
            r = await self._coro
            return r.map(f)
        return AsyncResult(_coro())
    def and_then(self, f: Callable[[T], "AsyncResult[U, E]"]) -> "AsyncResult[U, E]":
        async def _coro():
            r = await self._coro
            if r.is_err(): return r  # type: ignore[return-value]
            return await f(r.value).run()  # type: ignore[arg-type]
        return AsyncResult(_coro())
    def map_err(self, f: Callable[[E], U]) -> "AsyncResult[T, U]":
        async def _coro():
            r = await self._coro
            return r.map_err(f)
        return AsyncResult(_coro())

def async_ok(v: T) -> AsyncResult[T, E]:
    async def _coro(): return Ok(v)
    return AsyncResult(_coro())

def async_err(e: E) -> AsyncResult[T, E]:
    async def _coro(): return Err(e)
    return AsyncResult(_coro())

# =========================
# 2) ドメイン：入出力スキーマ
# =========================
class CreateItemReq(BaseModel):
    sku: str
    qty: int
    @field_validator("sku")
    @classmethod
    def sku_not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("sku is blank")
        return v.strip()
    @field_validator("qty")
    @classmethod
    def qty_non_negative(cls, v: int) -> int:
        if v < 0:
            raise ValueError("qty must be >= 0")
        return v

class UpdateItemReq(BaseModel):
    sku: Optional[str] = None
    qty: Optional[int] = None
    @field_validator("sku")
    @classmethod
    def sku_trim(cls, v: Optional[str]) -> Optional[str]:
        if v is None: return v
        s = v.strip()
        if not s:
            raise ValueError("sku is blank")
        return s
    @field_validator("qty")
    @classmethod
    def qty_non_negative_opt(cls, v: Optional[int]) -> Optional[int]:
        if v is None: return v
        if v < 0:
            raise ValueError("qty must be >= 0")
        return v

class ItemRes(BaseModel):
    id: int
    sku: str
    qty: int

# =========================
# 3) ドメインエラー型（共通文字列に最終集約）
# =========================
@dataclass(frozen=True)
class ValidationErr: msg: str
@dataclass(frozen=True)
class TransformErr: msg: str
@dataclass(frozen=True)
class PersistErr: msg: str

# 同期Result→AsyncResultブリッジ
def step_sync(name: str, fn: Callable[[T], Result[U, E]], errmap: Callable[[E], str], tr: RailTracer):
    def _inner(x: T) -> AsyncResult[U, str]:
        r = fn(x)
        if r.is_ok():
            tr.ok(name)
            return async_ok(r.value)
        else:
            msg = errmap(r.error)
            tr.err(name, msg)
            return async_err(msg)
    return _inner

# 非同期版ブリッジ
def step_async(name: str, afn: Callable[[T], Awaitable[Result[U, E]]], errmap: Callable[[E], str], tr: RailTracer):
    def _inner(x: T) -> AsyncResult[U, str]:
        async def _coro():
            r = await afn(x)
            if r.is_ok():
                tr.ok(name)
                return Ok(r.value)
            else:
                msg = errmap(r.error)
                tr.err(name, msg)
                return Err(msg)
        return AsyncResult(_coro())
    return _inner

# =========================
# 4) ステップ関数（線路の駅）
# =========================
def validate_create(req: CreateItemReq) -> Result[CreateItemReq, ValidationErr]:
    sku = req.sku.upper()
    if len(sku) > 20:       return Err(ValidationErr("sku too long (<=20)"))
    if not sku.isalnum():   return Err(ValidationErr("sku must be alnum"))
    return Ok(CreateItemReq(sku=sku, qty=req.qty))

@dataclass(frozen=True)
class NewItem: sku: str; qty: int

def transform_create(req: CreateItemReq) -> Result[NewItem, TransformErr]:
    if req.qty % 2 != 0:    return Err(TransformErr("qty must be even"))
    return Ok(NewItem(sku=req.sku, qty=req.qty))

async def persist_create(new_item: NewItem, session: AsyncSession) -> Result[Item, PersistErr]:
    try:
        exists = await session.scalar(select(Item).where(Item.sku == new_item.sku))
        if exists:          return Err(PersistErr("sku already exists"))
        row = Item(sku=new_item.sku, qty=new_item.qty)
        session.add(row); await session.commit(); await session.refresh(row)
        return Ok(row)
    except Exception as ex:
        await session.rollback(); return Err(PersistErr(f"db error: {ex!r}"))

def to_response(row: Item) -> Result[ItemRes, str]:
    return Ok(ItemRes(id=row.id, sku=row.sku, qty=row.qty))

# --- 共通: id 検証/取得 ---
def validate_id(item_id: int) -> Result[int, ValidationErr]:
    return Ok(item_id) if item_id > 0 else Err(ValidationErr("id must be > 0"))

async def fetch_existing(item_id: int, session: AsyncSession) -> Result[Item, PersistErr]:
    row = await session.get(Item, item_id)
    return Ok(row) if row else Err(PersistErr("not found"))

# --- 更新 ---
@dataclass(frozen=True)
class UpdatePlan:
    id: int
    new_sku: Optional[str]
    new_qty: Optional[int]

def validate_update(req: UpdateItemReq) -> Result[UpdateItemReq, ValidationErr]:
    # 各フィールド個別ルール（存在する場合のみチェック）
    if req.sku is not None:
        up = req.sku.upper()
        if len(up) > 20:     return Err(ValidationErr("sku too long (<=20)"))
        if not up.isalnum(): return Err(ValidationErr("sku must be alnum"))
        req = UpdateItemReq(sku=up, qty=req.qty)
    return Ok(req)

def transform_update(item_id: int, req: UpdateItemReq) -> Result[UpdatePlan, TransformErr]:
    if req.qty is not None and (req.qty % 2 != 0):
        return Err(TransformErr("qty must be even"))
    return Ok(UpdatePlan(id=item_id, new_sku=req.sku, new_qty=req.qty))

async def persist_update(plan: UpdatePlan, session: AsyncSession) -> Result[Item, PersistErr]:
    try:
        row = await session.get(Item, plan.id)
        if not row: return Err(PersistErr("not found"))
        # sku変更なら一意チェック
        if plan.new_sku and plan.new_sku != row.sku:
            dup = await session.scalar(select(Item).where(Item.sku == plan.new_sku))
            if dup: return Err(PersistErr("sku already exists"))
            row.sku = plan.new_sku
        if plan.new_qty is not None:
            row.qty = plan.new_qty
        await session.commit(); await session.refresh(row)
        return Ok(row)
    except Exception as ex:
        await session.rollback(); return Err(PersistErr(f"db error: {ex!r}"))

# --- 削除 ---
async def persist_delete(item_id: int, session: AsyncSession) -> Result[None, PersistErr]:
    try:
        row = await session.get(Item, item_id)
        if not row: return Err(PersistErr("not found"))
        await session.delete(row); await session.commit()
        return Ok(None)
    except Exception as ex:
        await session.rollback(); return Err(PersistErr(f"db error: {ex!r}"))

# =========================
# 5) パイプライン（ROP）
# =========================
def pipeline_create(req: CreateItemReq, session: AsyncSession, tr: RailTracer) -> AsyncResult[ItemRes, str]:
    tr.start()
    return (
        async_ok(req)
        .and_then(step_sync("validate",  validate_create,  lambda e: f"validation failed: {e.msg}", tr))
        .and_then(step_sync("transform", transform_create, lambda e: f"transform failed: {e.msg}", tr))
        .and_then(step_async("persist",  lambda new: persist_create(new, session), lambda e: f"persist failed: {e.msg}", tr))
        .and_then(step_sync("response",  to_response,      lambda e: f"response convert failed: {e}", tr))
    )

@dataclass(frozen=True)
class UpdateCtx:
    item_id: int
    req: UpdateItemReq

def pipeline_update(item_id: int, req: UpdateItemReq, session: AsyncSession, tr: RailTracer) -> AsyncResult[ItemRes, str]:
    tr.start()
    return (
        async_ok(item_id)
        .and_then(step_sync("validate_id", validate_id, lambda e: f"validation failed: {e.msg}", tr))
        .and_then(step_async("exists",     lambda _id: fetch_existing(_id, session), lambda e: f"persist failed: {e.msg}", tr))
        .and_then(lambda _row_ok: async_ok(UpdateCtx(item_id, req)))   # 既存チェック済なのでidを流す
        .and_then(step_sync("validate",    lambda c: validate_update(c.req), lambda e: f"validation failed: {e.msg}", tr))
        .and_then(lambda vreq: async_ok(UpdateCtx(item_id, vreq)))
        .and_then(step_sync("transform",   lambda c: transform_update(c.item_id, c.req), lambda e: f"transform failed: {e.msg}", tr))
        .and_then(step_async("persist",    lambda plan: persist_update(plan, session),   lambda e: f"persist failed: {e.msg}", tr))
        .and_then(step_sync("response",    to_response, lambda e: f"response convert failed: {e}", tr))
    )

def pipeline_delete(item_id: int, session: AsyncSession, tr: RailTracer) -> AsyncResult[None, str]:
    tr.start()
    return (
        async_ok(item_id)
        .and_then(step_sync("validate_id", validate_id, lambda e: f"validation failed: {e.msg}", tr))
        .and_then(step_async("delete",     lambda _id: persist_delete(_id, session),     lambda e: f"persist failed: {e.msg}", tr))
    )

# =========================
# 6) FastAPIエンドポイント
# =========================
app = FastAPI()

@app.on_event("startup")
async def on_startup():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

@app.get("/health")
async def health():
    return {"ok": True}

@app.get("/items", response_model=List[ItemRes])
async def list_items(session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(Item))).scalars().all()
    return [ItemRes(id=r.id, sku=r.sku, qty=r.qty) for r in rows]

@app.get("/items/{item_id}", response_model=ItemRes)
async def get_item(item_id: int, session: AsyncSession = Depends(get_session)):
    row = await session.get(Item, item_id)
    if not row:
        raise HTTPException(status_code=404, detail="not found")
    return ItemRes(id=row.id, sku=row.sku, qty=row.qty)

@app.post("/items", response_model=ItemRes)
async def create_item(req: CreateItemReq, session: AsyncSession = Depends(get_session)):
    tr = RailTracer("POST /items")
    result = await pipeline_create(req, session, tr).run()
    tr.render()
    if result.is_ok(): return result.value
    msg = result.error
    status = 422 if ("validation" in msg or "transform" in msg) else (409 if "exists" in msg else 500)
    raise HTTPException(status_code=status, detail=msg)

@app.put("/items/{item_id}", response_model=ItemRes)
async def update_item(item_id: int, req: UpdateItemReq, session: AsyncSession = Depends(get_session)):
    tr = RailTracer(f"PUT /items/{item_id}")
    result = await pipeline_update(item_id, req, session, tr).run()
    tr.render()
    if result.is_ok(): return result.value
    msg = result.error
    status = 422 if ("validation" in msg or "transform" in msg) else (409 if "exists" in msg else (404 if "not found" in msg else 500))
    raise HTTPException(status_code=status, detail=msg)

@app.delete("/items/{item_id}", status_code=204)
async def delete_item(item_id: int, session: AsyncSession = Depends(get_session)):
    tr = RailTracer(f"DELETE /items/{item_id}")
    result = await pipeline_delete(item_id, session, tr).run()
    tr.render()
    if result.is_ok(): return
    msg = result.error
    status = 404 if "not found" in msg else (422 if "validation" in msg else 500)
    raise HTTPException(status_code=status, detail=msg)

@app.get("/traces", response_model=List[TraceRecordOut])
async def list_traces(limit: int = Query(50, ge=1, le=200), route: Optional[str] = None):
    # 新しい順で返す
    items = list(TRACES)[-limit:]
    if route:
        items = [r for r in items if r["route"].startswith(route)]
    # 新しい順に並べ替え
    items = list(reversed(items))
    return items

@app.get("/traces/{rid}", response_model=TraceRecordOut)
async def get_trace(rid: str):
    for rec in reversed(TRACES):
        if rec["rid"] == rid:
            return rec
    raise HTTPException(status_code=404, detail="trace not found")
