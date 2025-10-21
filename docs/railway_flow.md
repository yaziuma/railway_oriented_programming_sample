# 🚄 Railway Oriented Programming フロー図

## 全体アーキテクチャ

```mermaid
graph TD
    A[Request] --> B[Pipeline Start]
    B --> C{Validate}
    C -->|✔ Success| D{Transform}
    C -->|✘ Fail| E[Error Response]
    D -->|✔ Success| F{Persist}
    D -->|✘ Fail| E
    F -->|✔ Success| G[Response]
    F -->|✘ Fail| E
    G --> H[Success Response]
    E --> I[HTTP Error]
    
    style C fill:#e1f5fe
    style D fill:#e8f5e8
    style F fill:#fff3e0
    style E fill:#ffebee
```

## CREATE処理フロー

```mermaid
sequenceDiagram
    participant Client
    participant API
    participant Tracer
    participant Pipeline
    participant Steps
    participant DB

    Client->>API: POST /items {"id":1, "success_failure":true}
    API->>Tracer: RailTracer("POST /items")
    API->>Pipeline: pipeline_create(req, session, tracer)
    
    Pipeline->>Steps: validate_create(req)
    alt id > 0
        Steps-->>Pipeline: Ok(req)
        Pipeline->>Tracer: ok("validate")
    else id <= 0
        Steps-->>Pipeline: Err("id must be > 0")
        Pipeline->>Tracer: err("validate", msg)
        Pipeline-->>API: AsyncResult[Err]
    end
    
    Pipeline->>Steps: transform_create(req)
    alt success_failure == true
        Steps-->>Pipeline: Ok(NewItem)
        Pipeline->>Tracer: ok("transform")
    else success_failure == false
        Steps-->>Pipeline: Err("business rule failed")
        Pipeline->>Tracer: err("transform", msg)
        Pipeline-->>API: AsyncResult[Err]
    end
    
    Pipeline->>Steps: persist_create(new_item, session)
    Steps->>DB: Check if ID exists
    alt ID not exists
        Steps->>DB: INSERT new item
        Steps-->>Pipeline: Ok(Item)
        Pipeline->>Tracer: ok("persist")
    else ID exists
        Steps-->>Pipeline: Err("id already exists")
        Pipeline->>Tracer: err("persist", msg)
        Pipeline-->>API: AsyncResult[Err]
    end
    
    Pipeline->>Steps: to_response(item)
    Steps-->>Pipeline: Ok(ItemRes)
    Pipeline->>Tracer: ok("response")
    
    Pipeline-->>API: AsyncResult[Ok(ItemRes)]
    API->>Tracer: render()
    Tracer->>Tracer: Log AA railway diagram
    API-->>Client: 200 OK + ItemRes
```

## 線路の分岐パターン

```mermaid
flowchart LR
    Start([Request]) --> V{validate}
    V -->|✔| T{transform}
    V -->|✘ id <= 0| VE[ValidationErr]
    T -->|✔| P{persist}
    T -->|✘ success_failure=false| TE[TransformErr]
    P -->|✔| R[Response]
    P -->|✘ ID exists/not found| PE[PersistErr]
    
    VE --> HTTP422[HTTP 422]
    TE --> HTTP422
    PE --> HTTP409[HTTP 409/404]
    
    R --> HTTP200[HTTP 200]
    
    classDef success fill:#e8f5e8,stroke:#4caf50
    classDef error fill:#ffebee,stroke:#f44336
    classDef step fill:#e1f5fe,stroke:#2196f3
    
    class V,T,P step
    class R,HTTP200 success
    class VE,TE,PE,HTTP422,HTTP409 error
```

## トレース出力例

```mermaid
gantt
    title Railway Execution Trace
    dateFormat X
    axisFormat %L
    
    section Success Path
    validate    :done, v1, 0, 2ms
    transform   :done, t1, after v1, 1ms
    persist     :done, p1, after t1, 5ms
    response    :done, r1, after p1, 1ms
    
    section Failure Path
    validate    :done, v2, 0, 2ms
    transform   :crit, t2, after v2, 1ms
```

## Result型の状態遷移

```mermaid
stateDiagram-v2
    [*] --> Ok : Success Value
    [*] --> Err : Error Value
    
    Ok --> Ok : map(f)
    Ok --> Ok : and_then(f) → Ok
    Ok --> Err : and_then(f) → Err
    
    Err --> Err : map(f)
    Err --> Err : and_then(f)
    Err --> Err : map_err(f)
    
    Ok --> Response : unwrap_or()
    Err --> Default : unwrap_or(default)
```

## パイプライン構造

```python
# pipelines.py - CREATE処理の例
def pipeline_create(req: CreateItemReq, session: AsyncSession, tr: RailTracer) -> AsyncResult[ItemRes, str]:
    tr.start()
    return (
        async_ok(req)
        .and_then(step_sync("validate",  validate_create,  lambda e: f"validation failed: {e.msg}", tr))
        .and_then(step_sync("transform", transform_create, lambda e: f"transform failed: {e.msg}", tr))
        .and_then(step_async("persist",  lambda new: persist_create(new, session), lambda e: f"persist failed: {e.msg}", tr))
        .and_then(step_sync("response",  to_response, lambda e: f"response convert failed: {e}", tr))
    )

# steps.py - ステップブリッジ関数
def step_sync(name: str, fn: Callable, errmap: Callable, tr: RailTracer):
    """同期関数をAsyncResultに変換"""
    def _inner(x) -> AsyncResult:
        r = fn(x)  # 同期実行
        if r.is_ok():
            tr.ok(name)
            return async_ok(r.value)
        else:
            msg = errmap(r.error)
            tr.err(name, msg)
            return async_err(msg)
    return _inner

def step_async(name: str, afn: Callable, errmap: Callable, tr: RailTracer):
    """非同期関数をAsyncResultに変換"""
    def _inner(x) -> AsyncResult:
        async def _coro():
            r = await afn(x)  # 非同期実行（await必要）
            if r.is_ok():
                tr.ok(name)
                return Ok(r.value)
            else:
                msg = errmap(r.error)
                tr.err(name, msg)
                return Err(msg)
        return AsyncResult(_coro())
    return _inner

# 各ステップの実装例
def validate_create(req: CreateItemReq) -> Result[CreateItemReq, ValidationErr]:
    """同期処理：メモリ内での値チェック"""
    if req.id <= 0:
        return Err(ValidationErr("id must be > 0"))
    return Ok(req)

def transform_create(req: CreateItemReq) -> Result[NewItem, TransformErr]:
    """同期処理：ビジネスルール適用"""
    if not req.success_failure:
        return Err(TransformErr("business rule failed: success_failure must be true"))
    return Ok(NewItem(id=req.id, success_failure=req.success_failure))

async def persist_create(new_item: NewItem, session: AsyncSession) -> Result[Item, PersistErr]:
    """非同期処理：データベースI/O操作"""
    try:
        exists = await session.get(Item, new_item.id)  # DB読み取り
        if exists:
            return Err(PersistErr("id already exists"))
        row = Item(id=new_item.id, success_failure=new_item.success_failure)
        session.add(row)
        await session.commit()  # DB書き込み
        await session.refresh(row)
        return Ok(row)
    except Exception as ex:
        await session.rollback()
        return Err(PersistErr(f"db error: {ex!r}"))
```

### なぜpersistだけstep_async？

| ステップ | 処理内容 | 理由 |
|---------|---------|------|
| validate | メモリ内での値チェック | I/O不要 → 同期処理 |
| transform | ビジネスルール適用 | I/O不要 → 同期処理 |
| **persist** | **データベースアクセス** | **I/O待機 → 非同期処理** |
| response | オブジェクト変換 | I/O不要 → 同期処理 |

データベース操作は`await session.get()`や`await session.commit()`でI/O待機が発生するため、非同期処理が必要です。

```mermaid
graph LR
    subgraph "AsyncResult Chain"
        A[async_ok] --> B[and_then: validate]
        B --> C[and_then: transform]
        C --> D[and_then: persist]
        D --> E[and_then: response]
    end
    
    subgraph "Step Functions"
        B -.-> B1[step_sync<br/>同期処理]
        C -.-> C1[step_sync<br/>同期処理]
        D -.-> D1[step_async<br/>非同期処理]
        E -.-> E1[step_sync<br/>同期処理]
    end
    
    subgraph "Tracer"
        B1 -.-> T1[ok/err]
        C1 -.-> T2[ok/err]
        D1 -.-> T3[ok/err]
        E1 -.-> T4[ok/err]
    end
    
    E --> F[Result]
    F -->|is_ok| G[HTTP 200]
    F -->|is_err| H[HTTP 4xx/5xx]
```
