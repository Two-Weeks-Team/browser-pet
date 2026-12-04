"""Durable indexing from encrypted page records with one local model worker."""

from __future__ import annotations

import asyncio
import sys
from concurrent.futures import ThreadPoolExecutor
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
                while page := self._store.next_embedding():
                    vector = await loop.run_in_executor(self._executor, self._document, page.title, page.body)
                    self._store.write_embedding(page, vector)
                while image := self._store.next_image():
                    vector = await loop.run_in_executor(self._executor, self._image, image.thumbnail)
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
        if images:
            return list(self._store.search_images(vector))
        return self._store.search_meaning(vector)

    def close(self) -> None:
        self._closed = True
        self._executor.shutdown(wait=False, cancel_futures=True)
