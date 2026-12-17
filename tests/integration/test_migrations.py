"""Exercise revision generation and SQL rendering without a database or credentials."""

import ast
from io import StringIO
from pathlib import Path
from shutil import copytree
from unittest.mock import Mock

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


def test_revision_template_and_offline_upgrade(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    root = Path(__file__).resolve().parents[2]
    scripts = copytree(root / "backend/database/migrations", tmp_path / "migrations")
    sql = StringIO()
    config = Config(str(root / "alembic.ini"), output_buffer=sql, stdout=StringIO())
    config.set_main_option("script_location", str(scripts))

    # Offline migration rendering must never read the real settings or use a DB.
    monkeypatch.setattr(
        "backend.database.config.DatabaseSettings",
        Mock(side_effect=AssertionError("Offline migrations must not read credentials")),
    )
    revision = command.revision(config, message="Synthetic migration")
    assert revision is not None
    generated = Path(revision.path).read_text(encoding="utf-8")
    ast.parse(generated)
    assert "def upgrade() -> None:" in generated
    assert "def downgrade() -> None:" in generated

    command.upgrade(config, "head", sql=True)

    assert "CREATE TABLE alembic_version" in sql.getvalue()
    assert revision.revision in sql.getvalue()
    assert config.get_main_option("sqlalchemy.url") is None


def test_initial_revision_is_the_only_head() -> None:
    root = Path(__file__).resolve().parents[2]
    config = Config(str(root / "alembic.ini"))

    assert ScriptDirectory.from_config(config).get_heads() == ["0010"]
