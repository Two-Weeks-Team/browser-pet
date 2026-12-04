"""Durable indexing from encrypted page records with one local model worker."""

from __future__ import annotations

import asyncio
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from .embeddings import LocalEmbedder
from .memory import MemoryHit, MemoryStore


class MeaningUnavailable(RuntimeError):
    pass


class MeaningIndexing(RuntimeError):
    pass


class MeaningIndex:
    def __init__(self, store: MemoryStore, model_path: Path) -> None:
        self._store = store
        self._model_path = model_path
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="memex-embedding")
        self._read_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="memex-search")
        self._pending = asyncio.Event()
        self._pending.set()
        self._model: LocalEmbedder | None = None
        self._failed = False
        self._closed = False

    def wake(self) -> None:
        self._pending.set()

    def _encoder(self) -> LocalEmbedder:
        if self._model is None:
            self._model = LocalEmbedder(self._model_path)
        return self._model

    def _document(self, title: str, body: str) -> list[float]:
        return self._encoder().document(title, body)

    def _query(self, text: str) -> list[float]:
        return self._encoder().query(text)

    def _image(self, thumbnail: bytes) -> list[float]:
        return self._encoder().image(thumbnail)

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            await self._pending.wait()
            self._pending.clear()
            if not (self._model_path / "model.safetensors").is_file():
                continue
            try:
                if self._store.pending_embedding_count():
                    await loop.run_in_executor(self._executor, self._encoder)
                while page := self._store.next_embedding():
                    try:
                        vector = await loop.run_in_executor(self._executor, self._document, page.title, page.body)
                    except Exception as error:
                        self._store.fail_embedding(page)
                        print(f"core: page embedding failed: {type(error).__name__}", file=sys.stderr)
                    else:
                        self._store.write_embedding(page, vector)
                while image := self._store.next_image():
                    try:
                        vector = await loop.run_in_executor(self._executor, self._image, image.thumbnail)
                    except Exception as error:
                        self._store.fail_image_embedding(image)
                        print(f"core: image embedding failed: {type(error).__name__}", file=sys.stderr)
                    else:
                        self._store.write_image_embedding(image, vector)
                self._failed = False
            except Exception as error:
                self._failed = True
                print(f"core: local indexing unavailable: {type(error).__name__}", file=sys.stderr)

    async def search(self, query: str, *, images: bool = False) -> list[MemoryHit]:
        loop = asyncio.get_running_loop()
        try:
            vector = await loop.run_in_executor(self._executor, self._query, query)
        except Exception as error:
            raise MeaningUnavailable from error
        if self._closed:
            raise MeaningUnavailable
        pending = self._store.next_image() if images else self._store.next_embedding()
        if pending is not None:
            self.wake()
            if self._failed:
                raise MeaningUnavailable
            raise MeaningIndexing
        hits = await loop.run_in_executor(self._read_executor, self._store.read_search, vector, images)
        if self._closed:
            raise MeaningUnavailable
        return self._store.keep_current_hits(hits)

    async def related(self, key: str, since: datetime) -> tuple[int, list[MemoryHit]] | None:
        if not self._store.has_vector_for(key):
            return None
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(self._read_executor, self._store.read_related, key, since)
        if self._closed or result is None:
            return None
        identifier, hits = result
        current = self._store.keep_current_hits(hits)
        return (identifier, current) if current and self._store.contains_pages((identifier,)) else None

    def close(self) -> None:
        self._closed = True
        self._executor.shutdown(wait=False, cancel_futures=True)
        self._read_executor.shutdown(wait=False, cancel_futures=True)
