import pytest

from assistant.db.search import create_search_index, index_record, search


@pytest.mark.asyncio
async def test_fts_search(session):
    await create_search_index(session)

    await index_record(
        session,
        "note",
        "n1",
        "Python notes",
        "SQLite full text search is useful",
    )
    await session.commit()

    results = await search(session, "SQLite")

    assert len(results) == 1
    assert results[0]["record_id"] == "n1"


import pytest

from assistant.db.repositories.search_repository import SearchRepository
from assistant.db.search import create_search_index, index_record, search


@pytest.mark.asyncio
async def test_fts_search(session):
    await create_search_index(session)

    await index_record(
        session,
        "note",
        "n1",
        "Python notes",
        "SQLite full text search is useful",
    )
    await session.commit()

    results = await search(session, "SQLite")

    assert len(results) == 1
    assert results[0]["record_id"] == "n1"


@pytest.mark.asyncio
async def test_search_repository_across_notes_tasks_and_messages(session):
    repo = SearchRepository(session)
    await repo.create_index()

    await repo.index_record(
        "note", "n1", "Sprint Planning", "Review quarterly roadmap goals"
    )
    await repo.index_record(
        "task", "t1", "Finish roadmap deck", "Prepare slides for Friday"
    )
    await repo.index_record(
        "message", "101", "Conversation message", "Can you share the roadmap link?"
    )
    await session.commit()

    results = await repo.search("roadmap")

    assert len(results) == 3
    matched = {(row["record_type"], row["record_id"]) for row in results}
    assert matched == {
        ("note", "n1"),
        ("task", "t1"),
        ("message", "101"),
    }


@pytest.mark.asyncio
async def test_search_repository_update_and_delete_sync(session):
    repo = SearchRepository(session)
    await repo.create_index()

    # Initial index
    await repo.index_record("task", "t2", "Draft proposal", "Initial draft for client")
    await session.commit()
    assert len(await repo.search("Initial")) == 1

    # Update synchronization: re-indexing replaces old terms
    await repo.index_record(
        "task", "t2", "Final proposal", "Approved version for client"
    )
    await session.commit()

    assert await repo.search("Initial") == []
    updated = await repo.search("Approved")
    assert len(updated) == 1
    assert updated[0]["record_id"] == "t2"

    # Delete synchronization: removing deletes from FTS index
    await repo.remove_record("task", "t2")
    await session.commit()

    assert await repo.search("Approved") == []
