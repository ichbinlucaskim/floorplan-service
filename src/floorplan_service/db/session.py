"""Async engine and session factory, built from the configured DATABASE_URL.

SQLAlchemy 2.0 asyncio API. ``expire_on_commit`` is False because, per the SQLAlchemy
asyncio docs, commit would otherwise expire all attributes and a subsequent attribute
access would trigger implicit IO (not allowed without an await under asyncio).
https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ..config import get_settings

_engine: AsyncEngine | None = None
_Session: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = create_async_engine(get_settings().database_url)
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _Session
    if _Session is None:
        _Session = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _Session
