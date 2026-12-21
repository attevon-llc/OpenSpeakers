"""Migration tests every project with Alembic runs in its database tier.

Copy to tests/db/test_migrations.py. Set ALEMBIC_INI (default ./alembic.ini). The database comes from
MIGRATION_TEST_URL (an empty PostgreSQL database for the real thing); without it a throwaway SQLite file is
used, which is enough for a small project and for trying the template. The URL reaches env.py through
`config.get_main_option("sqlalchemy.url")`.

What each test proves that no other does:
* an EMPTY database upgrades to head (a migration that passes on a long-lived database and fails on an empty
  one is the common case);
* downgrade to base then upgrade again (the round trip: downgrade bugs surface here);
* exactly one head (two lanes that each added a revision);
* the models match the migrations (`alembic check`);
* released revisions import no application code (their behavior must not change when the app does);
* explicit constraint names are wrapped in `op.f()` (delete this test if the project has no naming convention).
"""

from __future__ import annotations

import ast
import os
import sys
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

ALLOWED_IMPORT_ROOTS = {"alembic", "sqlalchemy", *sys.stdlib_module_names}
NAMED_OPS = {
    "create_check_constraint",
    "create_unique_constraint",
    "create_foreign_key",
    "create_primary_key",
    "create_index",
}
NAMED_SA = {
    "CheckConstraint",
    "UniqueConstraint",
    "ForeignKeyConstraint",
    "PrimaryKeyConstraint",
    "Index",
}


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    config = Config(os.environ.get("ALEMBIC_INI", "alembic.ini"))
    url = os.environ.get("MIGRATION_TEST_URL") or f"sqlite:///{tmp_path / 'fresh.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config


def revision_files(cfg: Config) -> list[Path]:
    versions = Path(ScriptDirectory.from_config(cfg).versions)
    return sorted(p for p in versions.glob("*.py") if p.name != "__init__.py")


def test_upgrade_empty_to_head(cfg: Config) -> None:
    command.upgrade(cfg, "head")
    assert ScriptDirectory.from_config(cfg).get_current_head() is not None


def test_downgrade_to_base_then_upgrade_again(cfg: Config) -> None:
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


def test_there_is_exactly_one_head(cfg: Config) -> None:
    heads = ScriptDirectory.from_config(cfg).get_heads()
    assert len(heads) == 1, f"merge or rebase the revisions: heads are {heads}"


def test_models_match_migrations(cfg: Config) -> None:
    command.upgrade(cfg, "head")
    command.check(cfg)  # raises when autogenerate would produce a change


def test_revisions_import_no_application_code(cfg: Config) -> None:
    offenders = []
    for path in revision_files(cfg):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            roots = []
            if isinstance(node, ast.Import):
                roots = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                roots = [node.module.split(".")[0]]
            offenders += [
                f"{path.name}: imports {r}" for r in roots if r not in ALLOWED_IMPORT_ROOTS
            ]
    assert not offenders, offenders


def test_explicit_names_use_op_f(cfg: Config) -> None:
    offenders = []
    for path in revision_files(cfg):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            attr = func.attr if isinstance(func, ast.Attribute) else ""
            if attr in NAMED_OPS and node.args and isinstance(node.args[0], ast.Constant):
                offenders.append(
                    f"{path.name}:{node.lineno}: {attr} name is a bare string; wrap it in op.f()"
                )
            if attr in NAMED_SA:
                offenders += [
                    f"{path.name}:{node.lineno}: {attr}(name=...) is a bare string; wrap it in op.f()"
                    for kw in node.keywords
                    if kw.arg == "name" and isinstance(kw.value, ast.Constant)
                ]
    assert not offenders, offenders
