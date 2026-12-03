"""Validate local development dependencies without printing credentials."""

import asyncio
import os
import sys

import asyncpg

DEFAULT_DSN = "postgresql://skyops:skyops@localhost:5432/skyops"


async def check_database(dsn: str) -> None:
    connection = await asyncpg.connect(dsn)
    try:
        version = await connection.fetchval("SELECT version()")
        print(f"PostgreSQL connection: OK ({version.split(',')[0]})")
    finally:
        await connection.close()


def main() -> int:
    print(f"Python: {sys.version.split()[0]}")
    dsn = os.environ.get("TEST_DATABASE_URL", os.environ.get("DATABASE_URL", DEFAULT_DSN))
    dsn = dsn.replace("postgresql+asyncpg://", "postgresql://", 1)
    try:
        asyncio.run(check_database(dsn))
    except (OSError, asyncpg.PostgresError) as exc:
        print(f"PostgreSQL connection: FAILED ({type(exc).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
