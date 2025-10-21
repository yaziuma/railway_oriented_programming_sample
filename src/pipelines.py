from dataclasses import dataclass
from sqlalchemy.ext.asyncio import AsyncSession
from .result import AsyncResult, async_ok
from .schemas import CreateItemReq, UpdateItemReq, ItemRes
from .tracer import RailTracer
from .steps import (
    step_sync, step_async,
    validate_create, validate_id, validate_update,
    transform_create, transform_update,
    persist_create, fetch_existing, persist_update, persist_delete,
    to_response
)

@dataclass(frozen=True)
class UpdateCtx:
    item_id: int
    req: UpdateItemReq

def pipeline_create(req: CreateItemReq, session: AsyncSession, tr: RailTracer) -> AsyncResult[ItemRes, str]:
    tr.start()
    return (
        async_ok(req)
        .and_then(step_sync("validate",  validate_create,  lambda e: f"validation failed: {e.msg}", tr))
        .and_then(step_sync("transform", transform_create, lambda e: f"transform failed: {e.msg}", tr))
        .and_then(step_async("persist",  lambda new: persist_create(new, session), lambda e: f"persist failed: {e.msg}", tr))
        .and_then(step_sync("response",  to_response,      lambda e: f"response convert failed: {e}", tr))
    )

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
