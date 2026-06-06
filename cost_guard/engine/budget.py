from datetime import datetime, timezone
from typing import Callable

from sqlalchemy import func

from cost_guard.engine.schemas import Project, SpendRecord


class BudgetEngine:
    """Checks project spend against configured daily and monthly limits."""

    def __init__(self, session_factory: Callable):
        self._session_factory = session_factory

    def _start_of_day(self) -> datetime:
        now = datetime.now(timezone.utc)
        return now.replace(hour=0, minute=0, second=0, microsecond=0)

    def _start_of_month(self) -> datetime:
        now = datetime.now(timezone.utc)
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def get_project(self, project_id: int) -> Project | None:
        with self._session_factory() as session:
            return session.get(Project, project_id)

    def get_project_by_name(self, name: str) -> Project | None:
        with self._session_factory() as session:
            return (
                session.query(Project).filter(Project.name == name).one_or_none()
            )

    def get_daily_spend(self, project_id: int) -> float:
        with self._session_factory() as session:
            total = (
                session.query(func.coalesce(func.sum(SpendRecord.cost_usd), 0.0))
                .filter(
                    SpendRecord.project_id == project_id,
                    SpendRecord.timestamp >= self._start_of_day(),
                )
                .scalar()
            )
            return float(total or 0.0)

    def get_monthly_spend(self, project_id: int) -> float:
        with self._session_factory() as session:
            total = (
                session.query(func.coalesce(func.sum(SpendRecord.cost_usd), 0.0))
                .filter(
                    SpendRecord.project_id == project_id,
                    SpendRecord.timestamp >= self._start_of_month(),
                )
                .scalar()
            )
            return float(total or 0.0)

    def check(self, project_id: int, estimated_cost: float) -> bool:
        """
        Return True if the project can afford estimated_cost under daily and
        monthly limits; False otherwise.
        """
        project = self.get_project(project_id)
        if project is None:
            return False

        daily_spend = self.get_daily_spend(project_id)
        if daily_spend + estimated_cost > project.daily_limit_usd:
            return False

        monthly_spend = self.get_monthly_spend(project_id)
        if monthly_spend + estimated_cost > project.monthly_limit_usd:
            return False

        return True

    def exceeded_limit_info(
        self, project_id: int, estimated_cost: float
    ) -> dict:
        """Build details for a 429 budget_exceeded response."""
        project = self.get_project(project_id)
        if project is None:
            return {
                "error": "budget_exceeded",
                "project": "unknown",
                "daily_spend": 0.0,
                "limit": 0.0,
            }

        daily_spend = self.get_daily_spend(project_id)
        monthly_spend = self.get_monthly_spend(project_id)

        if daily_spend + estimated_cost > project.daily_limit_usd:
            limit = project.daily_limit_usd
        else:
            limit = project.monthly_limit_usd

        return {
            "error": "budget_exceeded",
            "project": project.name,
            "daily_spend": round(daily_spend, 6),
            "limit": limit,
        }
