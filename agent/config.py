import os
from pathlib import Path

ROOT_DIR = Path(__file__).parent.parent
CHART_DIR = str(ROOT_DIR / "helm" / "myapp")

# Ollama connection
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("HELM_AGENT_MODEL", "llama3.2")

# How many times the agent will ask the LLM to self-correct before giving up
MAX_FIX_RETRIES = 3

# Ollama generation options — low temperature for deterministic YAML
OLLAMA_OPTIONS = {
    "temperature": 0.1,
    "top_p": 0.9,
    "num_predict": 2048,
}
