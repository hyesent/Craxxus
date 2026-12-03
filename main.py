"""CLI entry: chat, run, tools, ui."""

import typer
from rich.console import Console

app = typer.Typer(add_completion=False)
console = Console()


@app.command()
def chat():
    """Interactive chat in the terminal."""
    from agent import run_cli
    run_cli()


@app.command()
def ui():
    """Launch the desktop UI."""
    from ui_app import main
    main()


@app.command()
def tools():
    """List discovered tools."""
    from registry import Registry
    r = Registry()
    for name in r.names():
        console.print(f"  • {name}")


@app.command()
def run(prompt: str):
    """One-shot: send a single prompt and exit."""
    from agent import run_turn
    run_turn(prompt)


if __name__ == "__main__":
    app()