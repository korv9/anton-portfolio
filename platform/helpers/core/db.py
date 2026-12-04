"""The warehouse connection, opened one way (70 scripts called duckdb.connect themselves)."""
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from helpers.core import config

if TYPE_CHECKING:
    import duckdb


def warehouse(
    path: Path | None = None,
    *,
    read_only: bool = True,
    memory_limit: str | None = "1GB",
    timezone: str | None = "UTC",
) -> "duckdb.DuckDBPyConnection":
    """Open the DuckDB warehouse, read-only unless asked. For a script that holds it to the end.

    Read-only is the default because exports and checks only read, and DuckDB allows any
    number of read-only connections beside a build but a single writer.
    """
    import duckdb  # deferred: importing helpers.core must not need the warehouse driver

    connection = duckdb.connect(str(path or config.DATABASE), read_only=read_only)
    if memory_limit:
        connection.execute(f"set memory_limit = '{memory_limit}'")
    if timezone:
        connection.execute(f"set TimeZone = '{timezone}'")
    return connection


@contextmanager
def connect(
    path: Path | None = None,
    *,
    read_only: bool = True,
    memory_limit: str | None = "1GB",
    timezone: str | None = "UTC",
) -> Iterator["duckdb.DuckDBPyConnection"]:
    """As warehouse(), closed on exit."""
    connection = warehouse(path, read_only=read_only, memory_limit=memory_limit, timezone=timezone)
    try:
        yield connection
    finally:
        connection.close()
