from __future__ import annotations

from pathlib import Path

from gflow_cli.data.store import DataStore
from gflow_cli.worker.queue import QueueRepository


def _repository(db_path: Path) -> tuple[DataStore, QueueRepository]:
    store = DataStore.open(db_path)
    store.conn.execute(
        "INSERT INTO profiles(name, profile_dir, first_seen_at) VALUES (?, ?, ?)",
        ("default", "/profiles/default", "2026-07-14T00:00:00Z"),
    )
    store.conn.commit()
    return store, QueueRepository(store)


def test_queue_list_count_and_cancel(tmp_path: Path) -> None:
    store, repo = _repository(tmp_path / "queue.db")
    try:
        repo.enqueue_task("old", "default", "t2i", {"prompt": "old"})
        repo.enqueue_task("new", "default", "t2v", {"prompt": "new"})

        assert repo.count_tasks() == 2
        assert repo.count_tasks(status="pending") == 2
        assert [task.task_id for task in repo.list_tasks(limit=10, offset=0)] == ["new", "old"]

        assert repo.cancel_pending_task("old") is True
        cancelled = repo.get_task("old")
        assert cancelled is not None
        assert cancelled.status == "failed"
        assert cancelled.error is not None
        assert cancelled.error["type"].endswith("/cancelled")
        assert repo.cancel_pending_task("old") is False
    finally:
        store.close()
