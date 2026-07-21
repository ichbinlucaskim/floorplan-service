"""Declarative base with an explicit constraint naming convention.

Per the SQLAlchemy and Alembic documentation, neither library generates names for
constraint objects left unnamed, which makes altering such a constraint later
require reverse-engineering whatever name the database auto-assigned. Setting a
naming convention on the MetaData gives every index, unique, foreign-key, check,
and primary-key constraint a deterministic name.

Sources:
- SQLAlchemy 2.0, Defining Constraints and Indexes / Configuring Constraint Naming
  Conventions: https://docs.sqlalchemy.org/en/20/core/constraints.html
- Alembic, The Importance of Naming Constraints:
  https://alembic.sqlalchemy.org/en/latest/naming.html

The convention below is the one both pages give verbatim. The `fk` template
includes `%(referred_table_name)s`, which matters for this schema because walls
are referenced by two paths (`openings.host_wall_id`, `panels.parent_wall_id`);
the target table appears in each foreign-key name.
"""
from __future__ import annotations

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
