"""Executed only in the disposable ZAP container on the S12 frontend network."""
from contextlib import closing
import http.client
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import time

ORIGIN = "https://gateway:8443"
tokens = {}
checks = {"http": [], "zap": {}}


def require(ok, message):
    if not ok:
        sys.exit(message)


def call(user, path, status, method="GET", body=None):
    headers = {"Accept": "application/json"}
    if user in tokens:
        headers["Authorization"] = "Bearer " + tokens[user]
    if body is not None:
        headers["Content-Type"] = "application/json"
    with closing(http.client.HTTPSConnection("gateway", 8443, context=tls, timeout=15)) as conn:
        conn.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = conn.getresponse()
        raw = response.read()
        row = dict(user=user, method=method, path=path, expected=status, actual=response.status)
        for key in ("Content-Type", "X-Content-Type-Options", "Strict-Transport-Security",
                    "Cache-Control", "Server"):
            row[key] = response.getheader(key)
        checks["http"].append(row)
        require(response.status == status, f"{user} {method} {path}: HTTP {response.status}, expected {status}")
        if path == "/health":
            return raw
        data = json.loads(raw)
        if response.status == 403:
            row["code"] = data.get("code")
        return data


def passive(mode, cases):
    # The requestor only replays the listed GETs. No crawling or active scan.
    requests = []
    for user, path, status in cases:
        req = dict(url=ORIGIN + path, method="GET", responseCode=status)
        if user != "anon":
            req["headers"] = ["Authorization: Bearer " + tokens[user]]
        requests.append(req)
    with tempfile.TemporaryDirectory() as tmp:
        plan = dict(env=dict(contexts=[dict(name="S12", urls=[ORIGIN])],
                             parameters=dict(failOnError=True, failOnWarning=True, progressToStdout=True)),
                    jobs=[dict(type="requestor", requests=requests),
                          dict(type="passiveScan-wait", parameters=dict(maxDuration=2)),
                          dict(type="report", parameters=dict(template="traditional-json",
                               reportDir=tmp, reportFile="result.json", reportTitle="S12 " + mode))])
        (Path(tmp) / "home").mkdir()
        path = Path(tmp) / "plan.yaml"
        path.write_text(json.dumps(plan))
        result = subprocess.run(["zap.sh", "-cmd", "-silent", "-notel", "-dir", tmp + "/home",
                                 "-autorun", str(path)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=240)
        log = result.stdout
        for secret in tokens.values():
            log = log.replace(secret, "[redacted]")
        if result.returncode or not (Path(tmp) / "result.json").exists():
            sys.exit(f"ZAP {mode} failed ({result.returncode}): " + log[-2000:])
        lines = [line for line in log.splitlines() if line.startswith("Job ") and " set " not in line]
        sent = [line.split("URL ", 1)[1] for line in lines if line.startswith("Job requestor requesting URL ")]
        require(sent == [r["url"] for r in requests], "Incomplete ZAP request log")
        require(any(line.startswith("Job passiveScan-wait finished") for line in lines), "Incomplete passive scan")
        checks["zap"][mode] = dict(exit=result.returncode, cases=cases, log=lines)
        raw = (Path(tmp) / "result.json").read_bytes().decode("utf-8")
        report = json.loads(raw)
        require(all(site["@name"] == ORIGIN for site in report["site"]), "Unexpected report scope")
        return raw


# Pin the freshly generated certificate inside the private network, without changing host trust.
for attempt in range(60):
    try:
        pem = ssl.get_server_certificate(("gateway", 8443), timeout=3)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.load_verify_locations(cadata=pem)
        with closing(http.client.HTTPSConnection("gateway", 8443, context=tls, timeout=3)) as c:
            c.request("GET", "/devices")
            checks["client_ip"] = c.sock.getsockname()[0]
            checks["gateway_frontend_ip"] = c.sock.getpeername()[0]
            if c.getresponse().status == 403:
                break
    except OSError:
        pass
    time.sleep(1)
else:
    sys.exit("Gateway or device service not ready")

with closing(http.client.HTTPConnection("gateway", 8080, timeout=5)) as http_conn:
    http_conn.request("GET", "/devices")
    redirect = http_conn.getresponse()
    location = redirect.getheader("Location")
    require(redirect.status == 308 and location == ORIGIN + "/devices", "Unexpected HTTP redirect")
    checks["redirect"] = {"status": redirect.status, "location": location}

anonymous = [("anon", "/health", 200), ("anon", "/devices", 403),
             ("anon", "/requests/my", 403), ("anon", "/audit", 403)]
for case in anonymous:
    observed = call(*case)
    if case[1] == "/health":
        require(observed == b"Healthy", "Gateway is not healthy")
    else:
        require(observed["code"] == "authentication_required", "Unexpected anonymous response")
reports = {"anon": passive("anon", anonymous)}
roles = {"student01": "student", "student02": "student", "teacher01": "teacher", "admin": "admin"}
auth = []
identities = {}
for user, role in roles.items():
    password = os.environ["ADMIN_PASSWORD" if user == "admin" else "DEMO_PASSWORD"]
    login = call(user, "/auth/login", 200, "POST", {"login": user, "password": password})
    tokens[user] = login["accessToken"]
    me = call(user, "/auth/me", 200)
    require((me["login"], me["role"]) == (user, role), "Unexpected test identity")
    checks["http"][-1]["role"] = me["role"]
    identities[user] = me["id"]
    auth.append((user, "/auth/me", 200))

device = call("student01", "/devices", 200)[0]
loan = call("student01", "/requests", 201, "POST", {"deviceId": device["id"]})
detail = "/requests/" + loan["id"]
queries = [("student01", "/devices", 200), ("student01", "/requests/my", 200),
         ("student01", detail, 200), ("student02", detail, 403),
         ("student01", "/requests", 403), ("teacher01", "/requests", 200),
         ("student01", "/users", 403), ("admin", "/users", 200),
         ("student01", "/audit", 403), ("teacher01", "/audit", 403), ("admin", "/audit", 200)]
for user, path, status in queries:
    data = call(user, path, status)
    if path == "/requests/my":
        require(any(row["id"] == loan["id"] for row in data), "Missing own request")
        checks["http"][-1]["contains_own_request"] = True
    if path == detail and status == 403:
        require(data["code"] == "foreign_request" and loan["id"] not in json.dumps(data)
                and device["id"] not in json.dumps(data), "Unexpected denial response")
        checks["http"][-1]["contains_request_or_device_id"] = False
    if path == detail and status == 200:
        require(data["id"] == loan["id"] and data["status"] == "pending", "Unexpected fixture")
        baseline = data
        checks["http"][-1]["state"] = data["status"]
reports["auth"] = passive("auth", auth + queries)

# Compare the private address reported by ZAP with the audit field, without exporting any events.
audit = call("admin", "/audit", 200)
addresses = sorted({row["sourceIp"].removeprefix("::ffff:") for row in audit if row.get("sourceIp")})
checks["http"][-1]["source_ips"] = addresses

# SR-07: verify persisted state after each denied review and the authorised control.
review = {"decision": "rejected"}
for user, expected, state in [("student01", 403, "pending"), ("admin", 403, "pending"),
                              ("teacher01", 200, "rejected")]:
    decision = call(user, detail + "/review", expected, "PATCH", review)
    if expected == 403:
        require(decision.get("code") == "forbidden", "Expected a role denial")
    current = call("student01", detail, 200)
    require(current["status"] == state and (current["reviewer"] is None) == (state == "pending"),
            "Unexpected review state")
    if expected == 403:
        require(current == baseline, "The request changed despite a denied review")
        checks["http"][-1]["unchanged"] = True
    else:
        require(current["reviewer"]["id"] == identities[user], "Incorrect reviewer")
        checks["http"][-1]["reviewer_matches_teacher"] = True
    checks["http"][-1].update(state=current["status"], reviewer_present=current["reviewer"] is not None)

reports["checks"] = checks
payload = json.dumps(reports)
for value in [*tokens.values(), os.environ["ADMIN_PASSWORD"], os.environ["DEMO_PASSWORD"]]:
    require(value not in payload, "Sensitive value in output")
print(payload)
