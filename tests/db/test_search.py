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
