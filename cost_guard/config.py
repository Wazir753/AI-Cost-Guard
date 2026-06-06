import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List

import yaml

from cost_guard.engine.schemas import Project, create_session_factory


@dataclass
class ProjectConfig:
    name: str
    daily_limit_usd: float
    monthly_limit_usd: float


@dataclass
class AppConfig:
    db_path: str = "cost_guard.db"
    default_project: str = "default"
    projects: List[ProjectConfig] = field(default_factory=list)


def _load_yaml_config(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def _parse_projects(raw: dict) -> List[ProjectConfig]:
    projects = []
    for entry in raw.get("projects", []):
        projects.append(
            ProjectConfig(
                name=entry["name"],
                daily_limit_usd=float(entry["daily_limit_usd"]),
                monthly_limit_usd=float(entry["monthly_limit_usd"]),
            )
        )
    return projects


def load_config(config_path: str | None = None) -> AppConfig:
    """Load configuration from environment variables and optional YAML file."""
    path = Path(
        config_path
        or os.environ.get("COST_GUARD_CONFIG", "config.yaml")
    )
    raw = _load_yaml_config(path)

    db_path = os.environ.get(
        "COST_GUARD_DB_PATH",
        raw.get("database", {}).get("path", "cost_guard.db"),
    )
    default_project = os.environ.get(
        "COST_GUARD_DEFAULT_PROJECT",
        raw.get("default_project", "default"),
    )

    projects = _parse_projects(raw)
    if not projects:
        projects = [
            ProjectConfig(
                name="default",
                daily_limit_usd=float(os.environ.get("COST_GUARD_DAILY_LIMIT", "10.0")),
                monthly_limit_usd=float(
                    os.environ.get("COST_GUARD_MONTHLY_LIMIT", "100.0")
                ),
            )
        ]

    return AppConfig(
        db_path=db_path,
        default_project=default_project,
        projects=projects,
    )


def init_database(config: AppConfig) -> Callable:
    """Create tables and sync project rows from configuration."""
    session_factory = create_session_factory(config.db_path)
    session = session_factory()
    try:
        for project_cfg in config.projects:
            existing = (
                session.query(Project)
                .filter(Project.name == project_cfg.name)
                .one_or_none()
            )
            if existing is None:
                session.add(
                    Project(
                        name=project_cfg.name,
                        daily_limit_usd=project_cfg.daily_limit_usd,
                        monthly_limit_usd=project_cfg.monthly_limit_usd,
                    )
                )
            else:
                existing.daily_limit_usd = project_cfg.daily_limit_usd
                existing.monthly_limit_usd = project_cfg.monthly_limit_usd
        session.commit()
    finally:
        session.close()
    return session_factory
