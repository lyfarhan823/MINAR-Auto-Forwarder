"""Shared test helpers and in-memory MongoDB collection fakes."""

from __future__ import annotations

import copy
from typing import Any, Optional

from pymongo import ReturnDocument


class _FakeInsertResult:
    def __init__(self, inserted_id: Any) -> None:
        self.inserted_id = inserted_id


class _FakeUpdateResult:
    def __init__(self, matched: int, modified: int) -> None:
        self.matched_count = matched
        self.modified_count = modified


class _FakeDeleteResult:
    def __init__(self, deleted: int) -> None:
        self.deleted_count = deleted


class _FakeAsyncCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = list(docs)

    def sort(self, key_or_list: Any, direction: int = 1) -> "_FakeAsyncCursor":
        if isinstance(key_or_list, list):
            for k, d in reversed(key_or_list):
                self._docs.sort(key=lambda x: str(x.get(k, "")), reverse=(d < 0))
        else:
            self._docs.sort(
                key=lambda x: (x.get(key_or_list) is None, x.get(key_or_list)),
                reverse=(direction < 0),
            )
        return self

    def limit(self, n: int) -> "_FakeAsyncCursor":
        self._docs = self._docs[:n]
        return self

    def __aiter__(self):
        self._iter = iter(self._docs)
        return self

    async def __anext__(self):
        try:
            return copy.deepcopy(next(self._iter))
        except StopIteration:
            raise StopAsyncIteration


def _get_nested(doc: dict[str, Any], key: str) -> Any:
    cur: Any = doc
    for part in key.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


def _set_nested(doc: dict[str, Any], key: str, value: Any) -> None:
    parts = key.split(".")
    cur = doc
    for part in parts[:-1]:
        if part not in cur or not isinstance(cur[part], dict):
            cur[part] = {}
        cur = cur[part]
    cur[parts[-1]] = value


def _matches(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    for k, v in query.items():
        if k == "$or":
            if not any(_matches(doc, sub) for sub in v):
                return False
            continue
        actual = _get_nested(doc, k)
        if isinstance(v, dict):
            for op, operand in v.items():
                if op == "$ne" and actual == operand:
                    return False
                if op == "$in" and actual not in operand:
                    return False
                if op == "$nin" and actual in operand:
                    return False
                if op == "$gte" and (actual is None or actual < operand):
                    return False
                if op == "$lte" and (actual is None or actual > operand):
                    return False
                if op == "$regex":
                    import re

                    target = actual if isinstance(actual, list) else [str(actual or "")]
                    flags = re.IGNORECASE if "i" in str(v.get("$options", "")) else 0
                    if not any(re.search(operand, str(t), flags) for t in target):
                        return False
        else:
            if actual != v:
                return False
    return True


def _apply_update(doc: dict[str, Any], update: dict[str, Any], is_insert: bool = False) -> None:
    for k, v in (update.get("$set") or {}).items():
        _set_nested(doc, k, copy.deepcopy(v))
    if is_insert:
        for k, v in (update.get("$setOnInsert") or {}).items():
            if k not in doc:
                _set_nested(doc, k, copy.deepcopy(v))
    for k, v in (update.get("$inc") or {}).items():
        cur = _get_nested(doc, k) or 0
        _set_nested(doc, k, cur + v)
    for k, v in (update.get("$addToSet") or {}).items():
        cur = list(_get_nested(doc, k) or [])
        if v not in cur:
            cur.append(copy.deepcopy(v))
        _set_nested(doc, k, cur)


class FakeCollection:
    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []
        self._seq = 1

    async def insert_one(self, doc: dict[str, Any]) -> _FakeInsertResult:
        copy_doc = copy.deepcopy(doc)
        if "_id" not in copy_doc:
            copy_doc["_id"] = f"id_{self._seq}"
            self._seq += 1
        self.docs.append(copy_doc)
        return _FakeInsertResult(copy_doc["_id"])

    async def find_one(self, query: dict[str, Any], sort: Any = None) -> Optional[dict[str, Any]]:
        matches = [d for d in self.docs if _matches(d, query)]
        if sort and matches:
            for k, d in reversed(sort):
                matches.sort(key=lambda x: (x.get(k) is None, x.get(k)), reverse=(d < 0))
        return copy.deepcopy(matches[0]) if matches else None

    def find(self, query: dict[str, Any]) -> _FakeAsyncCursor:
        matches = [d for d in self.docs if _matches(d, query)]
        return _FakeAsyncCursor(matches)

    async def update_one(
        self, query: dict[str, Any], update: dict[str, Any], upsert: bool = False
    ) -> _FakeUpdateResult:
        for doc in self.docs:
            if _matches(doc, query):
                _apply_update(doc, update, is_insert=False)
                return _FakeUpdateResult(1, 1)
        if upsert:
            new_doc = {k: v for k, v in query.items() if not isinstance(v, dict)}
            new_doc.setdefault("_id", f"id_{self._seq}")
            self._seq += 1
            _apply_update(new_doc, update, is_insert=True)
            self.docs.append(new_doc)
            return _FakeUpdateResult(0, 1)
        return _FakeUpdateResult(0, 0)

    async def update_many(self, query: dict[str, Any], update: dict[str, Any]) -> _FakeUpdateResult:
        count = 0
        for doc in self.docs:
            if _matches(doc, query):
                _apply_update(doc, update, is_insert=False)
                count += 1
        return _FakeUpdateResult(count, count)

    async def find_one_and_update(
        self,
        query: dict[str, Any],
        update: dict[str, Any],
        sort: Any = None,
        return_document: Any = ReturnDocument.BEFORE,
    ) -> Optional[dict[str, Any]]:
        matches = [d for d in self.docs if _matches(d, query)]
        if not matches:
            return None
        if sort:
            for k, d in reversed(sort):
                matches.sort(key=lambda x: (x.get(k) is None, x.get(k)), reverse=(d < 0))
        target = matches[0]
        before = copy.deepcopy(target)
        _apply_update(target, update, is_insert=False)
        return copy.deepcopy(target) if return_document == ReturnDocument.AFTER else before

    async def delete_one(self, query: dict[str, Any]) -> _FakeDeleteResult:
        for i, doc in enumerate(self.docs):
            if _matches(doc, query):
                self.docs.pop(i)
                return _FakeDeleteResult(1)
        return _FakeDeleteResult(0)

    async def delete_many(self, query: dict[str, Any]) -> _FakeDeleteResult:
        before = len(self.docs)
        self.docs = [d for d in self.docs if not _matches(d, query)]
        return _FakeDeleteResult(before - len(self.docs))

    async def count_documents(self, query: dict[str, Any]) -> int:
        return sum(1 for d in self.docs if _matches(d, query))


class FakeDatabase:
    def __init__(self) -> None:
        self._cols: dict[str, FakeCollection] = {}

    def __getitem__(self, name: str) -> FakeCollection:
        if name not in self._cols:
            self._cols[name] = FakeCollection()
        return self._cols[name]
