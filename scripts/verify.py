"""Run against actual port-forwarded services; collect raw evidence, never synthetic screenshots."""
import json, os, time, urllib.request, urllib.error, urllib.parse, base64, pathlib, subprocess
from playwright.sync_api import sync_playwright
E = pathlib.Path(os.getenv("EVIDENCE_DIR", "evidence"))
E.mkdir(exist_ok=True)
APP = "http://127.0.0.1:8080"
PROM = "http://127.0.0.1:9090"
GRAF = "http://127.0.0.1:3001"
AUTH = "Basic " + base64.b64encode(b"admin:mock-admin-local-only").decode()
def call(url, data=None, headers=None):
    h = dict(headers or {})
    if data is not None:
        h["Content-Type"]="application/json"
        data=json.dumps(data).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=12) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
def until(fn, timeout=150):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try:
            val=fn()
            if val: return val
        except (OSError,ValueError,KeyError):
            pass
        time.sleep(4)
    raise RuntimeError("Timed out waiting for: "+getattr(fn,"__name__",str(fn)))
def save_json(name, value):
    (E/name).write_text(json.dumps(value,indent=2)+"\n")
def query(q):
    c,b=call(PROM+"/api/v1/query?"+urllib.parse.urlencode({"query":q}))
    assert c==200
    return json.loads(b)["data"]["result"]
def k(*args):
    return subprocess.check_output(["kubectl","-n","bookstore",*args],text=True)
def snapshot(name, *args):
    out=k(*args)
    (E/name).write_text(out)
    print(out)
def metric_targets():
    c,b=call(PROM+"/api/v1/targets")
    targets=json.loads(b)["data"]["activeTargets"]
    expected={"bookstore-backend","kubernetes-cadvisor","kube-state-metrics"}
    up={x["labels"].get("job") for x in targets if x["health"]=="up"}
    return targets if expected<=up else None
def firing():
    # Grafana exposes active alerts through its alertmanager API.
    c,b=call(GRAF+"/api/alertmanager/grafana/api/v2/alerts",headers={"Authorization":AUTH})
    if c!=200: return None
    alerts=json.loads(b)
    return alerts if any(a.get("labels",{}).get("alertname")=="High Bookstore Error Rate" for a in alerts) else None
def main():
    until(lambda: call(APP+"/api/books")[0]==200)
    until(lambda: call(GRAF+"/api/health")[0]==200)
    code,b=call(APP+"/api/books")
    books=json.loads(b); assert len(books)>=2
    save_json("books.json",books)
    code,b=call(APP+"/api/orders",{"bookIds":[books[0]["id"]]})
    assert code==201
    save_json("demo-order.json",json.loads(b))
    # Verify a book survives recreation of the PostgreSQL pod.
    code,b=call(APP+"/api/books",{"title":"Persistence verification","author":"Mock test","price":0})
    assert code==201
    book_id=json.loads(b)["id"]
    pod=k("get","pod","-l","app=db","-o","jsonpath={.items[0].metadata.name}").strip()
    k("delete","pod",pod,"--wait=true")
    k("rollout","status","deployment/db","--timeout=240s")
    def persists():
        c,b=call(APP+"/api/books")
        return c==200 and any(x["id"]==book_id for x in json.loads(b))
    until(persists)
    (E/"persistence.txt").write_text("Verified created book ID "+str(book_id)+" remains after deleting and recreating the PostgreSQL Pod.\n")
    snapshot("pods.txt","get","pods","-o","wide")
    snapshot("services.txt","get","svc")
    snapshot("pvc.txt","get","pvc")
    target=until(metric_targets)
    save_json("prometheus-targets.json",target)
    metrics=call(APP+"/metrics")[1]
    assert "http_requests_total" in metrics
    (E/"metrics.txt").write_text(metrics)
    queries={
        "request-rate":"sum(rate(http_requests_total[5m]))",
        "status-codes":"sum by (status_code) (http_requests_total)",
        "container-cpu":'sum(rate(container_cpu_usage_seconds_total{namespace="bookstore",container!="",container!="POD"}[5m]))',
        "backend-ready":'sum(kube_pod_status_ready{namespace="bookstore",pod=~"backend-.*",condition="true"})',
        "backend-cpu":'sum(rate(container_cpu_usage_seconds_total{namespace="bookstore",pod=~"backend-.*",container!="",container!="POD"}[5m]))'
    }
    for name,q in queries.items():
        result=until(lambda: query(q))
        save_json(name+".json", {"query":q, "result":result})
    with sync_playwright() as p:
        browser=p.chromium.launch(args=["--no-sandbox"])
        page=browser.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1)
        page.goto(APP); page.get_by_text("The Kubernetes Book").wait_for()
        page.screenshot(path=str(E/"01-bookstore.png"),full_page=True)
        page.get_by_role("button",name="Place demo order").first.click()
        confirmation=page.get_by_role("status").filter(has_text="Demo order accepted")
        confirmation.wait_for(timeout=20000)
        (E/"ui-order.txt").write_text(confirmation.inner_text()+"\n")
        page.screenshot(path=str(E/"01b-demo-order.png"),full_page=True)
        page.goto(APP+"/metrics"); page.get_by_text("http_requests_total",exact=False).first.wait_for()
        page.screenshot(path=str(E/"02-metrics.png"))
        page.goto(PROM+"/targets"); page.wait_for_timeout(3500)
        page.screenshot(path=str(E/"03-prometheus-targets.png"),full_page=True)
        # Capture each exact query in the live Prometheus expression UI.
        for name in ("request-rate","status-codes","container-cpu"):
            params=urllib.parse.urlencode({"g0.expr":queries[name],"g0.tab":"1"})
            page.goto(PROM+"/graph?"+params)
            page.wait_for_timeout(3500)
            page.screenshot(path=str(E/("query-"+name+".png")),full_page=True)
        # Grafana login and provisioned dashboard.
        page.goto(GRAF+"/login")
        page.locator('input[name="user"]').fill("admin")
        page.locator('input[name="password"]').fill("mock-admin-local-only")
        page.get_by_role("button",name="Log in").click()
        page.wait_for_timeout(2000)
        skip=page.get_by_role("button",name="Skip")
        if skip.is_visible(): skip.click()
        page.goto(GRAF+"/d/bookstore-monitoring/online-bookstore-monitoring?orgId=1")
        page.get_by_text("Online Bookstore Monitoring",exact=True).first.wait_for(timeout=30000)
        page.wait_for_timeout(12000)
        page.screenshot(path=str(E/"04-grafana-dashboard.png"),full_page=True)
        # Show the rule with actual provisioned state, and generate a controlled 503 burst.
        try:
            k("set","env","deployment/backend","ENABLE_DEMO_ERRORS=true")
            k("rollout","status","deployment/backend","--timeout=240s")
            until(lambda: call(APP+"/api/demo-error")[0]==503)
            for _ in range(25):
                call(APP+"/api/books"); call(APP+"/api/demo-error")
            end=time.monotonic()+230
            active=None
            while time.monotonic()<end:
                for _ in range(6): call(APP+"/api/demo-error")
                call(APP+"/api/books")
                active=firing()
                if active: break
                time.sleep(4)
            if not active:
                raise RuntimeError("Grafana alert did not reach firing state before timeout")
            save_json("firing-alert.json",active)
            page.goto(GRAF+"/alerting/list")
            page.wait_for_timeout(7000)
            page.screenshot(path=str(E/"05-grafana-alert-firing.png"),full_page=True)
        finally:
            k("set","env","deployment/backend","ENABLE_DEMO_ERRORS-")
            k("rollout","status","deployment/backend","--timeout=240s")
        browser.close()
    print("Live deployment, persistence, queries, browser UI, and firing alert verified.")
if __name__=="__main__": main()
