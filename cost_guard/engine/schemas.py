from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable

from sqlalchemy import (
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    create_engine,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    daily_limit_usd: Mapped[float] = mapped_column(Float, nullable=False)
    monthly_limit_usd: Mapped[float] = mapped_column(Float, nullable=False)

    spend_records: Mapped[list["SpendRecord"]] = relationship(
        "SpendRecord", back_populates="project"
    )


class SpendRecord(Base):
    __tablename__ = "spend_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("projects.id"), nullable=False
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    model: Mapped[str] = mapped_column(String, nullable=False)
    tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_usd: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="success")

    project: Mapped["Project"] = relationship("Project", back_populates="spend_records")


class AlertFired(Base):
    __tablename__ = "alert_fired"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "threshold_pct", "alert_date", name="uq_alert_per_day"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("projects.id"), nullable=False
    )
    threshold_pct: Mapped[int] = mapped_column(Integer, nullable=False)
    alert_date: Mapped[date] = mapped_column(Date, nullable=False)
    fired_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )


def _migrate_schema(engine) -> None:
    """Apply lightweight migrations for existing SQLite databases."""
    with engine.connect() as conn:
        columns = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(spend_records)")).fetchall()
        }
        if "status" not in columns:
            conn.execute(
                text(
                    "ALTER TABLE spend_records "
                    "ADD COLUMN status VARCHAR NOT NULL DEFAULT 'success'"
                )
            )
        conn.commit()


def create_session_factory(db_path: str) -> Callable:
    """Create a SQLAlchemy session factory for the given SQLite database path."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    _migrate_schema(engine)
    return sessionmaker(bind=engine, autocommit=False, autoflush=False)
