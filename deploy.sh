#!/usr/bin/env bash
# Kurulumun tamamı: k3s (k3d ile) + CNPG operator + notes-app Helm chart
set -euo pipefail
cd "$(dirname "$0")"
CLUSTER=hw

# 0) k3s kümesi: 1 server + 2 agent, NodePort 30080 -> localhost:8080
k3d cluster list "$CLUSTER" >/dev/null 2>&1 || \
  k3d cluster create "$CLUSTER" --servers 1 --agents 2 -p "8080:30080@server:0" --wait

# 1) CloudNativePG operator (Helm)
helm repo add cnpg https://cloudnative-pg.github.io/charts >/dev/null 2>&1 || true
helm repo update cnpg
helm upgrade --install cnpg cnpg/cloudnative-pg \
  --namespace cnpg-system --create-namespace --wait

# 2) Uygulama imajı -> k3s
docker build -t notes-app:1.0.1 ./app
k3d image import notes-app:1.0.1 -c "$CLUSTER"

# 3) Uygulama + PostgreSQL cluster (Helm)
helm upgrade --install notes ./helm/notes-app
kubectl wait --for=condition=Ready cluster/notes-pg --timeout=10m
kubectl rollout status deploy/notes --timeout=5m

kubectl get nodes
kubectl get cluster,pods,svc -o wide
echo "Uygulama: http://localhost:8080"
