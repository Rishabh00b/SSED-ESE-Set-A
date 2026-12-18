# Online Bookstore — SSED ESE Set A

Practice implementation for the two 50-mark tasks: containerization/Kubernetes and monitoring with Prometheus/Grafana. The original question paper is preserved in [docs/EXAM.md](docs/EXAM.md).

## Architecture
React/Vite is built into an Nginx image. Nginx forwards relative /api requests to the backend ClusterIP Service. Express connects to PostgreSQL through the db Service DNS. PostgreSQL uses a PVC. Prometheus scrapes application metrics, cAdvisor container metrics via the authorized Kubernetes API proxy, and kube-state-metrics pod readiness. Grafana provisions the dashboard, data source and sustained-error alert.

## Run on a local mock cluster

Requirements: Docker, kubectl, and Minikube or Kind. The manifests use example-only credentials; do not deploy them to production.

```bash
git clone https://github.com/Rishabh00b/SSED-ESE-Set-A.git
cd SSED-ESE-Set-A
minikube start --driver=docker
bash scripts/build-images.sh
minikube image load ghcr.io/rishabh00b/bookstore-frontend:exam
minikube image load ghcr.io/rishabh00b/bookstore-backend:exam
bash scripts/deploy.sh
kubectl -n bookstore get pods,svc,pvc
```

For Kind use `kind create cluster`, then `kind load docker-image ghcr.io/rishabh00b/bookstore-frontend:exam ghcr.io/rishabh00b/bookstore-backend:exam` instead of the Minikube commands.

The frontend is NodePort 30080; optional Ingress requires a controller, and the optional HPA requires Metrics Server. Neither is applied by the script. For reliable browser URLs, open three separate terminals:

```bash
kubectl -n bookstore port-forward svc/frontend 8080:80
kubectl -n bookstore port-forward svc/prometheus 9090:9090
kubectl -n bookstore port-forward svc/grafana 3001:3000
```

| Service | URL while port-forward runs |
|---|---|
| Bookstore | http://localhost:8080 |
| Catalogue | http://localhost:8080/api/books |
| Backend metrics | http://localhost:8080/metrics |
| Prometheus targets | http://localhost:9090/targets |
| Grafana dashboard | http://localhost:3001/d/bookstore-monitoring/online-bookstore-monitoring |
| Grafana alerts | http://localhost:3001/alerting/list |

Grafana mock-only credentials: admin / mock-admin-local-only. Change credentials before sharing any deployment.

## Registry

Image names: `ghcr.io/rishabh00b/bookstore-frontend:exam` and `ghcr.io/rishabh00b/bookstore-backend:exam`.
The workflow attempts to push images to GHCR using its ephemeral token. Check the registry push logs; these names do not prove successful publication. GHCR packages may initially be private; use an authorized pull secret or make the packages public if permitted. The workflow separately loads its built images into Kind so registry visibility does not prevent testing.

To push manually using Docker Hub, log in, tag and push both images; update the deployment image references to match.

## Monitoring and validation

- Application metrics: `http_requests_total`, grouped by method, route, status_code; prom-client default process metrics.
- Request rate: `sum(rate(http_requests_total[5m]))` measures requests/sec.
- Status-code counts: `sum by (status_code) (http_requests_total)` measures accumulated requests.
- Namespace CPU: `sum(rate(container_cpu_usage_seconds_total{namespace="bookstore",container!="",container!="POD"}[5m]))` measures CPU cores used over five minutes.
- Dashboard JSON and alert provisioning: `grafana/dashboard.json`, `grafana/alerting.yaml`.
- Alert: 5xx percentage above 5% for two minutes, evaluated every 30 seconds, minimum traffic 0.1 req/s. No-data is treated as OK. The demo error route is disabled by default and enabled only during verification.

To run live verification with screenshot capture (after forwarding ports):

```bash
python3 -m pip install playwright
python3 -m playwright install chromium
python3 scripts/verify.py
```

The script checks deployment connectivity, creates a demo order, tests PVC persistence by recreating the DB pod, checks scrape targets and PromQL results, captures real application/metrics/dashboard screenshots, and temporarily generates controlled 503 responses to verify the firing alert. Run only against your dedicated mock cluster: it creates a test book and replaces the DB/backend pods. The test route is disabled again in the finally block.

The GitHub Actions workflow attempts the same procedure, then saves diagnostic logs and real captured screenshots to the bookstore-evidence artifact. Check the actual run status before claiming any successful deployment or alert. Local URLs are not public and are active only while the cluster/port-forward is running.

## Evidence and submission

Collect screenshots, command outputs, registry links, queries, dashboard JSON, alert state and the completed README. Commit generated evidence only after reviewing it to ensure it contains no credentials. Add your verified roll number and PR URL when submitting. Actual execution and published image status depend on the environment.
