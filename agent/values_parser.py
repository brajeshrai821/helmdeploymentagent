"""
Parse and validate the YAML produced by the LLM.

The LLM might:
  • wrap YAML in ```yaml ... ``` fences  — we strip them
  • emit prose before the first key      — we skip it
  • forget _release_name / _namespace    — we supply defaults
  • produce an invalid language value    — we raise a clear error

Returns a clean (values_dict, release_name, namespace) triple that is
safe to write to a temp file and pass to `helm lint` / `helm template`.
"""
import re
from typing import Tuple, Dict, Any

import yaml


# ---------------------------------------------------------------------------
# YAML extraction helpers
# ---------------------------------------------------------------------------

def _strip_fences(text: str) -> str:
    """Remove markdown code fences if present."""
    match = re.search(r"```(?:yaml|yml)?\s*(.*?)\s*```", text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return text.strip()


def _find_yaml_start(text: str) -> str:
    """
    Skip any leading prose and return the text from the first YAML
    key (pattern  ^word: ) onwards.
    """
    lines = text.splitlines()
    for i, line in enumerate(lines):
        # A top-level YAML key starts at column 0 with word characters
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*:", line):
            return "\n".join(lines[i:])
    return text


def extract_yaml_text(raw: str) -> str:
    """Best-effort extraction of raw YAML from an LLM response."""
    text = _strip_fences(raw)
    text = _find_yaml_start(text)
    return text


# ---------------------------------------------------------------------------
# Main parser
# ---------------------------------------------------------------------------

def parse(raw_llm_output: str) -> Tuple[Dict[str, Any], str, str]:
    """
    Parse an LLM response into (values_dict, release_name, namespace).

    Raises
    ------
    ValueError  if the YAML is unparseable or missing required fields.
    """
    yaml_text = extract_yaml_text(raw_llm_output)

    try:
        data = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        raise ValueError(f"Could not parse YAML from LLM response: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError(
            "Expected a YAML mapping at the top level, "
            f"got {type(data).__name__}. Raw output:\n{yaml_text[:300]}"
        )

    # ── Extract deploy metadata (not part of the values file) ─────────────
    release_name = str(data.pop("_release_name", "myapp"))
    namespace = str(data.pop("_namespace", "default"))

    # Sanitise release name to a valid DNS label
    release_name = re.sub(r"[^a-z0-9-]", "-", release_name.lower()).strip("-")
    if not release_name:
        release_name = "myapp"

    # ── Validate required fields ───────────────────────────────────────────
    language = data.get("language", "")
    if not language:
        raise ValueError("'language' is required in the generated values.")
    if language not in ("java", "node", "python"):
        raise ValueError(
            f"Invalid language '{language}'. Must be one of: java, node, python."
        )

    image = data.get("image") or {}
    if not image.get("repository"):
        raise ValueError("'image.repository' is required in the generated values.")
    if not image.get("tag"):
        # Provide a safe default rather than crashing
        data.setdefault("image", {})["tag"] = "latest"

    return data, release_name, namespace


# ---------------------------------------------------------------------------
# Human-readable summary
# ---------------------------------------------------------------------------

def summarise(values: Dict[str, Any], release_name: str, namespace: str) -> Dict[str, str]:
    """Return a flat dict of key facts suitable for display."""
    image = values.get("image", {})
    svc = values.get("service", {})
    hpa = values.get("autoscaling", {})
    ing = values.get("ingress", {})
    resources = values.get("resources", {})

    ingress_host = "disabled"
    if ing.get("enabled"):
        hosts = ing.get("hosts", [])
        ingress_host = hosts[0].get("host", "enabled") if hosts else "enabled"

    hpa_info = "disabled"
    if hpa.get("enabled"):
        hpa_info = f"min={hpa.get('minReplicas', 1)} max={hpa.get('maxReplicas', 5)} CPU={hpa.get('targetCPUUtilizationPercentage', 80)}%"

    env_names = [e.get("name", "") for e in values.get("env", [])]

    return {
        "Release":    release_name,
        "Namespace":  namespace,
        "Language":   values.get("language", "?"),
        "Image":      f"{image.get('repository', '?')}:{image.get('tag', '?')}",
        "Replicas":   str(values.get("replicaCount", 1)),
        "Service":    f"{svc.get('type', 'ClusterIP')} :{svc.get('port', 80)} → :{svc.get('targetPort', 8080)}",
        "CPU/Mem":    f"{resources.get('limits', {}).get('cpu', '?')} / {resources.get('limits', {}).get('memory', '?')}",
        "Ingress":    ingress_host,
        "Autoscaling": hpa_info,
        "Env vars":   ", ".join(env_names) if env_names else "none",
    }
