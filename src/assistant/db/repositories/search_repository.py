from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class SearchRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_index(self) -> None:
        await self.session.execute(text("""
                CREATE VIRTUAL TABLE IF NOT EXISTS assistant_fts
                USING fts5(
                    record_type UNINDEXED,
                    record_id UNINDEXED,
                    title,
                    content
                )
            """))

    async def index_record(
        self,
        record_type: str,
        record_id: str,
        title: str,
        content: str,
    ) -> None:
        await self.remove_record(record_type, record_id)

        await self.session.execute(
            text("""
                INSERT INTO assistant_fts
                    (record_type, record_id, title, content)
                VALUES
                    (:record_type, :record_id, :title, :content)
            """),
            {
                "record_type": record_type,
                "record_id": record_id,
                "title": title,
                "content": content,
            },
        )

    async def remove_record(
        self,
        record_type: str,
        record_id: str,
    ) -> None:
        await self.session.execute(
            text("""
                DELETE FROM assistant_fts
                WHERE record_type = :record_type
                  AND record_id = :record_id
            """),
            {
                "record_type": record_type,
                "record_id": record_id,
            },
        )

    async def search(self, query: str, limit: int = 20) -> list[dict]:
        result = await self.session.execute(
            text("""
                SELECT
                    record_type,
                    record_id,
                    title,
                    snippet(assistant_fts, 3, '[', ']', '...', 12) AS excerpt
                FROM assistant_fts
                WHERE assistant_fts MATCH :query
                ORDER BY rank
                LIMIT :limit
            """),
            {"query": query, "limit": limit},
        )

        return [dict(row._mapping) for row in result.fetchall()]
