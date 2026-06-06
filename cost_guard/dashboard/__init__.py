"""Dashboard API and alerting."""

from cost_guard.dashboard.alerts import AlertManager
from cost_guard.dashboard.router import create_dashboard_router

__all__ = ["AlertManager", "create_dashboard_router"]
