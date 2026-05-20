# Helm Deployment Agent

An AI-powered deployment assistant that turns plain-English requests into fully-validated Kubernetes deployments — **no Helm knowledge required**.

You describe what you want to deploy in natural language. The agent calls a local [Ollama](https://ollama.com) LLM, generates a Helm values file for your language (Java / Node.js / Python), runs `helm lint` and `helm template` automatically, self-corrects any errors, and deploys on your confirmation.

```
"Deploy my Java payment service, image payments:1.2.0, 3 replicas"
                         ↓ Ollama (local LLM)
              generates values-payments.yaml
                         ↓ helm lint      ✓
                         ↓ helm template  ✓  (dry-run preview)
                         ↓ your confirm
              helm upgrade --install  →  running in Kubernetes
```

> **No Helm knowledge needed.** You only need to know your image name/tag and a few deployment details.

---

---

## Table of Contents

1. [Prerequisites](#1-prerequisites)
2. [Repository layout](#2-repository-layout)
3. [Setup](#3-setup)
4. [Running the AI Agent](#4-running-the-ai-agent)
5. [Agent walkthrough](#5-agent-walkthrough)
6. [Example prompts — all scenarios](#6-example-prompts--all-scenarios)
7. [Agent CLI flags](#7-agent-cli-flags)
8. [Using the shell script instead](#8-using-the-shell-script-instead)
9. [Using the Helm chart directly](#9-using-the-helm-chart-directly)
10. [Language defaults reference](#10-language-defaults-reference)
11. [Architecture](#11-architecture)
12. [Troubleshooting](#12-troubleshooting)

---

## 1. Prerequisites

| Tool | Version | Install |
|---|---|---|
| Python | ≥ 3.10 | `brew install python` |
| Helm | ≥ 3.x | `brew install helm` |
| Ollama | any | [ollama.com/download](https://ollama.com/download) |
| kubectl | any | `brew install kubectl` (only needed for actual deploys) |
| A Kubernetes cluster | — | Docker Desktop / minikube / any cloud cluster |

Pull a model before the first run (one-time, ~4 GB):

```bash
ollama pull llama3.2
```

> Any instruction-following model works — `mistral`, `llama3.1`, `codellama`, `phi3`, etc.
> Larger models produce more accurate YAML; `llama3.2` is a good default.

---

## 2. Repository layout

```
helmdeploymentagent/
│
├── agent/                          ← AI Agent (Python)
│   ├── helm_agent.py               #   entry point / interactive CLI
│   ├── prompts.py                  #   system prompt + 5 few-shot examples
│   ├── ollama_client.py            #   Ollama REST API wrapper
│   ├── values_parser.py            #   LLM output parser & validator
│   ├── helm_runner.py              #   helm lint / template / install wrappers
│   └── config.py                   #   model name, chart path, retry count
│
├── helm/myapp/                     ← Generic Helm chart
│   ├── Chart.yaml
│   ├── values.yaml                 #   base defaults (all languages)
│   ├── values-java.yaml            #   Java / Spring Boot overlay
│   ├── values-node.yaml            #   Node.js / Express overlay
│   ├── values-python.yaml          #   Python / FastAPI overlay
│   └── templates/
│       ├── _helpers.tpl
│       ├── deployment.yaml
│       ├── service.yaml
│       ├── serviceaccount.yaml
│       ├── ingress.yaml
│       ├── hpa.yaml
│       ├── configmap.yaml
│       └── NOTES.txt
│
├── scripts/
│   └── generate-values.sh          ← Non-AI script (CLI flags → values file)
│
├── examples/
│   └── prompts.txt                 ← Ready-to-use example prompts
│
├── requirements.txt
└── .venv/                          ← Python virtual environment (gitignored)
```

---

## 3. Setup

```bash
# Clone / navigate to the repo
cd /Users/brai/mygithub/helmdeploymentagent

# Create the Python virtual environment (one-time)
python3 -m venv .venv

# Activate it  ← do this every terminal session
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Start Ollama in a separate terminal (if not already running)
ollama serve

# Pull the default model (one-time, ~4 GB)
ollama pull llama3.2
```

---

## 4. Running the AI Agent

```bash
# Activate the venv first
source .venv/bin/activate

# Start the agent (uses llama3.2 by default)
python -m agent.helm_agent

# Use a different model
python -m agent.helm_agent --model mistral
python -m agent.helm_agent --model llama3.1:8b
python -m agent.helm_agent --model codellama

# See what models you have locally
python -m agent.helm_agent --list-models
```

> **Environment variables** — set these instead of CLI flags if you prefer:
> ```bash
> export HELM_AGENT_MODEL=mistral
> export OLLAMA_HOST=http://localhost:11434   # default
> python -m agent.helm_agent
> ```

---

## 5. Agent walkthrough

When you start the agent you will see:

```
  ██╗  ██╗███████╗██╗     ███╗   ███╗  AGENT
  ...

  Model: llama3.2   Ollama: http://localhost:11434   Chart: .../helm/myapp

  ✓  Ollama connected  •  model: llama3.2

  ─── Type your deployment request below. Type exit to quit. ────────────────

  Example prompts:
    • Deploy my Java payment service, image payments:1.2.0, 2 replicas
    • Node.js API at api.company.com, image user-api:v3, staging namespace
    • Python ML service ml-model:latest needs 2 GB RAM, auto-scale 2–8 pods

What do you want to deploy? >
```

**What happens after you type a prompt:**

```
Step 1  → Asking Ollama to generate Helm values…
Step 2  ✓ Values generated successfully
           ┌──────────────────────────────────────────────┐
           │ Release     payments-svc                      │
           │ Namespace   default                           │
           │ Language    java                              │
           │ Image       payments-svc:2.1.0               │
           │ Replicas    3                                 │
           │ Service     ClusterIP :80 → :8080             │
           │ CPU/Mem     1000m / 1Gi                       │
           │ Ingress     disabled                          │
           │ Autoscaling disabled                          │
           │ Env vars    JAVA_OPTS, SERVER_PORT            │
           └──────────────────────────────────────────────┘

        Show full generated values YAML? [y/N]

Step 3  ✓ helm lint passed
Step 4  ✓ helm template (dry-run) passed
           • ServiceAccount
           • Service
           • Deployment

        Release  : payments-svc
        Namespace: default

        Deploy now? (helm upgrade --install) [y/N]

Step 5  ✓ Deployed!  Release 'payments-svc' is live in namespace 'default'.
        → Check status with:
            helm status payments-svc --namespace default
            kubectl get pods --namespace default
```

**Self-correction:** If `helm lint` or `helm template` fails, the agent automatically sends the error back to the LLM and asks it to fix the values. It retries up to **3 times** before giving up.

---

## 6. Example prompts — all scenarios

Copy any of these as-is into the agent prompt. All are tested with `llama3.2`.

---

### Java / Spring Boot

#### Minimal — image and language only
```
Deploy my Java app. Image is myapp:1.0.0
```

#### Multiple replicas
```
Deploy my payment service. It is a Java Spring Boot app.
Image is payments-svc:2.1.0. I need 3 replicas.
```

#### Private registry image
```
Deploy Java backend, image myregistry.io/myteam/backend-api:rc-20240510,
2 replicas, namespace staging.
```

#### Environment variables
```
Java order service in production namespace. Image is orders-api:3.0.0.
Set DATABASE_URL to jdbc:postgresql://db:5432/orders.
```

#### Secret reference (database password)
```
Deploy our Java order service to the production namespace.
Image is orders-api:3.0.0.
It needs DATABASE_URL set to jdbc:postgresql://db:5432/orders
and DB_PASSWORD should come from a Kubernetes secret called db-secret under key password.
```

#### Ingress + autoscaling
```
Java notification service, image notifications:latest.
Expose it via ingress at notifications.internal.company.com.
2 replicas, auto-scale up to 5 pods when CPU exceeds 70%.
```

#### High memory (e.g. large heap)
```
Java data processing service, image data-processor:2.0.0.
It needs 4 GB of memory and 2 CPU cores. Namespace: batch.
```

---

### Node.js / Express

#### Basic deploy
```
Deploy my Node.js app. Image is my-node-app:latest.
```

#### Public ingress
```
I have a Node.js REST API. Image is myregistry.io/user-api:v1.5.
It should be reachable at api.company.com.
```

#### LoadBalancer for quick external access
```
Quick deploy Node.js app frontend:latest.
Expose it directly as a LoadBalancer so I can hit it from outside the cluster.
```

#### Staging with env vars
```
Node.js microservice called email-sender, image email-svc:0.9.2, staging namespace.
It needs SMTP_HOST=smtp.sendgrid.net and SMTP_PORT=587. Deploy with 2 replicas.
```

#### Custom CPU/memory
```
Node.js API gateway, image api-gw:2.0.0.
It needs 800m CPU request and 1500m CPU limit, 512Mi memory.
Expose it via LoadBalancer on port 80.
Set UPSTREAM_URL to http://backend:8080 and LOG_LEVEL to info.
```

#### Autoscaling for high-traffic API
```
Node.js API, image traffic-api:3.1.0. Auto-scale between 3 and 20 pods
when CPU exceeds 75%. Expose at traffic.company.com with nginx ingress.
```

---

### Python / FastAPI

#### Basic deploy
```
Deploy my Python FastAPI service. Image is my-python-app:latest.
```

#### ML inference with extra memory
```
Deploy my Python ML inference service. Image is ml-service:v2.0.
It needs 2 GB of memory and should auto-scale between 2 and 8 pods
when CPU exceeds 60%.
```

#### FastAPI with ingress and secret
```
Python FastAPI app, image data-api:1.1.0, namespace analytics.
Expose it at data.mycompany.io using nginx ingress.
It needs REDIS_URL=redis://cache:6379 and the API key from a secret
called api-keys under key token.
```

#### Background worker (no ingress, minimal resources)
```
Deploy Python service called worker, image task-worker:stable.
It processes background jobs so it does not need a public endpoint.
Give it 512 MB RAM and 1 replica for now.
```

#### GPU/high-memory ML model serving
```
Python model-serving API, image llm-server:v1.0, namespace ml-prod.
It needs 8 GB memory and 2 CPU cores.
Set MODEL_PATH=/models/gpt-j and DEVICE=cpu.
Auto-scale between 1 and 4 pods.
```

---

### Cross-cutting scenarios

#### Multiple environment variables
```
Java Spring Boot app, image config-service:1.5.0.
Set these env vars:
  SPRING_PROFILES_ACTIVE=production
  CONFIG_SERVER_URI=http://config-server:8888
  EUREKA_CLIENT_SERVICEURL=http://eureka:8761/eureka
```

#### Multiple secrets
```
Node.js service, image auth-service:2.0.0.
JWT_SECRET from secret jwt-keys key secret,
DB_PASSWORD from secret db-creds key password,
OAUTH_CLIENT_SECRET from secret oauth key client-secret.
```

#### Specific namespace + ingress with TLS annotation
```
Python API, image secure-api:1.0.0, namespace production.
Expose at api.mycompany.com with nginx ingress.
Add annotation: nginx.ingress.kubernetes.io/ssl-redirect=true
```

#### Re-deploy with a new image tag (rolling update)
```
Update my Java payment service to image payments-svc:2.2.0.
Keep everything else the same: 3 replicas, ClusterIP, default namespace.
```

---

## 7. Agent CLI flags

| Flag | Default | Description |
|---|---|---|
| `--model <name>` | `llama3.2` | Ollama model to use |
| `--list-models` | — | Print locally available models and exit |

**Environment variables:**

| Variable | Default | Description |
|---|---|---|
| `HELM_AGENT_MODEL` | `llama3.2` | Model name (overridden by `--model`) |
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama server URL |

---

## 8. Using the shell script instead

If you prefer a non-AI, flag-driven approach, use `scripts/generate-values.sh`:

```bash
# Java — 3 replicas, custom image
./scripts/generate-values.sh \
    --language     java \
    --image-repo   myregistry.io/myteam/payments-svc \
    --image-tag    2.1.0 \
    --replicas     3 \
    --release-name payments-svc \
    --namespace    production

# Node.js — HPA enabled
./scripts/generate-values.sh \
    --language    node \
    --image-repo  myregistry.io/myteam/user-api \
    --image-tag   v1.5 \
    --enable-hpa

# Python — public ingress
./scripts/generate-values.sh \
    --language       python \
    --image-repo     myregistry.io/myteam/ml-service \
    --image-tag      v2.0 \
    --enable-ingress ml.mycompany.com \
    --ingress-class  nginx

# Just preview the YAML (no file written)
./scripts/generate-values.sh --language java --image-repo foo/bar --dry-run
```

**All flags:**

| Flag | Required | Default | Description |
|---|---|---|---|
| `--language` | **yes** | — | `java` \| `node` \| `python` |
| `--image-repo` | no | language default | Container image repository |
| `--image-tag` | no | `latest` | Container image tag |
| `--release-name` | no | `myapp` | Helm release name |
| `--namespace` | no | `default` | Kubernetes namespace |
| `--replicas` | no | language default | Number of pod replicas |
| `--service-type` | no | `ClusterIP` | `ClusterIP` \| `NodePort` \| `LoadBalancer` |
| `--enable-hpa` | no | off | Enable HorizontalPodAutoscaler |
| `--enable-ingress HOST` | no | off | Enable Ingress for the given hostname |
| `--ingress-class` | no | `nginx` | Ingress class name |
| `--output` | no | `generated-values-<lang>.yaml` | Output file path |
| `--dry-run` | no | off | Print to stdout, no file written |

---

## 9. Using the Helm chart directly

If you want full manual control:

```bash
# Install with a language overlay
helm upgrade --install my-release ./helm/myapp \
    -f helm/myapp/values-java.yaml \
    --set image.repository=myregistry.io/myteam/myapp \
    --set image.tag=1.0.0 \
    --namespace myns --create-namespace

# Override individual values on top of an overlay
helm upgrade --install my-release ./helm/myapp \
    -f helm/myapp/values-node.yaml \
    --set image.repository=myregistry.io/myteam/node-api \
    --set replicaCount=3 \
    --set autoscaling.enabled=true \
    --set autoscaling.maxReplicas=10

# Dry-run preview (no cluster needed)
helm template my-release ./helm/myapp \
    -f helm/myapp/values-python.yaml \
    --set image.repository=myrepo/myapp \
    --namespace myns

# Lint all three language overlays
helm lint ./helm/myapp -f helm/myapp/values-java.yaml   --set image.repository=x
helm lint ./helm/myapp -f helm/myapp/values-node.yaml   --set image.repository=x
helm lint ./helm/myapp -f helm/myapp/values-python.yaml --set image.repository=x

# Uninstall
helm uninstall my-release --namespace myns
```

---

## 10. Language defaults reference

These defaults are applied automatically by both the AI agent and the shell script when you choose a language:

| Setting | Java | Node.js | Python |
|---|---|---|---|
| CPU limit | `1000m` | `500m` | `500m` |
| Memory limit | `1Gi` | `256Mi` | `256Mi` |
| CPU request | `250m` | `100m` | `100m` |
| Memory request | `512Mi` | `128Mi` | `128Mi` |
| `initialDelaySeconds` | 60 s | 15 s | 20 s |
| HPA max replicas | 5 | 10 | 8 |
| HPA CPU target | 70 % | 80 % | 80 % |
| Extra env vars | `JAVA_OPTS`, `SERVER_PORT` | `NODE_ENV=production`, `PORT=8080` | `PYTHONUNBUFFERED=1`, `PORT=8080` |
| Prometheus annotations | yes (`/actuator/prometheus`) | no | no |
| Health check path | `/actuator/health` | `/actuator/health` | `/actuator/health` |

---

## 11. Architecture

```
Developer types plain English
          │
          ▼
┌─────────────────────────────────────────────────────────────────┐
│  helm_agent.py  (interactive CLI)                               │
│                                                                 │
│  1. Build messages:                                             │
│       system prompt (schema + rules)                           │
│     + 5 few-shot examples (prompts.py)                         │
│     + conversation history (for self-correction)               │
│                                                                 │
│  2. ollama_client.py  →  POST /api/chat  →  Ollama (local LLM) │
│                                                                 │
│  3. values_parser.py                                            │
│       • strip markdown fences                                   │
│       • yaml.safe_load                                          │
│       • extract _release_name, _namespace                       │
│       • validate language, image.repository                     │
│                                                                 │
│  4. helm_runner.py                                              │
│       • write temp values file                                  │
│       • helm lint         → error? → back to step 2 (fix loop) │
│       • helm template     → error? → back to step 2 (fix loop) │
│       • show summary to developer                               │
│                                                                 │
│  5. Developer confirms → helm upgrade --install                 │
└─────────────────────────────────────────────────────────────────┘
          │
          ▼
    Kubernetes cluster
```

**Self-correction loop:** If `helm lint` or `helm template` returns an error the agent sends the error message + the broken YAML back to the LLM and asks for a fix. This repeats up to `MAX_FIX_RETRIES = 3` times.

**Files and their roles:**

| File | Role |
|---|---|
| `agent/helm_agent.py` | Interactive CLI, orchestrates the full loop |
| `agent/prompts.py` | System prompt with schema, 5 few-shot examples, fix prompt template |
| `agent/ollama_client.py` | Thin wrapper over Ollama `/api/chat` REST endpoint |
| `agent/values_parser.py` | Extracts YAML from LLM text, strips fences, validates required fields |
| `agent/helm_runner.py` | Runs `helm lint`, `helm template`, `helm upgrade --install` via subprocess |
| `agent/config.py` | Model name, chart path, retry count — change here to tune behaviour |
| `helm/myapp/` | Generic Helm chart supporting all three languages |
| `helm/myapp/values-*.yaml` | Language-specific overlay defaults |
| `scripts/generate-values.sh` | Non-AI shell script alternative |

---

## 12. Troubleshooting

### "Cannot reach Ollama"
```bash
# Start the Ollama server
ollama serve

# Verify it is running
curl http://localhost:11434/api/tags
```

### "Model not found"
```bash
# List what you have
ollama list

# Pull the default model
ollama pull llama3.2

# Or use a model you already have
python -m agent.helm_agent --model mistral
```

### "helm: command not found"
```bash
brew install helm
helm version
```

### Agent keeps failing after 3 retries
- Try a larger model: `--model llama3.1:8b` or `--model mistral`
- Simplify your prompt — split complex requests into smaller ones
- Check that your image name doesn't contain unusual characters

### Deployment fails (helm install error)
- Ensure `kubectl` is connected to a cluster: `kubectl cluster-info`
- Check you have permission to create resources in the namespace
- Review the error shown by the agent and fix manually if needed

### Changing the default model permanently
```bash
# In your shell profile (.zshrc / .bashrc)
export HELM_AGENT_MODEL=mistral
```

### Reset the virtual environment
```bash
rm -rf .venv
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

## Reference projects

| Language | Path | Framework | Port |
|---|---|---|---|
| Java | `../myreferencejava` | Spring Boot 3.2, Maven | 8080 |
| Node.js | `../myreferencenode` | Express 4, Node 20 | 8080 |
| Python | `../myreferencepython` | FastAPI 0.115, uvicorn | 8080 |

All three expose `/actuator/health` for liveness and readiness probes.
