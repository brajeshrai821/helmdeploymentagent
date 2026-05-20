"""
Thin wrappers around `helm` CLI commands.

All functions return (success: bool, output: str).
`output` is the combined stdout + stderr of the helm process.
"""
import subprocess
import tempfile
from pathlib import Path
from typing import Tuple, Dict, Any

import yaml

from . import config


# ---------------------------------------------------------------------------
# Low-level helper
# ---------------------------------------------------------------------------

def _run(*args: str) -> Tuple[bool, str]:
    """Execute a helm command and return (success, combined_output)."""
    cmd = ["helm", *args]
    result = subprocess.run(cmd, capture_output=True, text=True)
    output = (result.stdout + result.stderr).strip()
    return result.returncode == 0, output


# ---------------------------------------------------------------------------
# Context manager — temp values file
# ---------------------------------------------------------------------------

class TempValuesFile:
    """
    Writes a values dict to a named temp file.

    Usage:
        with TempValuesFile(values_dict) as path:
            helm_runner.lint(path)
    """

    def __init__(self, values: Dict[str, Any]):
        self._values = values
        self._path: str | None = None

    def __enter__(self) -> str:
        tmp = tempfile.NamedTemporaryFile(
            mode="w",
            suffix="-values.yaml",
            prefix="helm-agent-",
            delete=False,
        )
        yaml.dump(self._values, tmp, default_flow_style=False, allow_unicode=True)
        tmp.flush()
        tmp.close()
        self._path = tmp.name
        return self._path

    def __exit__(self, *_):
        if self._path:
            Path(self._path).unlink(missing_ok=True)
            self._path = None


# ---------------------------------------------------------------------------
# Helm commands
# ---------------------------------------------------------------------------

def lint(values_file: str) -> Tuple[bool, str]:
    """
    Run `helm lint` against the chart with the supplied values file.
    Returns (passed, output).
    """
    return _run("lint", config.CHART_DIR, "-f", values_file)


def template(values_file: str, release_name: str, namespace: str) -> Tuple[bool, str]:
    """
    Render chart templates to stdout (dry-run).
    Returns (success, rendered_yaml_string).
    """
    return _run(
        "template", release_name, config.CHART_DIR,
        "-f", values_file,
        "--namespace", namespace,
    )


def install(values_file: str, release_name: str, namespace: str) -> Tuple[bool, str]:
    """
    Run `helm upgrade --install` (idempotent — creates or upgrades the release).
    Returns (success, output).
    """
    return _run(
        "upgrade", "--install", release_name, config.CHART_DIR,
        "-f", values_file,
        "--namespace", namespace,
        "--create-namespace",
    )


def uninstall(release_name: str, namespace: str) -> Tuple[bool, str]:
    """Remove a deployed release."""
    return _run("uninstall", release_name, "--namespace", namespace)


def status(release_name: str, namespace: str) -> Tuple[bool, str]:
    """Return the status of an installed release."""
    return _run("status", release_name, "--namespace", namespace)
