"""Database helpers for project management."""

from cost_guard.config import AppConfig, init_database
from cost_guard.engine.budget import BudgetEngine
from cost_guard.engine.schemas import Project, SpendRecord, create_session_factory


def get_session_factory(db_path: str):
    return create_session_factory(db_path)


def init_db(db_path: str) -> AppConfig:
    config = AppConfig(db_path=db_path, default_project="default", projects=[])
    init_database(config)
    return config


def create_project(
    db_path: str, name: str, daily_limit_usd: float, monthly_limit_usd: float
) -> Project:
    session_factory = get_session_factory(db_path)
    session = session_factory()
    try:
        existing = session.query(Project).filter(Project.name == name).one_or_none()
        if existing is not None:
            raise ValueError(f"Project '{name}' already exists")
        project = Project(
            name=name,
            daily_limit_usd=daily_limit_usd,
            monthly_limit_usd=monthly_limit_usd,
        )
        session.add(project)
        session.commit()
        session.refresh(project)
        return project
    finally:
        session.close()


def list_projects(db_path: str) -> list[dict]:
    session_factory = get_session_factory(db_path)
    budget_engine = BudgetEngine(session_factory)
    session = session_factory()
    try:
        projects = session.query(Project).order_by(Project.name).all()
        return [
            {
                "name": project.name,
                "daily_limit": project.daily_limit_usd,
                "monthly_limit": project.monthly_limit_usd,
                "today_spend": budget_engine.get_daily_spend(project.id),
                "month_spend": budget_engine.get_monthly_spend(project.id),
            }
            for project in projects
        ]
    finally:
        session.close()


def get_status_summary(db_path: str) -> dict:
    from datetime import datetime, timezone

    from sqlalchemy import func

    session_factory = get_session_factory(db_path)
    budget_engine = BudgetEngine(session_factory)
    start_of_day = datetime.now(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    session = session_factory()
    try:
        projects = session.query(Project).all()
        today_total = sum(budget_engine.get_daily_spend(p.id) for p in projects)

        top_model_row = (
            session.query(
                SpendRecord.model,
                func.sum(SpendRecord.cost_usd).label("total_cost"),
            )
            .filter(
                SpendRecord.timestamp >= start_of_day,
                SpendRecord.status == "success",
            )
            .group_by(SpendRecord.model)
            .order_by(func.sum(SpendRecord.cost_usd).desc())
            .first()
        )

        blocked_count = (
            session.query(func.count(SpendRecord.id))
            .filter(
                SpendRecord.timestamp >= start_of_day,
                SpendRecord.status == "blocked",
            )
            .scalar()
            or 0
        )
    finally:
        session.close()

    return {
        "today_total_spend": round(today_total, 6),
        "top_model": top_model_row.model if top_model_row else None,
        "top_model_cost": round(float(top_model_row.total_cost), 6)
        if top_model_row
        else 0.0,
        "blocked_requests_today": int(blocked_count),
    }
