"""Sample records must never be inserted by the CLI outside development."""

from unittest.mock import Mock

import pytest

from backend.database.seed import main


@pytest.mark.parametrize("environment", ["test", "production"])
@pytest.mark.asyncio
async def test_seed_cli_rejects_other_environments(
    monkeypatch: pytest.MonkeyPatch, environment: str
) -> None:
    monkeypatch.setenv("APP_ENVIRONMENT", environment)
    database = Mock(side_effect=AssertionError("Must not create an engine"))
    monkeypatch.setattr("backend.database.seed.Database", database)

    with pytest.raises(RuntimeError, match="only in development"):
        await main()
    database.assert_not_called()
