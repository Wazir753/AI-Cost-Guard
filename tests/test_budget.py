from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from cost_guard.engine.budget import BudgetEngine
from cost_guard.engine.schemas import Base, Project, SpendRecord


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    session = factory()
    project = Project(
        name="test-project",
        daily_limit_usd=1.0,
        monthly_limit_usd=10.0,
    )
    session.add(project)
    session.commit()
    project_id = project.id
    session.close()

    yield factory, project_id

    engine.dispose()


def _add_spend(session_factory, project_id, cost_usd, timestamp=None):
    session = session_factory()
    try:
        session.add(
            SpendRecord(
                project_id=project_id,
                timestamp=timestamp or datetime.now(timezone.utc),
                model="gpt-4o",
                tokens=100,
                cost_usd=cost_usd,
            )
        )
        session.commit()
    finally:
        session.close()


class TestBudgetEngine:
    def test_within_budget(self, session_factory):
        factory, project_id = session_factory
        engine = BudgetEngine(factory)

        assert engine.check(project_id, 0.5) is True

    def test_daily_exceeded(self, session_factory):
        factory, project_id = session_factory
        engine = BudgetEngine(factory)

        _add_spend(factory, project_id, 0.9)

        assert engine.check(project_id, 0.2) is False
        assert engine.get_daily_spend(project_id) == pytest.approx(0.9)

    def test_monthly_exceeded(self, session_factory):
        factory, project_id = session_factory
        engine = BudgetEngine(factory)

        start_of_month = datetime.now(timezone.utc).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )
        _add_spend(factory, project_id, 9.5, timestamp=start_of_month)

        assert engine.check(project_id, 1.0) is False
        assert engine.get_monthly_spend(project_id) == pytest.approx(9.5)

    def test_exceeded_limit_info_daily(self, session_factory):
        factory, project_id = session_factory
        engine = BudgetEngine(factory)

        _add_spend(factory, project_id, 0.95)

        info = engine.exceeded_limit_info(project_id, 0.1)
        assert info["error"] == "budget_exceeded"
        assert info["project"] == "test-project"
        assert info["daily_spend"] == pytest.approx(0.95)
        assert info["limit"] == 1.0
