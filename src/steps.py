from typing import Awaitable, Callable, TypeVar
from sqlalchemy.ext.asyncio import AsyncSession
from .result import Result, Ok, Err, AsyncResult, async_ok, async_err
from .schemas import (
    CreateItemReq, UpdateItemReq, ItemRes, NewItem, UpdatePlan,
    ValidationErr, TransformErr, PersistErr
)
from .models import Item
from .tracer import RailTracer

T = TypeVar("T")
U = TypeVar("U")
E = TypeVar("E")

# === ステップブリッジ関数 ===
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

# === バリデーション ===
def validate_create(req: CreateItemReq) -> Result[CreateItemReq, ValidationErr]:
    if req.id <= 0:
        return Err(ValidationErr("id must be > 0"))
    return Ok(req)

def validate_id(item_id: int) -> Result[int, ValidationErr]:
    return Ok(item_id) if item_id > 0 else Err(ValidationErr("id must be > 0"))

def validate_update(req: UpdateItemReq) -> Result[UpdateItemReq, ValidationErr]:
    if req.id is not None and req.id <= 0:
        return Err(ValidationErr("id must be > 0"))
    return Ok(req)

# === 変換 ===
def transform_create(req: CreateItemReq) -> Result[NewItem, TransformErr]:
    if not req.success_failure:
        return Err(TransformErr("business rule failed: success_failure must be true"))
    return Ok(NewItem(id=req.id, success_failure=req.success_failure))

def transform_update(item_id: int, req: UpdateItemReq) -> Result[UpdatePlan, TransformErr]:
    if req.success_failure is not None and not req.success_failure:
        return Err(TransformErr("business rule failed: success_failure must be true"))
    return Ok(UpdatePlan(id=item_id, new_success_failure=req.success_failure))

# === 永続化 ===
async def persist_create(new_item: NewItem, session: AsyncSession) -> Result[Item, PersistErr]:
    try:
        exists = await session.get(Item, new_item.id)
        if exists:
            return Err(PersistErr("id already exists"))
        row = Item(id=new_item.id, success_failure=new_item.success_failure)
        session.add(row)
        await session.commit()
        await session.refresh(row)
        return Ok(row)
    except Exception as ex:
        await session.rollback()
        return Err(PersistErr(f"db error: {ex!r}"))

async def fetch_existing(item_id: int, session: AsyncSession) -> Result[Item, PersistErr]:
    row = await session.get(Item, item_id)
    return Ok(row) if row else Err(PersistErr("not found"))

async def persist_update(plan: UpdatePlan, session: AsyncSession) -> Result[Item, PersistErr]:
    try:
        row = await session.get(Item, plan.id)
        if not row:
            return Err(PersistErr("not found"))
        if plan.new_success_failure is not None:
            row.success_failure = plan.new_success_failure
        await session.commit()
        await session.refresh(row)
        return Ok(row)
    except Exception as ex:
        await session.rollback()
        return Err(PersistErr(f"db error: {ex!r}"))

async def persist_delete(item_id: int, session: AsyncSession) -> Result[None, PersistErr]:
    try:
        row = await session.get(Item, item_id)
        if not row:
            return Err(PersistErr("not found"))
        await session.delete(row)
        await session.commit()
        return Ok(None)
    except Exception as ex:
        await session.rollback()
        return Err(PersistErr(f"db error: {ex!r}"))

# === レスポンス変換 ===
def to_response(row: Item) -> Result[ItemRes, str]:
    return Ok(ItemRes(id=row.id, success_failure=row.success_failure))
