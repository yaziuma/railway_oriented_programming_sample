from __future__ import annotations
from typing import Callable, Generic, TypeVar, Union, Awaitable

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
