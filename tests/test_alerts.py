import pytest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from cost_guard.dashboard.alerts import AlertManager
from cost_guard.engine.budget import BudgetEngine
from cost_guard.engine.schemas import AlertFired, Base, Project, SpendRecord


@pytest.fixture
def alert_setup():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    session = factory()
    project = Project(
        name="alert-project",
        daily_limit_usd=10.0,
        monthly_limit_usd=100.0,
    )
    session.add(project)
    session.commit()
    project_id = project.id
    session.close()

    budget_engine = BudgetEngine(factory)
    alert_manager = AlertManager(
        session_factory=factory,
        budget_engine=budget_engine,
        webhook_url="https://example.com/webhook",
        alert_email=None,
    )

    yield factory, project_id, budget_engine, alert_manager
    engine.dispose()


def _add_spend(factory, project_id, cost_usd):
    session = factory()
    try:
        session.add(
            SpendRecord(
                project_id=project_id,
                timestamp=datetime.now(timezone.utc),
                model="gpt-4o",
                tokens=100,
                cost_usd=cost_usd,
                status="success",
            )
        )
        session.commit()
    finally:
        session.close()


@pytest.mark.asyncio
async def test_alert_fires_at_80_percent(alert_setup):
    factory, project_id, budget_engine, alert_manager = alert_setup
    _add_spend(factory, project_id, 8.1)

    with patch.object(
        alert_manager, "_send_webhook", new_callable=AsyncMock
    ) as mock_webhook:
        fired = await alert_manager.check_thresholds(project_id)

    assert len(fired) == 2
    thresholds = {alert["threshold_pct"] for alert in fired}
    assert thresholds == {50, 80}
    assert mock_webhook.await_count == 2

    session = factory()
    try:
        records = session.query(AlertFired).all()
        assert len(records) == 2
    finally:
        session.close()


@pytest.mark.asyncio
async def test_alert_does_not_double_fire(alert_setup):
    factory, project_id, budget_engine, alert_manager = alert_setup
    _add_spend(factory, project_id, 8.1)

    with patch.object(
        alert_manager, "_send_webhook", new_callable=AsyncMock
    ) as mock_webhook:
        first = await alert_manager.check_thresholds(project_id)
        second = await alert_manager.check_thresholds(project_id)

    assert len(first) == 2
    assert second == []
    assert mock_webhook.await_count == 2

    session = factory()
    try:
        records = session.query(AlertFired).all()
        assert len(records) == 2
    finally:
        session.close()
