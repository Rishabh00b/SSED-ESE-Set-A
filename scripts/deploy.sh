#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
kubectl apply -f k8s/00-namespace.yaml
kubectl apply -f k8s/01-configmap.yaml -f k8s/02-secret.yaml -f k8s/03-database-pvc.yaml -f k8s/04-database.yaml
kubectl -n bookstore rollout status deployment/db --timeout=240s
kubectl apply -f k8s/05-backend.yaml -f k8s/06-frontend.yaml
kubectl -n bookstore rollout status deployment/backend --timeout=240s
kubectl -n bookstore rollout status deployment/frontend --timeout=240s
make_config() {
  kubectl -n bookstore create configmap "$1" --from-file="$2" --dry-run=client -o yaml | kubectl apply -f -
}
make_config prometheus-config prometheus/prometheus.yml
make_config grafana-datasource grafana/datasource.yaml
make_config grafana-provider grafana/dashboards.yaml
make_config grafana-alerting grafana/alerting.yaml
make_config grafana-dashboard grafana/dashboard.json
kubectl apply -f monitoring/
for dep in prometheus kube-state-metrics grafana; do
  kubectl -n bookstore rollout status deployment/"$dep" --timeout=300s
done
kubectl -n bookstore get pods,svc,pvc
