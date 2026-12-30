from pgvector.psycopg import register_vector_async
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool


async def _configure_connection(conn: AsyncConnection) -> None:
    await register_vector_async(conn)
    if not conn.autocommit:
        await conn.commit()


async def supports_hnsw_iterative_scan(pool: AsyncConnectionPool) -> bool:
    async with pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT 1 FROM pg_settings WHERE name = 'hnsw.iterative_scan'"
            )
            return await cur.fetchone() is not None


def create_pool(database_url: str, min_size: int = 1, max_size: int = 10) -> AsyncConnectionPool:
    return AsyncConnectionPool(
        conninfo=database_url,
        min_size=min_size,
        max_size=max_size,
        open=False,
        configure=_configure_connection,
    )
