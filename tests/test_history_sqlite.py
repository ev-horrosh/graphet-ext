"""SQLite history store tests (tmp_path, no network)."""

from pathlib import Path

import pytest

from graphet_ext.history.sqlite import SqliteHistoryStore


@pytest.fixture
def store(tmp_path: Path) -> SqliteHistoryStore:
    s = SqliteHistoryStore(tmp_path / "app.db")
    s.migrate()
    return s


def test_upsert_contact_and_recent(store: SqliteHistoryStore) -> None:
    cid = store.upsert_contact("A@B.com", name="Alice", company_name="Acme")
    assert cid > 0
    # same email normalizes
    assert store.upsert_contact("a@b.com") == cid

    i1 = store.insert_interaction(
        contact_id=cid,
        subject="Hours?",
        intent="hours",
        status="sent",
        final_reply="We open 8-5.",
        external_id="msg-1",
    )
    i2 = store.insert_interaction(
        contact_id=cid,
        subject="Price?",
        intent="pricing",
        status="drafted",
        draft_reply="About $95/hr.",
        external_id="msg-2",
    )
    assert i1 != i2

    recent = store.recent("a@b.com", limit=5)
    assert len(recent) == 2
    assert recent[0].subject == "Price?"  # newest first by created_at
    assert recent[0].interaction_id == i2

    blurb = store.format_for_prompt("a@b.com")
    assert "Prior interactions:" in blurb
    assert "pricing" in blurb or "Price" in blurb


def test_format_empty(store: SqliteHistoryStore) -> None:
    assert store.format_for_prompt("nobody@x.com") == "No prior interactions on file."


def test_update_and_run_id(store: SqliteHistoryStore) -> None:
    cid = store.upsert_contact("x@y.com")
    iid = store.insert_interaction(contact_id=cid, status="received", subject="Hi")
    store.update_interaction(iid, status="waiting_approval", draft_reply="Draft")
    store.set_run_id(iid, "run_20260101_000000")
    items = store.recent("x@y.com")
    assert items[0].status == "waiting_approval"
    assert items[0].run_id == "run_20260101_000000"
    assert items[0].draft_reply == "Draft"


def test_external_id_idempotency(store: SqliteHistoryStore) -> None:
    cid = store.upsert_contact("z@z.com")
    store.insert_interaction(
        contact_id=cid, status="received", external_id="unique-msg"
    )
    assert store.get_by_external_id("unique-msg") is not None
    assert store.get_by_external_id("missing") is None
    with pytest.raises(Exception):
        store.insert_interaction(
            contact_id=cid, status="received", external_id="unique-msg"
        )


def test_list_by_status(store: SqliteHistoryStore) -> None:
    cid = store.upsert_contact("w@w.com")
    store.insert_interaction(contact_id=cid, status="waiting_approval", subject="A")
    store.insert_interaction(contact_id=cid, status="sent", subject="B")
    waiting = store.list_by_status("waiting_approval")
    assert len(waiting) == 1
    assert waiting[0].subject == "A"


def test_unknown_field_rejected(store: SqliteHistoryStore) -> None:
    cid = store.upsert_contact("u@u.com")
    with pytest.raises(ValueError, match="Unknown"):
        store.insert_interaction(contact_id=cid, status="received", bogon=1)


def test_get_or_create_inbound_idempotent(store: SqliteHistoryStore) -> None:
    iid1, created1 = store.get_or_create_inbound(
        email="In@Acme.com",
        external_id="msg-abc",
        subject="Hello",
        body_snippet="Need a quote",
        name="Alex",
        company_name="Acme",
        workflow="email_triage",
    )
    assert created1 is True
    assert iid1 > 0

    iid2, created2 = store.get_or_create_inbound(
        email="in@acme.com",
        external_id="msg-abc",
        subject="Hello again",
    )
    assert created2 is False
    assert iid2 == iid1

    item = store.get_interaction(iid1)
    assert item is not None
    assert item.subject == "Hello"
    assert item.external_id == "msg-abc"
    assert item.status == "received"

    # Different external_id → new row
    iid3, created3 = store.get_or_create_inbound(
        email="in@acme.com",
        external_id="msg-xyz",
        subject="Other",
    )
    assert created3 is True
    assert iid3 != iid1


def test_get_or_create_inbound_requires_external_id(store: SqliteHistoryStore) -> None:
    with pytest.raises(ValueError, match="external_id"):
        store.get_or_create_inbound(email="a@b.com", external_id="  ")


def test_get_or_create_inbound_integrity_race(store: SqliteHistoryStore) -> None:
    """If unique index fires, re-fetch existing id (created=False)."""
    cid = store.upsert_contact("race@x.com")
    store.insert_interaction(
        contact_id=cid, status="received", external_id="race-msg"
    )
    iid, created = store.get_or_create_inbound(
        email="race@x.com",
        external_id="race-msg",
        subject="dup path",
    )
    assert created is False
    assert iid == store.get_by_external_id("race-msg")


def test_get_by_run_id_roundtrip(store: SqliteHistoryStore) -> None:
    cid = store.upsert_contact("r@r.com")
    iid = store.insert_interaction(contact_id=cid, status="received", subject="R")
    store.set_run_id(iid, "run_20260715_120000")
    found = store.get_by_run_id("run_20260715_120000")
    assert found is not None
    assert found.interaction_id == iid
    assert found.run_id == "run_20260715_120000"
    assert store.get_by_run_id("missing") is None
    assert store.get_interaction(999999) is None
