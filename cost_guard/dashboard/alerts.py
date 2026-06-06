import asyncio
import logging
import os
import smtplib
from datetime import date, datetime, timezone
from email.message import EmailMessage
from typing import Callable, List

import httpx

from cost_guard.engine.budget import BudgetEngine
from cost_guard.engine.schemas import AlertFired

logger = logging.getLogger(__name__)

THRESHOLDS = (50, 80, 100)


class AlertManager:
    """Sends webhook and email alerts when spend crosses daily thresholds."""

    def __init__(
        self,
        session_factory: Callable,
        budget_engine: BudgetEngine,
        webhook_url: str | None = None,
        alert_email: str | None = None,
        smtp_host: str | None = None,
        smtp_port: int = 587,
        smtp_user: str | None = None,
        smtp_password: str | None = None,
        smtp_from: str | None = None,
    ):
        self._session_factory = session_factory
        self._budget_engine = budget_engine
        self.webhook_url = webhook_url or os.environ.get("ALERT_WEBHOOK_URL")
        self.alert_email = alert_email or os.environ.get("ALERT_EMAIL")
        self.smtp_host = smtp_host or os.environ.get("SMTP_HOST")
        self.smtp_port = int(os.environ.get("SMTP_PORT", smtp_port))
        self.smtp_user = smtp_user or os.environ.get("SMTP_USER")
        self.smtp_password = smtp_password or os.environ.get("SMTP_PASSWORD")
        self.smtp_from = smtp_from or os.environ.get("SMTP_FROM", self.smtp_user)

    def _today(self) -> date:
        return datetime.now(timezone.utc).date()

    def _already_fired(self, project_id: int, threshold_pct: int) -> bool:
        with self._session_factory() as session:
            existing = (
                session.query(AlertFired)
                .filter(
                    AlertFired.project_id == project_id,
                    AlertFired.threshold_pct == threshold_pct,
                    AlertFired.alert_date == self._today(),
                )
                .one_or_none()
            )
            return existing is not None

    def _mark_fired(self, project_id: int, threshold_pct: int) -> None:
        with self._session_factory() as session:
            session.add(
                AlertFired(
                    project_id=project_id,
                    threshold_pct=threshold_pct,
                    alert_date=self._today(),
                    fired_at=datetime.now(timezone.utc),
                )
            )
            session.commit()

    def _crossed_thresholds(self, project_id: int) -> List[int]:
        project = self._budget_engine.get_project(project_id)
        if project is None or project.daily_limit_usd <= 0:
            return []

        daily_spend = self._budget_engine.get_daily_spend(project_id)
        percent_used = (daily_spend / project.daily_limit_usd) * 100
        return [t for t in THRESHOLDS if percent_used >= t]

    def _build_payload(
        self,
        project_name: str,
        threshold_pct: int,
        current_spend: float,
        limit: float,
    ) -> dict:
        return {
            "project": project_name,
            "threshold_pct": threshold_pct,
            "current_spend": round(current_spend, 6),
            "limit": limit,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    async def _send_webhook(self, payload: dict) -> None:
        if not self.webhook_url:
            return
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(self.webhook_url, json=payload)
            response.raise_for_status()

    def _send_email_sync(self, payload: dict) -> None:
        if not self.alert_email or not self.smtp_host:
            return

        message = EmailMessage()
        message["Subject"] = (
            f"AI Cost Guard alert: {payload['project']} at "
            f"{payload['threshold_pct']}% of daily limit"
        )
        message["From"] = self.smtp_from or self.smtp_user or "cost-guard@localhost"
        message["To"] = self.alert_email
        message.set_content(
            "\n".join(
                [
                    f"Project: {payload['project']}",
                    f"Threshold: {payload['threshold_pct']}%",
                    f"Current spend: ${payload['current_spend']:.4f}",
                    f"Daily limit: ${payload['limit']:.4f}",
                    f"Timestamp: {payload['timestamp']}",
                ]
            )
        )

        with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
            server.starttls()
            if self.smtp_user and self.smtp_password:
                server.login(self.smtp_user, self.smtp_password)
            server.send_message(message)

    async def _fire_alert(self, project_id: int, threshold_pct: int) -> dict:
        project = self._budget_engine.get_project(project_id)
        if project is None:
            return {}

        current_spend = self._budget_engine.get_daily_spend(project_id)
        payload = self._build_payload(
            project.name,
            threshold_pct,
            current_spend,
            project.daily_limit_usd,
        )

        if self.webhook_url:
            await self._send_webhook(payload)
        if self.alert_email and self.smtp_host:
            await asyncio.to_thread(self._send_email_sync, payload)

        logger.info(
            "Alert fired for %s at %s%% threshold",
            project.name,
            threshold_pct,
        )
        return payload

    async def check_thresholds(self, project_id: int) -> List[dict]:
        """Check daily spend thresholds and send alerts once per day each."""
        fired = []
        for threshold_pct in self._crossed_thresholds(project_id):
            if self._already_fired(project_id, threshold_pct):
                continue
            payload = await self._fire_alert(project_id, threshold_pct)
            if payload:
                self._mark_fired(project_id, threshold_pct)
                fired.append(payload)
        return fired
