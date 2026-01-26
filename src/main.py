from typing import List, Optional
from fastapi import FastAPI, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Base, Item, engine, get_session
from .schemas import CreateItemReq, UpdateItemReq, ItemRes
from .tracer import RailTracer, TRACES, TraceRecordOut
from .pipelines import pipeline_create, pipeline_update, pipeline_delete

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

@app.on_event("startup")
async def on_startup():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    """
    Railway Oriented Programming ビジュアライゼーションダッシュボード
    """
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/ui/traces", response_class=HTMLResponse)
async def ui_traces(request: Request, limit: int = Query(20, ge=1, le=50)):
    """
    HTMXでトレース一覧を部分的に取得
    """
    items = list(TRACES)[-limit:]
    items = list(reversed(items))
    return templates.TemplateResponse("traces_list.html", {
        "request": request,
        "traces": items
    })

@app.get("/health")
async def health():
    """
    ヘルスチェック用エンドポイント
    """
    return {"ok": True}

@app.get("/items", response_model=List[ItemRes])
async def list_items(session: AsyncSession = Depends(get_session)):
    """
    登録済みアイテムの一覧を取得
    """
    rows = (await session.execute(select(Item))).scalars().all()
    return [ItemRes(id=r.id, success_failure=r.success_failure) for r in rows]

@app.get("/items/{item_id}", response_model=ItemRes)
async def get_item(item_id: int, session: AsyncSession = Depends(get_session)):
    """
    指定IDのアイテムを取得
    """
    row = await session.get(Item, item_id)
    if not row:
        raise HTTPException(status_code=404, detail="not found")
    return ItemRes(id=row.id, success_failure=row.success_failure)

@app.post("/items", response_model=ItemRes)
async def create_item(req: CreateItemReq, session: AsyncSession = Depends(get_session)):
    """
    新規アイテムを作成（鉄道指向パイプライン処理）
    """
    tr = RailTracer("POST /items")
    result = await pipeline_create(req, session, tr).run()
    tr.render()
    if result.is_ok(): return result.value
    msg = result.error
    status = 422 if ("validation" in msg or "transform" in msg) else (409 if "exists" in msg else 500)
    raise HTTPException(status_code=status, detail=msg)

@app.put("/items/{item_id}", response_model=ItemRes)
async def update_item(item_id: int, req: UpdateItemReq, session: AsyncSession = Depends(get_session)):
    """
    既存アイテムを更新（鉄道指向パイプライン処理）
    """
    tr = RailTracer(f"PUT /items/{item_id}")
    result = await pipeline_update(item_id, req, session, tr).run()
    tr.render()
    if result.is_ok(): return result.value
    msg = result.error
    status = 422 if ("validation" in msg or "transform" in msg) else (409 if "exists" in msg else (404 if "not found" in msg else 500))
    raise HTTPException(status_code=status, detail=msg)

@app.delete("/items/{item_id}", status_code=204)
async def delete_item(item_id: int, session: AsyncSession = Depends(get_session)):
    """
    指定IDのアイテムを削除（鉄道指向パイプライン処理）
    """
    tr = RailTracer(f"DELETE /items/{item_id}")
    result = await pipeline_delete(item_id, session, tr).run()
    tr.render()
    if result.is_ok(): return
    msg = result.error
    status = 404 if "not found" in msg else (422 if "validation" in msg else 500)
    raise HTTPException(status_code=status, detail=msg)

@app.get("/traces", response_model=List[TraceRecordOut])
async def list_traces(limit: int = Query(50, ge=1, le=200), route: Optional[str] = None):
    """
    実行トレース履歴を取得（最新200件から指定件数）
    """
    # 新しい順で返す
    items = list(TRACES)[-limit:]
    if route:
        items = [r for r in items if r["route"].startswith(route)]
    # 新しい順に並べ替え
    items = list(reversed(items))
    return items

@app.get("/traces/{rid}", response_model=TraceRecordOut)
async def get_trace(rid: str):
    """
    指定リクエストIDのトレース詳細を取得
    """
    for rec in reversed(TRACES):
        if rec["rid"] == rid:
            return rec
    raise HTTPException(status_code=404, detail="trace not found")

@app.delete("/clear", status_code=204)
async def clear_data(session: AsyncSession = Depends(get_session)):
    """
    管理用：全データとトレース履歴をクリア
    """
    # データベースの全アイテムを削除
    await session.execute(delete(Item))
    await session.commit()
    
    # トレース履歴をクリア
    TRACES.clear()
    
    return
