import os
from pathlib import Path

import typer
import uvicorn
from dotenv import load_dotenv

from cost_guard.config import AppConfig, load_config
from cost_guard.projects import create_project, get_status_summary, init_db, list_projects
from cost_guard.proxy.server import create_app

load_dotenv()

app = typer.Typer(
    name="cost-guard",
    help="AI Cost Guard — LLM proxy with budget enforcement and spend tracking.",
    no_args_is_help=True,
)
project_app = typer.Typer(help="Manage projects and spending limits.")
app.add_typer(project_app, name="project")


def _set_db_path(db: str) -> str:
    resolved = str(Path(db).resolve())
    os.environ["COST_GUARD_DB_PATH"] = resolved
    return resolved


@app.command("start")
def start(
    port: int = typer.Option(8000, help="Port to listen on."),
    db: str = typer.Option("./cost_guard.db", help="Path to the SQLite database."),
) -> None:
    """Start the AI Cost Guard proxy server."""
    db_path = _set_db_path(db)
    init_db(db_path)
    typer.echo(f"Starting AI Cost Guard on http://0.0.0.0:{port}")
    typer.echo(f"Database: {db_path}")
    typer.echo("Point your app at this server instead of api.openai.com")
    uvicorn.run(create_app(load_config()), host="0.0.0.0", port=port, log_level="info")


@project_app.command("create")
def project_create(
    name: str = typer.Option(..., "--name", help="Project name."),
    daily: float = typer.Option(..., "--daily", help="Daily spend limit in USD."),
    monthly: float = typer.Option(..., "--monthly", help="Monthly spend limit in USD."),
    db: str = typer.Option("./cost_guard.db", help="Path to the SQLite database."),
) -> None:
    """Create a new project with spending limits."""
    db_path = _set_db_path(db)
    init_db(db_path)
    try:
        project = create_project(db_path, name, daily, monthly)
    except ValueError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    typer.secho(
        f"Created project '{project.name}' "
        f"(daily ${project.daily_limit_usd:.2f}, "
        f"monthly ${project.monthly_limit_usd:.2f})",
        fg=typer.colors.GREEN,
    )


@project_app.command("list")
def project_list(
    db: str = typer.Option("./cost_guard.db", help="Path to the SQLite database."),
) -> None:
    """List all projects and their current spend."""
    db_path = _set_db_path(db)
    init_db(db_path)
    projects = list_projects(db_path)
    if not projects:
        typer.echo("No projects found. Create one with: cost-guard project create")
        return

    typer.echo(f"{'Project':<20} {'Today':>10} {'Month':>10} {'Daily Limit':>12} {'Monthly Limit':>14}")
    typer.echo("-" * 70)
    for project in projects:
        typer.echo(
            f"{project['name']:<20} "
            f"${project['today_spend']:>9.4f} "
            f"${project['month_spend']:>9.4f} "
            f"${project['daily_limit']:>11.2f} "
            f"${project['monthly_limit']:>13.2f}"
        )


@app.command("status")
def status(
    db: str = typer.Option("./cost_guard.db", help="Path to the SQLite database."),
) -> None:
    """Show today's spend summary across all projects."""
    db_path = _set_db_path(db)
    init_db(db_path)
    summary = get_status_summary(db_path)

    typer.echo(f"Today's total spend:   ${summary['today_total_spend']:.4f}")
    typer.echo(f"Top model by cost:     {summary['top_model'] or 'n/a'}")
    typer.echo(f"Top model spend:       ${summary['top_model_cost']:.4f}")
    typer.echo(f"Blocked requests today: {summary['blocked_requests_today']}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
