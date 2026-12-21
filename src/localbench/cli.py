"""
localbench CLI.

Commands (requirement #20):
  localbench models                          list discovered Ollama models
  localbench benchmarks                      list discovered benchmarks
  localbench run --model M --benchmark B     run one model x one benchmark
  localbench run --model M --all             run one model on all benchmarks
  localbench run --all --all                 run every model on every benchmark
  localbench results [--run RUN_ID]          show a summary or one run's detail
  localbench compare --models A,B,C          leaderboard-style comparison
  localbench inspect RUN_ID                  replay a run's full raw event log
"""

from __future__ import annotations

import asyncio
import signal
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from .benchmark import discover_benchmarks
from .eventbus import read_events
from .ollama.client import OllamaClient, OllamaError
from .runner import run_attempt
from .sandbox import DockerSandbox
from .store import ResultStore
from .ui.live_view import LiveRunView

console = Console()

DEFAULT_BENCHMARKS_DIR = Path(__file__).resolve().parent.parent.parent / "benchmarks"
DEFAULT_RESULTS_DIR = Path.home() / ".localbench" / "results"


def _benchmarks_root(ctx_dir: str | None) -> Path:
    return Path(ctx_dir) if ctx_dir else DEFAULT_BENCHMARKS_DIR


@click.group()
@click.option("--ollama-url", default="http://localhost:11434", help="Ollama server base URL.")
@click.option("--benchmarks-dir", default=None, help="Directory containing benchmark subfolders.")
@click.option("--results-dir", default=None, help="Directory to store run results/logs.")
@click.pass_context
def main(ctx, ollama_url, benchmarks_dir, results_dir):
    """localbench: benchmark local Ollama coding models on realistic agentic tasks."""
    ctx.ensure_object(dict)
    ctx.obj["ollama_url"] = ollama_url
    ctx.obj["benchmarks_dir"] = _benchmarks_root(benchmarks_dir)
    ctx.obj["results_dir"] = Path(results_dir) if results_dir else DEFAULT_RESULTS_DIR


@main.command("models")
@click.pass_context
def list_models(ctx):
    """List models currently available in Ollama (live discovery, nothing hard-coded)."""
    client = OllamaClient(base_url=ctx.obj["ollama_url"])
    try:
        models = asyncio.run(client.list_models())
    except OllamaError as exc:
        console.print(f"[red]{exc}[/red]")
        sys.exit(1)

    if not models:
        console.print("[yellow]No models found in Ollama.[/yellow]")
        return

    table = Table(title="Discovered Ollama models")
    table.add_column("Name")
    table.add_column("Params")
    table.add_column("Quant")
    table.add_column("Size")
    for m in models:
        size = f"{m.size_bytes / 1e9:.1f} GB" if m.size_bytes else "?"
        table.add_row(m.name, m.parameter_size or "?", m.quantization or "?", size)
    console.print(table)


@main.command("benchmarks")
@click.pass_context
def list_benchmarks(ctx):
    """List discovered benchmarks (directory scan; add a folder to add a benchmark)."""
    specs = discover_benchmarks(ctx.obj["benchmarks_dir"])
    if not specs:
        console.print(f"[yellow]No benchmarks found under {ctx.obj['benchmarks_dir']}[/yellow]")
        return
    table = Table(title="Discovered benchmarks")
    table.add_column("ID")
    table.add_column("Name")
    table.add_column("Difficulty")
    table.add_column("Tags")
    for s in specs:
        table.add_row(s.id, s.name, s.difficulty.value if hasattr(s.difficulty, "value") else str(s.difficulty), ", ".join(s.tags))
    console.print(table)


@main.command("run")
@click.option("--model", "models", multiple=True, help="Model name(s) to run. Repeatable.")
@click.option("--all-models", is_flag=True, help="Run every discovered model.")
@click.option("--benchmark", "benchmark_ids", multiple=True, help="Benchmark id(s) to run. Repeatable.")
@click.option("--all-benchmarks", is_flag=True, help="Run every discovered benchmark.")
@click.option("--no-docker", is_flag=True, help="Force the (weaker) local-process sandbox instead of Docker.")
@click.option("--docker-image", default=None, help="Override the sandbox Docker image.")
@click.option("--quiet", is_flag=True, help="Disable the live multi-pane view; print a compact summary per run.")
@click.pass_context
def run(ctx, models, all_models, benchmark_ids, all_benchmarks, no_docker, docker_image, quiet):
    """Run one or more models against one or more benchmarks."""
    ollama_url = ctx.obj["ollama_url"]
    client = OllamaClient(base_url=ollama_url)

    async def resolve_models() -> list[str]:
        if all_models:
            infos = await client.list_models()
            return [m.name for m in infos]
        return list(models)

    try:
        resolved_models = asyncio.run(resolve_models())
    except OllamaError as exc:
        console.print(f"[red]{exc}[/red]")
        sys.exit(1)

    if not resolved_models:
        console.print("[red]No model specified. Use --model NAME (repeatable) or --all-models.[/red]")
        sys.exit(1)

    all_specs = discover_benchmarks(ctx.obj["benchmarks_dir"])
    if all_benchmarks:
        specs = all_specs
    elif benchmark_ids:
        by_id = {s.id: s for s in all_specs}
        missing = [b for b in benchmark_ids if b not in by_id]
        if missing:
            console.print(f"[red]Unknown benchmark id(s): {missing}[/red]")
            sys.exit(1)
        specs = [by_id[b] for b in benchmark_ids]
    else:
        console.print("[red]No benchmark specified. Use --benchmark ID (repeatable) or --all-benchmarks.[/red]")
        sys.exit(1)

    if not asyncio.run(DockerSandbox.check_available()) and not no_docker:
        console.print(
            "[yellow]Docker not detected — falling back to LocalProcessSandbox, "
            "which does NOT provide real isolation (no network/filesystem/resource "
            "confinement beyond a temp directory). Install Docker for real isolation.[/yellow]"
        )

    store = ResultStore(ctx.obj["results_dir"])

    results = []
    for m in resolved_models:
        for spec in specs:
            console.rule(f"[bold]{m}[/bold] x [bold]{spec.name}[/bold]")
            result = _run_one(client, m, spec, store, prefer_docker=not no_docker,
                               docker_image=docker_image, quiet=quiet)
            results.append(result)

    table = Table(title="Run summary")
    table.add_column("Model")
    table.add_column("Benchmark")
    table.add_column("Status")
    table.add_column("Score")
    for r in results:
        style = {"passed": "green", "failed": "red", "error": "red", "timeout": "yellow"}.get(r.status, "white")
        table.add_row(r.model, r.benchmark_id, f"[{style}]{r.status}[/{style}]",
                      f"{r.score_total:.3f}" if r.score_total is not None else "-")
    console.print(table)


def _run_one(client, model, spec, store, *, prefer_docker, docker_image, quiet):
    view = None if quiet else LiveRunView(model, spec.name, spec.difficulty.value)
    live_ctx = view.start() if view else None

    async def _go():
        return await run_attempt(
            model=model, spec=spec, client=client, store=store,
            prefer_docker=prefer_docker, docker_image=docker_image,
            live_subscriber=view,
        )

    result = None
    try:
        result = asyncio.run(_go())
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted.[/yellow]")
        raise
    finally:
        if view:
            view.stop()

    if quiet and result:
        style = {"passed": "green", "failed": "red", "error": "red"}.get(result.status, "white")
        console.print(f"[{style}]{result.status}[/{style}] score={result.score_total}")
    return result


@main.command("results")
@click.option("--run", "run_id", default=None, help="Show detail for a specific run id.")
@click.pass_context
def results_cmd(ctx, run_id):
    """Show run summaries, or full detail for one run."""
    store = ResultStore(ctx.obj["results_dir"])
    if run_id:
        result = store.load_result(run_id)
        if not result:
            console.print(f"[red]No such run: {run_id}[/red]")
            sys.exit(1)
        _print_result_detail(result, store, run_id)
        return

    run_ids = store.list_runs()
    if not run_ids:
        console.print("[yellow]No runs recorded yet.[/yellow]")
        return
    table = Table(title="All runs")
    table.add_column("Run ID")
    table.add_column("Model")
    table.add_column("Benchmark")
    table.add_column("Status")
    table.add_column("Score")
    for rid in run_ids:
        r = store.load_result(rid)
        if not r:
            continue
        flag = " [INTERRUPTED]" if store.is_interrupted(rid) else ""
        style = {"passed": "green", "failed": "red", "error": "red"}.get(r.status, "white")
        table.add_row(rid, r.model, r.benchmark_id, f"[{style}]{r.status}{flag}[/{style}]",
                      f"{r.score_total:.3f}" if r.score_total is not None else "-")
    console.print(table)


def _print_result_detail(result, store, run_id):
    console.print(f"[bold]{run_id}[/bold]")
    console.print(f"  model: {result.model}")
    console.print(f"  benchmark: {result.benchmark_id} ({result.difficulty})")
    console.print(f"  status: {result.status}   score: {result.score_total}")
    console.print(f"  submitted: {result.submitted}   verification_passed: {result.verification_passed}")
    console.print(f"  tests: {result.tests_passed}/{result.tests_total}")
    console.print(f"  iterations: {result.iterations_used}   retries: {result.retries}")
    console.print(f"  duration: {result.duration_s:.1f}s")
    console.print(f"  tool calls: {result.tool_call_counts}")
    if result.native_usage_totals:
        console.print(f"  native usage (from Ollama): {result.native_usage_totals}")
    else:
        console.print("  native usage: not reported by Ollama for this model")
    if result.score_metrics:
        table = Table(title="Score breakdown")
        table.add_column("Metric")
        table.add_column("Value")
        for k, v in result.score_metrics.items():
            table.add_row(k, f"{v:.3f}")
        console.print(table)
    if result.error:
        console.print(f"  [red]error: {result.error}[/red]")


@main.command("compare")
@click.option("--models", default=None, help="Comma-separated model names to compare (default: all).")
@click.option("--benchmark", default=None, help="Restrict comparison to one benchmark id.")
@click.pass_context
def compare(ctx, models, benchmark):
    """Leaderboard-style comparison across recorded runs."""
    store = ResultStore(ctx.obj["results_dir"])
    wanted_models = set(models.split(",")) if models else None

    per_model: dict[str, list] = {}
    for rid in store.list_runs():
        r = store.load_result(rid)
        if not r or r.score_total is None:
            continue
        if wanted_models and r.model not in wanted_models:
            continue
        if benchmark and r.benchmark_id != benchmark:
            continue
        per_model.setdefault(r.model, []).append(r)

    if not per_model:
        console.print("[yellow]No matching runs found.[/yellow]")
        return

    table = Table(title="Leaderboard")
    table.add_column("Model")
    table.add_column("Runs")
    table.add_column("Avg score")
    table.add_column("Pass rate")
    rows = []
    for model, runs in per_model.items():
        avg = sum(r.score_total for r in runs) / len(runs)
        pass_rate = sum(1 for r in runs if r.status == "passed") / len(runs)
        rows.append((model, len(runs), avg, pass_rate))
    for model, n, avg, pass_rate in sorted(rows, key=lambda x: -x[2]):
        table.add_row(model, str(n), f"{avg:.3f}", f"{pass_rate:.0%}")
    console.print(table)


@main.command("inspect")
@click.argument("run_id")
@click.option("--type", "event_type", default=None, help="Filter to one event type.")
@click.pass_context
def inspect(ctx, run_id, event_type):
    """Replay the full raw event log for a run."""
    store = ResultStore(ctx.obj["results_dir"])
    path = store.events_path(run_id)
    if not path.exists():
        console.print(f"[red]No event log for run {run_id}[/red]")
        sys.exit(1)
    for ev in read_events(path):
        if event_type and ev.type.value != event_type:
            continue
        console.print(f"[dim]{ev.seq:>5} {ev.ts:.2f}[/dim] [bold]{ev.type.value}[/bold] {ev.payload}")


if __name__ == "__main__":
    main()
