from dataclasses import dataclass
from typing import Optional
from pydantic import BaseModel

# === 入出力スキーマ ===
class CreateItemReq(BaseModel):
    id: int
    success_failure: bool

class UpdateItemReq(BaseModel):
    id: Optional[int] = None
    success_failure: Optional[bool] = None

class ItemRes(BaseModel):
    id: int
    success_failure: bool

# === エラー型 ===
@dataclass(frozen=True)
class ValidationErr: 
    msg: str

@dataclass(frozen=True)
class TransformErr: 
    msg: str

@dataclass(frozen=True)
class PersistErr: 
    msg: str

# === ドメインオブジェクト ===
@dataclass(frozen=True)
class NewItem: 
    id: int
    success_failure: bool

@dataclass(frozen=True)
class UpdatePlan:
    id: int
    new_success_failure: Optional[bool]
