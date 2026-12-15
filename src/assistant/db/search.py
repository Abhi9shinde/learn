from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def create_search_index(session: AsyncSession) -> None:
    await session.execute(text("""
        CREATE VIRTUAL TABLE IF NOT EXISTS assistant_fts USING fts5(
            record_type UNINDEXED,
            record_id UNINDEXED,
            title,
            content
        )
    """))
    await session.commit()


async def index_record(
    session: AsyncSession,
    record_type: str,
    record_id: str,
    title: str,
    content: str,
) -> None:
    await session.execute(
        text("""
            DELETE FROM assistant_fts
            WHERE record_type = :type AND record_id = :id
        """),
        {"type": record_type, "id": record_id},
    )

    await session.execute(
        text("""
            INSERT INTO assistant_fts(record_type, record_id, title, content)
            VALUES (:type, :id, :title, :content)
        """),
        {
            "type": record_type,
            "id": record_id,
            "title": title,
            "content": content,
        },
    )


async def search(
    session: AsyncSession,
    query: str,
    limit: int = 20,
) -> list[dict]:
    result = await session.execute(
        text("""
            SELECT record_type, record_id, title,
                   snippet(assistant_fts, 3, '[', ']', '...', 12) AS excerpt
            FROM assistant_fts
            WHERE assistant_fts MATCH :query
            ORDER BY rank
            LIMIT :limit
        """),
        {"query": query, "limit": limit},
    )
    return [dict(row._mapping) for row in result]
