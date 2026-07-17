"""Thread / contact conversation packing."""

from __future__ import annotations

from pathlib import Path

import pytest

from graphet_ext.context.thread import pack_contact_thread
from graphet_ext.history.sqlite import SqliteHistoryStore


@pytest.fixture
def store(tmp_path: Path) -> SqliteHistoryStore:
    s = SqliteHistoryStore(tmp_path / "h.db")
    s.migrate()
    return s


def test_pack_by_email(store: SqliteHistoryStore) -> None:
    cid = store.upsert_contact("a@b.com")
    store.insert_interaction(
        contact_id=cid, status="received", subject="First", body_snippet="A",
        external_id="e1",
    )
    store.insert_interaction(
        contact_id=cid, status="sent", subject="Second", final_reply="B",
        external_id="e2",
    )
    text = pack_contact_thread(store, email="a@b.com", limit=10)
    assert "Conversation" in text
    assert "First" in text and "Second" in text
    # oldest first: First before Second
    assert text.index("First") < text.index("Second")


def test_pack_by_thread(store: SqliteHistoryStore) -> None:
    cid = store.upsert_contact("t@t.com")
    store.insert_interaction(
        contact_id=cid, status="received", subject="T1", thread_id="thr-9",
        external_id="t1",
    )
    store.insert_interaction(
        contact_id=cid, status="drafted", subject="T2", thread_id="thr-9",
        external_id="t2", draft_reply="draft",
    )
    store.insert_interaction(
        contact_id=cid, status="received", subject="Other", thread_id="other",
        external_id="t3",
    )
    text = pack_contact_thread(store, thread_id="thr-9")
    assert "T1" in text and "T2" in text
    assert "Other" not in text


def test_pack_truncation(store: SqliteHistoryStore) -> None:
    cid = store.upsert_contact("z@z.com")
    for i in range(20):
        store.insert_interaction(
            contact_id=cid,
            status="received",
            subject=f"Subject line number {i} " + ("x" * 40),
            external_id=f"z{i}",
            body_snippet="y" * 80,
        )
    text = pack_contact_thread(store, email="z@z.com", limit=20, max_chars=200)
    assert len(text) <= 200
    assert "truncated" in text
