from pgvector.psycopg import register_vector_async
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool


async def _configure_connection(conn: AsyncConnection) -> None:
    await register_vector_async(conn)
    if not conn.autocommit:
        await conn.commit()


def create_pool(database_url: str, min_size: int = 1, max_size: int = 10) -> AsyncConnectionPool:
    return AsyncConnectionPool(
        conninfo=database_url,
        min_size=min_size,
        max_size=max_size,
        open=False,
        configure=_configure_connection,
    )
