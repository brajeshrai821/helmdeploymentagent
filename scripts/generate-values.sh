#!/usr/bin/env bash
# =============================================================================
# generate-values.sh
#
# Generates a ready-to-use Helm values file for the myapp chart based on the
# chosen language (java | node | python), then prints the helm install command.
#
# Usage:
#   ./scripts/generate-values.sh --language java \
#       --image-repo myregistry.io/myteam/myapp \
#       --image-tag  1.2.3 \
#       [--release-name  my-release]   (default: myapp)
#       [--namespace     my-ns]         (default: default)
#       [--replicas      3]             (default: 1)
#       [--service-type  LoadBalancer]  (default: ClusterIP)
#       [--enable-hpa]                  (flag, enables HPA with language defaults)
#       [--enable-ingress HOST]         (enables ingress for the given hostname)
#       [--ingress-class nginx]         (ingress class name, default: nginx)
#       [--output        path/to/my-values.yaml]  (default: generated-values-<lang>.yaml)
#       [--dry-run]                     (print values to stdout, don't write file)
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CHART_DIR="$(cd "${SCRIPT_DIR}/../helm/myapp" && pwd)"

# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------
LANGUAGE=""
IMAGE_REPO=""
IMAGE_TAG="latest"
RELEASE_NAME="myapp"
NAMESPACE="default"
REPLICAS=""
SERVICE_TYPE=""
ENABLE_HPA=false
ENABLE_INGRESS=false
INGRESS_HOST=""
INGRESS_CLASS="nginx"
OUTPUT_FILE=""
DRY_RUN=false

# ---------------------------------------------------------------------------
# Help
# ---------------------------------------------------------------------------
usage() {
  grep '^#' "$0" | grep -v '#!/' | sed 's/^# \{0,2\}//'
  exit 0
}

# ---------------------------------------------------------------------------
# Parse arguments
# ---------------------------------------------------------------------------
while [[ $# -gt 0 ]]; do
  case "$1" in
    --language)       LANGUAGE="${2}";       shift 2 ;;
    --image-repo)     IMAGE_REPO="${2}";     shift 2 ;;
    --image-tag)      IMAGE_TAG="${2}";      shift 2 ;;
    --release-name)   RELEASE_NAME="${2}";   shift 2 ;;
    --namespace)      NAMESPACE="${2}";      shift 2 ;;
    --replicas)       REPLICAS="${2}";       shift 2 ;;
    --service-type)   SERVICE_TYPE="${2}";   shift 2 ;;
    --enable-hpa)     ENABLE_HPA=true;       shift   ;;
    --enable-ingress) ENABLE_INGRESS=true; INGRESS_HOST="${2}"; shift 2 ;;
    --ingress-class)  INGRESS_CLASS="${2}";  shift 2 ;;
    --output)         OUTPUT_FILE="${2}";    shift 2 ;;
    --dry-run)        DRY_RUN=true;          shift   ;;
    -h|--help)        usage ;;
    *) echo "Unknown argument: $1" >&2; usage ;;
  esac
done

# ---------------------------------------------------------------------------
# Validate
# ---------------------------------------------------------------------------
if [[ -z "$LANGUAGE" ]]; then
  echo "ERROR: --language is required (java | node | python)" >&2
  exit 1
fi

case "$LANGUAGE" in
  java|node|python) ;;
  *) echo "ERROR: unsupported language '${LANGUAGE}'. Choose java, node, or python." >&2; exit 1 ;;
esac

OVERLAY_FILE="${CHART_DIR}/values-${LANGUAGE}.yaml"
if [[ ! -f "$OVERLAY_FILE" ]]; then
  echo "ERROR: overlay file not found: ${OVERLAY_FILE}" >&2
  exit 1
fi

# ---------------------------------------------------------------------------
# Language-specific defaults (mirrors the overlay files)
# ---------------------------------------------------------------------------
case "$LANGUAGE" in
  java)
    DEFAULT_REPO="myreferencejava"
    DEFAULT_REPLICAS=1
    DEFAULT_CPU_LIMIT="1000m"
    DEFAULT_MEM_LIMIT="1Gi"
    DEFAULT_CPU_REQUEST="250m"
    DEFAULT_MEM_REQUEST="512Mi"
    DEFAULT_HEALTH_DELAY=60
    DEFAULT_HPA_MAX=5
    DEFAULT_HPA_CPU=70
    EXTRA_ENV='
  - name: JAVA_OPTS
    value: "-XX:+UseContainerSupport -XX:MaxRAMPercentage=75.0"
  - name: SERVER_PORT
    value: "8080"'
    ;;
  node)
    DEFAULT_REPO="myreferencenode"
    DEFAULT_REPLICAS=1
    DEFAULT_CPU_LIMIT="500m"
    DEFAULT_MEM_LIMIT="256Mi"
    DEFAULT_CPU_REQUEST="100m"
    DEFAULT_MEM_REQUEST="128Mi"
    DEFAULT_HEALTH_DELAY=15
    DEFAULT_HPA_MAX=10
    DEFAULT_HPA_CPU=80
    EXTRA_ENV='
  - name: NODE_ENV
    value: "production"
  - name: PORT
    value: "8080"'
    ;;
  python)
    DEFAULT_REPO="myreferencepython"
    DEFAULT_REPLICAS=1
    DEFAULT_CPU_LIMIT="500m"
    DEFAULT_MEM_LIMIT="256Mi"
    DEFAULT_CPU_REQUEST="100m"
    DEFAULT_MEM_REQUEST="128Mi"
    DEFAULT_HEALTH_DELAY=20
    DEFAULT_HPA_MAX=8
    DEFAULT_HPA_CPU=80
    EXTRA_ENV='
  - name: PYTHONUNBUFFERED
    value: "1"
  - name: PORT
    value: "8080"'
    ;;
esac

# Apply CLI overrides over defaults
FINAL_REPO="${IMAGE_REPO:-$DEFAULT_REPO}"
FINAL_REPLICAS="${REPLICAS:-$DEFAULT_REPLICAS}"
FINAL_SVC_TYPE="${SERVICE_TYPE:-ClusterIP}"

# ---------------------------------------------------------------------------
# Build the generated values YAML
# ---------------------------------------------------------------------------
generate_values() {
cat <<YAML
# =============================================================================
# Auto-generated values for myapp Helm chart
# Language : ${LANGUAGE}
# Generated: $(date -u '+%Y-%m-%dT%H:%M:%SZ')
#
# Deploy with:
#   helm upgrade --install ${RELEASE_NAME} ${CHART_DIR} \\
#       -f <this-file> \\
#       --namespace ${NAMESPACE} --create-namespace
# =============================================================================

language: ${LANGUAGE}

replicaCount: ${FINAL_REPLICAS}

image:
  repository: ${FINAL_REPO}
  tag: "${IMAGE_TAG}"
  pullPolicy: IfNotPresent

containerPort: 8080

service:
  type: ${FINAL_SVC_TYPE}
  port: 80
  targetPort: 8080

resources:
  limits:
    cpu: "${DEFAULT_CPU_LIMIT}"
    memory: "${DEFAULT_MEM_LIMIT}"
  requests:
    cpu: "${DEFAULT_CPU_REQUEST}"
    memory: "${DEFAULT_MEM_REQUEST}"

healthCheck:
  path: /actuator/health
  initialDelaySeconds: ${DEFAULT_HEALTH_DELAY}
  periodSeconds: 10
  timeoutSeconds: 5
  failureThreshold: 3
  successThreshold: 1

env:${EXTRA_ENV}

YAML

# HPA block
if [[ "$ENABLE_HPA" == "true" ]]; then
cat <<YAML
autoscaling:
  enabled: true
  minReplicas: 1
  maxReplicas: ${DEFAULT_HPA_MAX}
  targetCPUUtilizationPercentage: ${DEFAULT_HPA_CPU}

YAML
else
cat <<YAML
autoscaling:
  enabled: false

YAML
fi

# Ingress block
if [[ "$ENABLE_INGRESS" == "true" ]]; then
cat <<YAML
ingress:
  enabled: true
  className: "${INGRESS_CLASS}"
  annotations:
    nginx.ingress.kubernetes.io/rewrite-target: /
  hosts:
    - host: ${INGRESS_HOST}
      paths:
        - path: /
          pathType: Prefix
  tls: []

YAML
else
cat <<YAML
ingress:
  enabled: false

YAML
fi

# Java-specific Prometheus annotations
if [[ "$LANGUAGE" == "java" ]]; then
cat <<YAML
podAnnotations:
  prometheus.io/scrape: "true"
  prometheus.io/path: "/actuator/prometheus"
  prometheus.io/port: "8080"
YAML
fi
}

# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
if [[ "$DRY_RUN" == "true" ]]; then
  generate_values
  exit 0
fi

if [[ -z "$OUTPUT_FILE" ]]; then
  OUTPUT_FILE="${SCRIPT_DIR}/../generated-values-${LANGUAGE}.yaml"
fi

generate_values > "$OUTPUT_FILE"

ABS_OUTPUT="$(cd "$(dirname "$OUTPUT_FILE")" && pwd)/$(basename "$OUTPUT_FILE")"
ABS_CHART="$(cd "$CHART_DIR" && pwd)"

echo ""
echo "Generated: ${ABS_OUTPUT}"
echo ""
echo "Deploy command:"
echo "  helm upgrade --install ${RELEASE_NAME} ${ABS_CHART} \\"
echo "      -f ${ABS_OUTPUT} \\"
echo "      --namespace ${NAMESPACE} --create-namespace"
echo ""
echo "Dry-run (template preview):"
echo "  helm template ${RELEASE_NAME} ${ABS_CHART} \\"
echo "      -f ${ABS_OUTPUT} \\"
echo "      --namespace ${NAMESPACE}"
echo ""
