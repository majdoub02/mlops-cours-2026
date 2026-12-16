"""Latence de /predict et /explain (P50/P95/P99), 300 requêtes séquentielles par cas.

python -m uvicorn app.serve:app --app-dir packaging --port 8000 &
python packaging/sample_request.py > /tmp/request.json
python packaging/bench_explain.py
"""

import json
import statistics as st
import time

import httpx

with open("/tmp/request.json") as f:
    body1 = json.load(f)
bodies = {1: body1, 20: {"instances": body1["instances"][:1] * 20}}
N = 300
with httpx.Client(base_url="http://127.0.0.1:8000", timeout=30) as c:
    for _ in range(20):  # échauffement
        c.post("/predict", json=body1)
        c.post("/explain", json=body1)
    print(f"{'route':<10}{'lignes':>7}{'P50 ms':>9}{'P95 ms':>9}{'P99 ms':>9}")
    for n, body in bodies.items():
        for route in ("/predict", "/explain"):
            t = []
            for _ in range(N):
                s = time.perf_counter()
                r = c.post(route, json=body)
                t.append((time.perf_counter() - s) * 1000)
                assert r.status_code == 200, r.text
            q = st.quantiles(t, n=100)
            print(f"{route:<10}{n:>7}{q[49]:>9.1f}{q[94]:>9.1f}{q[98]:>9.1f}")
