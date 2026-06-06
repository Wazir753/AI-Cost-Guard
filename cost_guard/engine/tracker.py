import asyncio
from datetime import datetime, timezone
from typing import Callable

from cost_guard.engine.schemas import SpendRecord


class SpendTracker:
    """Persists spend records to SQLite."""

    def __init__(self, session_factory: Callable):
        self._session_factory = session_factory

    def _record_sync(
        self,
        project_id: int,
        model: str,
        tokens: int,
        cost: float,
        status: str = "success",
    ) -> None:
        with self._session_factory() as session:
            session.add(
                SpendRecord(
                    project_id=project_id,
                    timestamp=datetime.now(timezone.utc),
                    model=model,
                    tokens=tokens,
                    cost_usd=cost,
                    status=status,
                )
            )
            session.commit()

    async def record(
        self,
        project_id: int,
        model: str,
        tokens: int,
        cost: float,
        status: str = "success",
    ) -> None:
        """Write a spend record to the database without blocking the event loop."""
        await asyncio.to_thread(
            self._record_sync, project_id, model, tokens, cost, status
        )
