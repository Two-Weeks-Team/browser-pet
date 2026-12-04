import asyncio
from pathlib import Path
from threading import Event

from memex_in_browser import meaning
from memex_in_browser.memory import MemoryStore


class FixtureEncoder:
    def __init__(self, model_path: Path) -> None:
        pass

    def document(self, title: str, body: str) -> list[float]:
        if title == "broken":
            raise ValueError("synthetic encoder fault")
        return self.query(title)

    def query(self, text: str) -> list[float]:
        return [1.0] + [0.0] * 255


async def test_one_failing_embedding_does_not_stop_later_records(tmp_path, monkeypatch):
    (tmp_path / "model.safetensors").touch()
    monkeypatch.setattr(meaning, "LocalEmbedder", FixtureEncoder)
    store = MemoryStore(tmp_path / "memory.sqlite3", b"s" * 32)
    store.save_page("https://fixture.test/broken", "broken", "fixture", "a")
    good = store.save_page("https://fixture.test/good", "good", "fixture", "a")
    index = meaning.MeaningIndex(store, tmp_path)
    task = asyncio.create_task(index.run())
    try:
        async with asyncio.timeout(3):
            while store.pending_embedding_count():
                await asyncio.sleep(0.01)
        assert store.failed_embedding_count() == 1
        assert [hit.id for hit in await index.search("good")] == [good]
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        index.close()
        store.close()


async def test_search_read_does_not_block_loop_or_return_concurrently_deleted_page(tmp_path, monkeypatch):
    monkeypatch.setattr(meaning, "LocalEmbedder", FixtureEncoder)
    store = MemoryStore(tmp_path / "memory.sqlite3", b"s" * 32)
    url = "https://fixture.test/good"
    page = store.save_page(url, "good", "fixture", "a")
    pending = store.next_embedding()
    assert pending is not None
    store.write_embedding(pending, FixtureEncoder(tmp_path).query("good"))
    read_finished, allow_return = Event(), Event()
    read_search = store.read_search

    def delayed_read(vector, images):
        hits = read_search(vector, images)
        read_finished.set()
        assert allow_return.wait(3)
        return hits

    monkeypatch.setattr(store, "read_search", delayed_read)
    index = meaning.MeaningIndex(store, tmp_path)
    task = asyncio.create_task(index.search("good"))
    try:
        assert await asyncio.to_thread(read_finished.wait, 3)
        assert store.delete_page(page, url=url)
        allow_return.set()
        assert await task == []
    finally:
        allow_return.set()
        index.close()
        store.close()
