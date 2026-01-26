# 🚄 FastAPI × 鉄道指向プログラミング（ROP）デモ

このリポジトリは、**Railway Oriented Programming（鉄道指向プログラミング）** の概念を  
Python / FastAPI 上で実装したサンプルです。  
データ登録・更新・削除などの API 処理を「線路（成功経路）」と「副線（失敗経路）」に分け、  
各ステップの成功・失敗を **AA形式の線路図** としてログ出力します。  
さらに、実行履歴は `/traces` API で Swagger UI からも確認できます。

---

## 🌐 機能概要

| 機能 | 内容 |
|------|------|
| **🎨 ビジュアライゼーション** | **Jinja2 + HTMXによるインタラクティブUI** |
| GET `/` | **リアルタイムダッシュボード（画面上からAPI実行可能）** |
| POST `/items` | 新規登録（ID重複や業務ルールチェック含む） |
| PUT `/items/{id}` | 既存データの更新（業務ルール制約） |
| DELETE `/items/{id}` | データ削除（存在しない場合は404） |
| GET `/items` | 登録済みデータの一覧 |
| GET `/items/{id}` | ID指定での単一取得 |
| GET `/traces` | 実行トレース一覧（最新200件、Swaggerから閲覧可） |
| GET `/traces/{rid}` | 特定リクエストの詳細トレース |

---

## ⚙️ 動作環境

- Python 3.12 以上  
- FastAPI 0.119 以上  
- SQLAlchemy 2.0 以上  
- SQLite + aiosqlite  
- Uvicorn（開発サーバ）  

---

## 🧱 構成

```
app.py                  # エントリーポイント
src/
├── __init__.py
├── main.py            # FastAPIアプリケーション
├── result.py          # Result型・AsyncResult型
├── schemas.py         # 入出力スキーマ・エラー型
├── models.py          # SQLAlchemyモデル・DB設定
├── tracer.py          # 線路トレーサー・ログ出力
├── steps.py           # ステップ関数（validate/transform/persist）
└── pipelines.py       # パイプライン（線路の結合）
templates/              # Jinja2テンプレート
├── index.html         # メインダッシュボード
└── traces_list.html   # トレース一覧（HTMXパーシャル）
static/                 # 静的ファイル（現在未使用）
```

---

## 🚀 起動方法

```bash
# 仮想環境作成 & 依存インストール
uv sync

# 有効化（Linux/Mac）
. .venv/bin/activate
# Windows
.venv\Scripts\activate

# 開発サーバ起動
uvicorn app:app --reload
```

起動後、以下のURLにアクセス：

### 🎨 ビジュアライゼーション画面（推奨）

```
http://127.0.0.1:8000/
```

**機能:**
- 📊 リアルタイムトレース表示（3秒ごとに自動更新）
- 🚀 画面上からAPI実行（POST/PUT/DELETE）
- ✓/✗ 成功・失敗条件の明示
- 🎯 各ステップの線路ビジュアライゼーション
- 💡 Railway Oriented Programming の概念説明

### 📝 Swagger UI（API仕様確認）

```
http://127.0.0.1:8000/docs
```

---

## 📝 入力データ仕様

このサンプルでは、シンプルな入力値で鉄道指向プログラミングの概念を理解しやすくしています。

### 入力フィールド

| フィールド | 型 | 説明 |
|-----------|---|------|
| `id` | int | アイテムID（正の整数のみ有効、重複不可） |
| `success_failure` | bool | 業務ルールフラグ（trueのみ成功扱い。あくまでサンプル） |

### 入力例

```json
{
  "id": 1,
  "success_failure": true
}
```

### バリデーション・変換ルール

- **ID**: 1以上の正の整数（0以下は失敗）
- **業務ルール**: `success_failure`がtrueの場合のみ成功（falseは業務ルール違反で失敗）

---

## 🎨 ビジュアライゼーション画面の使い方

### 画面構成

1. **概要パネル**
   - Railway Oriented Programming の基本概念
   - 処理フロー（validate → transform → persist → response）
   - トレース機能の説明

2. **API実行パネル**
   - **POST（新規作成）**: IDとsuccess_failureを指定して新規作成
   - **PUT（更新）**: 既存アイテムのsuccess_failureを更新
   - **DELETE（削除）**: 指定IDのアイテムを削除
   - 各フォームに成功・失敗条件を明記

3. **トレース表示パネル**
   - リアルタイムで実行トレースを表示（3秒ごとに自動更新）
   - 各ステップの成功(✓)/失敗(✗)を視覚化
   - エラーメッセージの詳細表示

### 使用例

#### ステップ1: 成功パターンを試す
1. POST フォームで `ID: 1`, `success_failure: true` を入力して実行
2. 下部のトレースに以下のような線路図が表示される：
   ```
   validate ── transform ── persist ── response
      ✔    ──    ✔    ──    ✔    ──    ✔
   ```
3. 緑色の SUCCESS バッジが表示される

#### ステップ2: ビジネスルール失敗を試す
1. POST フォームで `ID: 2`, `success_failure: false` を入力して実行
2. トレースに以下のような線路図が表示される：
   ```
   validate ── transform
      ✔    ──    ✗
   ```
3. 赤色の FAIL バッジと「business rule failed」のエラーメッセージが表示される

#### ステップ3: ID重複エラーを試す
1. POST フォームで `ID: 1`, `success_failure: true` を再度実行
2. トレースに persist ステップでの失敗が表示される
3. エラーメッセージ「id already exists」が表示される

---

## 🧪 動作確認例（curl コマンド）

### ✅ POST 成功

```bash
curl -sS -X POST localhost:8000/items \
  -H "content-type: application/json" \
  -d '{"id":1,"success_failure":true}'
```

結果:

```json
{"id":1,"success_failure":true}
```

ログ:

```
[e92a3af1] 🚦 START POST /items
[e92a3af1]  ┌─ validate ── transform ── persist ── response
[e92a3af1]  ├─ ✔ ── ✔ ── ✔ ── ✔
[e92a3af1]  └─ [SUCCESS] (8.3ms)
```

---

### ❌ POST 失敗（success_failureがfalse）

```bash
curl -sS -X POST localhost:8000/items \
  -H "content-type: application/json" \
  -d '{"id":2,"success_failure":false}'
```

結果:

```json
{"detail":"transform failed: business rule failed: success_failure must be true"}
```

ログ:

```
[7d12b1f4] 🚦 START POST /items
[7d12b1f4]  ┌─ validate ── transform
[7d12b1f4]  ├─ ✔ ── ✘ transform failed: business rule failed: success_failure must be true
[7d12b1f4]  └─ [FAIL] (5.1ms)
```

---

### ❌ DELETE 404（存在しないID）

```bash
curl -sS -X DELETE localhost:8000/items/999
```

結果:

```json
{"detail":"persist failed: not found"}
```

ログ:

```
[bc5f772b] 🚦 START DELETE /items/999
[bc5f772b]  ┌─ validate_id ── delete
[bc5f772b]  ├─ ✔ ── ✘ persist failed: not found
[bc5f772b]  └─ [FAIL] (3.7ms)
```

---

## 🚦 レール載り替わり条件

### バリデーション失敗
- **ID検証**: `id <= 0`

### 変換（Transform）失敗  
- **業務ルール**: `success_failure = false`

### 永続化（Persist）失敗
- **重複エラー**: ID既存（作成時）
- **存在しないID**: 更新・削除対象が見つからない
- **DB例外**: SQLエラー、接続エラー等

---

## 🧩 /traces API

### 一覧取得

```bash
curl -sS localhost:8000/traces | jq '.[0]'
```

### 絞り込み

```bash
curl -sS "localhost:8000/traces?route=POST /items&limit=10"
```

### 個別取得

```bash
curl -sS localhost:8000/traces/<rid> | jq
```

Swagger UI では `/traces` および `/traces/{rid}` から直接閲覧可能。
各トレースには以下が含まれます：

| フィールド         | 説明                        |
| ------------- | ------------------------- |
| `rid`         | トレースID                    |
| `route`       | API名                      |
| `steps`       | ステップごとの結果 (`ok` or `err`) |
| `status`      | SUCCESS / FAIL            |
| `duration_ms` | 所要時間                      |
| `started_at`  | 実行開始時刻（epoch）             |

---

## 🧠 鉄道指向プログラミングとは

> 処理を「成功線」と「失敗線」に分け、線路を連結させることで
> 成功時の流れを直感的にし、例外を副線に逃がすスタイル。

Pythonでは `Result` / `AsyncResult` によって、
`map`（変換）・`and_then`（連結）・`map_err`（失敗変換）を
パイプライン的に組み合わせることで、
「例外を使わない関数的エラーハンドリング」を実現しています。

**詳細説明**: [Railway Oriented Programming詳細資料](docs/railway_oriented_programming.md)  
**動作フロー図**: [Railway Flow図](docs/railway_flow.md)

---

## 📊 アーキテクチャ構成図

```
           ┌─────────────┐
Request →  │ validate()  │───✔───┐
            └─────────────┘       │
           ┌─────────────┐        │
           │ transform() │───✔───┐│
           └─────────────┘       ││
           ┌─────────────┐       ││
           │ persist()   │───✔───┘│
           └─────────────┘        │
           ┌─────────────┐        │
           │ response()  │───✔────┘
           └─────────────┘
                   ↓
              Result / Err
```

---

## 🪄 トレースの保存仕様

* `TRACES`: 最新200件のリクエスト履歴を保持（メモリリングバッファ）
* FastAPI `/traces` から確認可能
* ワーカーごとに独立（Uvicornマルチワーカー時は共有されない）
* 永続化が必要な場合は SQLite などに置き換え可能

---

## 🧰 今後の拡張例

* ページング付き検索線（`GET /items?offset&limit`）
* 外部API呼び出しを含む複線構成（リトライ・フォールバック）
* Result型を汎用ライブラリ化（例：`rop.py` モジュール）
* /traces をWebSocket化してリアルタイム更新

---

## 👩‍💻 作者メモ

このプロジェクトは、**FastAPIでの業務フローを「線路思考」で設計する練習用**です。
「成功は線路を進み、失敗は副線に逸れる」という概念を明示化することで、
例外乱発やif地獄を回避し、**読みやすく・テストしやすい**コードを目指しています。

---

## 🪄 サンプル出力

```
[7a4c2b11] 🚦 START PUT /items/2
[7a4c2b11]  ┌─ validate_id ── exists ── validate ── transform ── persist ── response
[7a4c2b11]  ├─ ✔ ── ✔ ── ✔ ── ✔ ── ✔ ── ✔
[7a4c2b11]  └─ [SUCCESS] (11.9ms)
```

---

## 📜 ライセンス

MIT License
