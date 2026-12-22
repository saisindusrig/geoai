"""Phase A clean-data boundary; no original database or seeder invocation."""
from unittest.mock import Mock
import pytest
from fastapi import HTTPException
from app.core.config import settings
from app.api.routes import projects
from app.db import demo_seed

@pytest.mark.parametrize('environment',['production','prod','PRODUCTION','development'])
def test_demo_endpoint_never_seeds_or_commits(monkeypatch,environment):
    monkeypatch.setattr(settings,'ENVIRONMENT',environment)
    seed=Mock(side_effect=AssertionError('Demo data must never be seeded'))
    monkeypatch.setattr(demo_seed,'ensure_demo_project_for_user',seed)
    db=Mock()
    with pytest.raises(HTTPException) as error:projects.get_demo_project(db)
    assert error.value.status_code==404
    seed.assert_not_called()
    assert not db.method_calls
