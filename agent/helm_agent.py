#!/usr/bin/env python3
"""
helm_agent.py — Helm Deployment Agent powered by Ollama

Run:
    python agent/helm_agent.py

Optional env vars:
    HELM_AGENT_MODEL   Ollama model to use   (default: llama3.2)
    OLLAMA_HOST        Ollama server address  (default: http://localhost:11434)

Optional CLI flags:
    --model  <name>    Override the Ollama model
    --list-models      Print locally available Ollama models and exit
"""
import argparse
import sys
import textwrap
from typing import List, Dict, Any

import yaml
from rich import box
from rich.columns import Columns
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.rule import Rule
from rich.syntax import Syntax
from rich.table import Table

from . import config
from . import ollama_client
from . import helm_runner
from . import values_parser
from .prompts import SYSTEM_PROMPT, FEW_SHOT_MESSAGES, FIX_PROMPT_TEMPLATE

console = Console()


# ---------------------------------------------------------------------------
# Banner
# ---------------------------------------------------------------------------

BANNER = """
[bold cyan]  ██╗  ██╗███████╗██╗     ███╗   ███╗[/]  [bold yellow]AGENT[/]
[bold cyan]  ██║  ██║██╔════╝██║     ████╗ ████║[/]
[bold cyan]  ███████║█████╗  ██║     ██╔████╔██║[/]  [dim]Powered by Ollama[/]
[bold cyan]  ██╔══██║██╔══╝  ██║     ██║╚██╔╝██║[/]  [dim]Chart: myapp[/]
[bold cyan]  ██║  ██║███████╗███████╗██║ ╚═╝ ██║[/]
[bold cyan]  ╚═╝  ╚═╝╚══════╝╚══════╝╚═╝     ╚═╝[/]
"""


# ---------------------------------------------------------------------------
# Conversation state
# ---------------------------------------------------------------------------

class HelmAgent:
    """
    Maintains a multi-turn conversation with Ollama so that
    self-correction context is preserved across retries.
    """

    def __init__(self, model: str):
        self.model = model
        self._history: List[Dict[str, str]] = []

    # ── private ──────────────────────────────────────────────────────────

    def _build_messages(self) -> List[Dict[str, str]]:
        return (
            [{"role": "system", "content": SYSTEM_PROMPT}]
            + FEW_SHOT_MESSAGES
            + self._history
        )

    def _ask(self, user_content: str) -> str:
        self._history.append({"role": "user", "content": user_content})
        reply = ollama_client.chat(self._build_messages(), model=self.model)
        self._history.append({"role": "assistant", "content": reply})
        return reply

    def reset(self):
        """Clear conversation history (between deployments)."""
        self._history.clear()

    # ── public ───────────────────────────────────────────────────────────

    def generate_values(self, user_prompt: str) -> str:
        """Send the initial deployment request and return the raw LLM reply."""
        self.reset()
        return self._ask(user_prompt)

    def request_fix(self, error_type: str, error_message: str, failed_yaml: str) -> str:
        """Ask the model to fix a broken values YAML."""
        fix_prompt = FIX_PROMPT_TEMPLATE.format(
            error_type=error_type,
            error_message=error_message,
            failed_yaml=failed_yaml,
        )
        return self._ask(fix_prompt)


# ---------------------------------------------------------------------------
# UI helpers
# ---------------------------------------------------------------------------

def _print_summary(summary: Dict[str, str]):
    table = Table(box=box.ROUNDED, show_header=False, border_style="cyan")
    table.add_column("Key", style="bold cyan", no_wrap=True)
    table.add_column("Value", style="white")
    for k, v in summary.items():
        table.add_row(k, v)
    console.print(table)


def _print_step(icon: str, text: str):
    console.print(f"  {icon}  {text}")


def _ok(text: str):
    _print_step("[bold green]✓[/]", text)


def _fail(text: str):
    _print_step("[bold red]✗[/]", text)


def _info(text: str):
    _print_step("[bold yellow]→[/]", text)


def _show_yaml(yaml_str: str, title: str = "Generated values"):
    syntax = Syntax(yaml_str, "yaml", theme="monokai", line_numbers=True)
    console.print(Panel(syntax, title=f"[bold]{title}[/]", border_style="dim"))


def _show_manifests(rendered: str):
    """Show a condensed summary of rendered Kubernetes resources."""
    resources = []
    for line in rendered.splitlines():
        if line.startswith("kind:"):
            resources.append(line.replace("kind:", "").strip())
    if resources:
        console.print(
            Panel(
                "\n".join(f"  [cyan]•[/] {r}" for r in resources),
                title="[bold]Kubernetes resources that will be created[/]",
                border_style="green",
            )
        )


# ---------------------------------------------------------------------------
# Core agent loop — one deployment request
# ---------------------------------------------------------------------------

def _process_request(agent: HelmAgent, user_prompt: str) -> bool:
    """
    Run the full generate → validate → lint → dry-run → confirm → deploy cycle.
    Returns True if a deployment was attempted, False if the user cancelled.
    """

    # ── Step 1: Generate values ───────────────────────────────────────────
    console.print()
    with console.status("[bold cyan]Asking Ollama to generate Helm values…[/]"):
        raw_reply = agent.generate_values(user_prompt)

    # ── Step 2: Parse / self-correct loop ─────────────────────────────────
    values: Dict[str, Any] | None = None
    release_name = "myapp"
    namespace = "default"
    current_yaml_text = values_parser.extract_yaml_text(raw_reply)
    current_raw = raw_reply

    for attempt in range(1, config.MAX_FIX_RETRIES + 2):  # +2 so first pass is attempt 1
        # ── 2a: YAML parse ────────────────────────────────────────────────
        try:
            values, release_name, namespace = values_parser.parse(current_raw)
            current_yaml_text = yaml.dump(values, default_flow_style=False)
        except ValueError as exc:
            if attempt > config.MAX_FIX_RETRIES:
                _fail(f"Could not produce valid YAML after {config.MAX_FIX_RETRIES} retries.")
                console.print(f"[dim]Last error: {exc}[/]")
                return False
            _fail(f"YAML parse error (attempt {attempt}): {exc}")
            with console.status("[yellow]Asking Ollama to fix the YAML…[/]"):
                current_raw = agent.request_fix(
                    "YAML parse error", str(exc), current_yaml_text
                )
            current_yaml_text = values_parser.extract_yaml_text(current_raw)
            continue

        # ── 2b: Show summary ──────────────────────────────────────────────
        console.print()
        _ok("[bold green]Values generated successfully[/]")
        _print_summary(values_parser.summarise(values, release_name, namespace))

        # ── 2c: Optionally show full YAML ─────────────────────────────────
        if Confirm.ask("\n  Show full generated values YAML?", default=False):
            _show_yaml(current_yaml_text)

        # ── 2d: Helm lint ─────────────────────────────────────────────────
        console.print()
        with helm_runner.TempValuesFile(values) as vf:
            with console.status("[bold cyan]Running helm lint…[/]"):
                lint_ok, lint_out = helm_runner.lint(vf)

            if not lint_ok:
                _fail("helm lint failed")
                console.print(Panel(lint_out, title="lint errors", border_style="red"))
                if attempt > config.MAX_FIX_RETRIES:
                    _fail(f"Lint still failing after {config.MAX_FIX_RETRIES} retries. Aborting.")
                    return False
                with console.status("[yellow]Asking Ollama to fix lint errors…[/]"):
                    current_raw = agent.request_fix("helm lint", lint_out, current_yaml_text)
                current_yaml_text = values_parser.extract_yaml_text(current_raw)
                continue

            _ok("helm lint [green]passed[/]")

            # ── 2e: Helm template (dry-run) ───────────────────────────────
            with console.status("[bold cyan]Running helm template (dry-run)…[/]"):
                tpl_ok, tpl_out = helm_runner.template(vf, release_name, namespace)

            if not tpl_ok:
                _fail("helm template failed")
                console.print(Panel(tpl_out, title="template errors", border_style="red"))
                if attempt > config.MAX_FIX_RETRIES:
                    _fail(f"Template still failing after {config.MAX_FIX_RETRIES} retries. Aborting.")
                    return False
                with console.status("[yellow]Asking Ollama to fix template errors…[/]"):
                    current_raw = agent.request_fix("helm template", tpl_out, current_yaml_text)
                current_yaml_text = values_parser.extract_yaml_text(current_raw)
                continue

            _ok("helm template (dry-run) [green]passed[/]")
            _show_manifests(tpl_out)

            # ── 2f: Confirm and deploy ────────────────────────────────────
            console.print()
            console.print(
                f"  Release  : [bold]{release_name}[/]\n"
                f"  Namespace: [bold]{namespace}[/]\n"
            )
            deploy = Confirm.ask(
                "  [bold yellow]Deploy now?[/] (helm upgrade --install)",
                default=False,
            )
            if not deploy:
                _info("Deployment skipped. You can deploy manually with:")
                console.print(
                    f"  [dim]helm upgrade --install {release_name} {config.CHART_DIR} "
                    f"\\\n      -f <your-values.yaml> --namespace {namespace} "
                    f"--create-namespace[/]\n"
                )
                return False

            # ── 2g: Deploy ────────────────────────────────────────────────
            console.print()
            with console.status("[bold cyan]Deploying…[/]"):
                install_ok, install_out = helm_runner.install(vf, release_name, namespace)

            if install_ok:
                _ok(f"[bold green]Deployed![/]  Release '{release_name}' is live in namespace '{namespace}'.")
                _info("Check status with:")
                console.print(
                    f"  [dim]helm status {release_name} --namespace {namespace}[/]\n"
                    f"  [dim]kubectl get pods --namespace {namespace}[/]\n"
                )
            else:
                _fail("helm upgrade --install failed:")
                console.print(Panel(install_out, title="deploy error", border_style="red"))

            return True

    return False  # exhausted retries without a clean exit


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Helm Deployment Agent — describe what to deploy in plain English.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            Examples
            --------
              python -m agent.helm_agent
              python -m agent.helm_agent --model mistral
              python -m agent.helm_agent --list-models
        """),
    )
    parser.add_argument("--model", default=None, help="Ollama model to use (overrides HELM_AGENT_MODEL env var)")
    parser.add_argument("--list-models", action="store_true", help="List locally available Ollama models and exit")
    args = parser.parse_args()

    model = args.model or config.OLLAMA_MODEL

    # ── list-models shortcut ──────────────────────────────────────────────
    if args.list_models:
        models = ollama_client.list_local_models()
        if models:
            console.print("[bold]Locally available Ollama models:[/]")
            for m in models:
                console.print(f"  [cyan]•[/] {m}")
        else:
            console.print("[yellow]No models found or Ollama is not running.[/]")
        sys.exit(0)

    # ── Banner ────────────────────────────────────────────────────────────
    console.print(BANNER)
    console.print(
        Panel(
            f"[bold]Model:[/] [cyan]{model}[/]   "
            f"[bold]Ollama:[/] [cyan]{config.OLLAMA_HOST}[/]   "
            f"[bold]Chart:[/] [cyan]{config.CHART_DIR}[/]",
            border_style="cyan",
        )
    )

    # ── Pre-flight: check Ollama connectivity ─────────────────────────────
    console.print()
    with console.status("[cyan]Checking Ollama connection…[/]"):
        available_models = ollama_client.list_local_models()

    if not available_models:
        console.print(
            Panel(
                "[red]Cannot reach Ollama.[/]\n\n"
                "Make sure Ollama is running:\n"
                "  [bold]ollama serve[/]\n\n"
                f"Then pull the model if needed:\n"
                f"  [bold]ollama pull {model}[/]",
                title="Connection error",
                border_style="red",
            )
        )
        sys.exit(1)

    if not ollama_client.is_model_available(model):
        console.print(
            Panel(
                f"[yellow]Model '[bold]{model}[/]' is not downloaded yet.[/]\n\n"
                f"Pull it with:  [bold]ollama pull {model}[/]\n\n"
                f"Available models:\n"
                + "\n".join(f"  • {m}" for m in available_models),
                title="Model not found",
                border_style="yellow",
            )
        )
        sys.exit(1)

    _ok(f"Ollama connected  •  model: [bold]{model}[/]  •  {len(available_models)} model(s) available")

    # ── Main interactive loop ─────────────────────────────────────────────
    agent = HelmAgent(model=model)

    console.print()
    console.print(Rule("[dim]Type your deployment request below. Type [bold]exit[/] to quit.[/]"))
    console.print()
    console.print(
        "[dim]Example prompts:\n"
        "  • Deploy my Java payment service, image payments:1.2.0, 2 replicas\n"
        "  • Node.js API at api.company.com, image user-api:v3, staging namespace\n"
        "  • Python ML service ml-model:latest needs 2 GB RAM, auto-scale 2–8 pods\n[/]"
    )

    while True:
        console.print()
        try:
            user_input = Prompt.ask("[bold cyan]What do you want to deploy?[/]")
        except (KeyboardInterrupt, EOFError):
            console.print("\n[dim]Bye![/]")
            break

        user_input = user_input.strip()
        if not user_input:
            continue
        if user_input.lower() in ("exit", "quit", "q", "bye"):
            console.print("[dim]Bye![/]")
            break

        _process_request(agent, user_input)

        console.print()
        another = Confirm.ask("  Deploy another application?", default=True)
        if not another:
            console.print("[dim]Bye![/]")
            break


if __name__ == "__main__":
    main()
