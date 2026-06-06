from datetime import datetime, timedelta, timezone
from typing import Callable

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func

from cost_guard.engine.budget import BudgetEngine
from cost_guard.engine.schemas import Project, SpendRecord


def create_dashboard_router(
    session_factory: Callable,
    budget_engine: BudgetEngine,
) -> APIRouter:
    router = APIRouter(prefix="/dashboard", tags=["dashboard"])

    def _resolve_project(name: str) -> Project:
        project = budget_engine.get_project_by_name(name)
        if project is None:
            raise HTTPException(status_code=404, detail=f"Project '{name}' not found")
        return project

    def _request_count_today(project_id: int) -> int:
        start_of_day = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        with session_factory() as session:
            return (
                session.query(func.count(SpendRecord.id))
                .filter(
                    SpendRecord.project_id == project_id,
                    SpendRecord.timestamp >= start_of_day,
                )
                .scalar()
                or 0
            )

    @router.get("/summary")
    def get_summary(project: str = Query(..., description="Project name")):
        proj = _resolve_project(project)
        today_spend = budget_engine.get_daily_spend(proj.id)
        month_spend = budget_engine.get_monthly_spend(proj.id)
        percent_used = (
            (today_spend / proj.daily_limit_usd) * 100
            if proj.daily_limit_usd > 0
            else 0.0
        )
        return {
            "project": proj.name,
            "today_spend": round(today_spend, 6),
            "month_spend": round(month_spend, 6),
            "daily_limit": proj.daily_limit_usd,
            "monthly_limit": proj.monthly_limit_usd,
            "percent_used": round(percent_used, 2),
            "request_count_today": _request_count_today(proj.id),
        }

    @router.get("/history")
    def get_history(
        project: str = Query(..., description="Project name"),
        days: int = Query(7, ge=1, le=90),
    ):
        proj = _resolve_project(project)
        start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        ) - timedelta(days=days - 1)

        with session_factory() as session:
            rows = (
                session.query(
                    func.date(SpendRecord.timestamp).label("day"),
                    func.coalesce(func.sum(SpendRecord.cost_usd), 0.0).label(
                        "total_cost"
                    ),
                    func.coalesce(func.sum(SpendRecord.tokens), 0).label(
                        "total_tokens"
                    ),
                    func.count(SpendRecord.id).label("request_count"),
                )
                .filter(
                    SpendRecord.project_id == proj.id,
                    SpendRecord.timestamp >= start,
                )
                .group_by(func.date(SpendRecord.timestamp))
                .order_by(func.date(SpendRecord.timestamp))
                .all()
            )

        history = [
            {
                "date": str(row.day),
                "total_cost": round(float(row.total_cost), 6),
                "total_tokens": int(row.total_tokens),
                "request_count": int(row.request_count),
            }
            for row in rows
        ]
        return history

    @router.get("/projects")
    def list_projects():
        with session_factory() as session:
            projects = session.query(Project).order_by(Project.name).all()

        return [
            {
                "name": project.name,
                "daily_limit": project.daily_limit_usd,
                "monthly_limit": project.monthly_limit_usd,
                "today_spend": round(
                    budget_engine.get_daily_spend(project.id), 6
                ),
                "month_spend": round(
                    budget_engine.get_monthly_spend(project.id), 6
                ),
            }
            for project in projects
        ]

    @router.get("/recent")
    def get_recent_requests(
        project: str = Query(..., description="Project name"),
        limit: int = Query(20, ge=1, le=100),
    ):
        proj = _resolve_project(project)
        with session_factory() as session:
            records = (
                session.query(SpendRecord)
                .filter(SpendRecord.project_id == proj.id)
                .order_by(SpendRecord.timestamp.desc())
                .limit(limit)
                .all()
            )

        return [
            {
                "timestamp": record.timestamp.isoformat(),
                "model": record.model,
                "tokens": record.tokens,
                "cost": round(record.cost_usd, 6),
                "status": record.status,
            }
            for record in records
        ]

    return router
