"""Run S12 in a disposable Compose project. No ports, shared volumes or user .env."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ZAP = "ghcr.io/zaproxy/zaproxy@sha256:d0fa70b1d435b883ed66ab97f8b50a5406dc75e9fbaeef80a8884293c8f9437c"
SERVICES = {"gateway": "Inventory.Gateway", "auth-service": "Inventory.AuthService",
            "device-service": "Inventory.DeviceService", "request-service": "Inventory.RequestService",
            "audit-service": "Inventory.AuditService"}


def read(*cmd, **kwargs):
    return subprocess.check_output(cmd, text=True, **kwargs).strip()


def git(*args):
    return read("git", *args, cwd=ROOT)


def image_id(tag):
    return subprocess.run(["docker", "image", "inspect", "-f", "{{.Id}}", tag],
                          capture_output=True, text=True).stdout.strip()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(work, info):
    project = "s12-" + secrets.token_hex(6)
    subprocess.run(["git", "archive", "-o", work / "src.tar", info["commit"], "application"],
                   cwd=ROOT, check=True)
    subprocess.run(["tar", "-xf", "src.tar"], cwd=work, check=True)
    app = work / "application"
    env = {k: v for k, v in os.environ.items() if k.startswith("DOCKER_") or k in
           ("PATH", "HOME", "USER", "TMPDIR", "SYSTEMROOT", "USERPROFILE")}
    for key in ("JWT_SIGNING_KEY", "POSTGRES_PASSWORD", "AUTH_DB_PASSWORD", "DEVICE_DB_PASSWORD",
                "REQUEST_DB_PASSWORD", "AUDIT_DB_PASSWORD", "ADMIN_PASSWORD", "DEMO_PASSWORD"):
        env[key] = secrets.token_hex(32)
    env["SEED_DEMO_DATA"] = "true"
    compose = ["docker", "compose", "-p", project]
    config = json.loads(read(*compose, "-f", "docker-compose.yml", "config", "--format", "json",
                             cwd=app, env=env))
    for network in config["networks"].values():
        network["internal"] = True
    services = config["services"]
    services["gateway"].pop("ports")
    services["postgres"]["image"] = "inventory-s12/postgres:local"
    previous = json.loads((ROOT / "evidence/S11/run.json").read_text())
    for service, name in SERVICES.items():
        spec = services[service]
        tag = f"inventory-s11/{name.lower()}:{previous['commit'][:12]}"
        if (previous["application_tree"] == info["application_tree"]
                and image_id(tag) == previous["images"][name]["id"]):
            spec.pop("build")
            spec["image"] = tag
            spec["pull_policy"] = "never"
        else:
            spec["image"] = f"inventory-s12/{name.lower()}:{info['commit'][:12]}"
    if any(s.get("ports") or s.get("network_mode") for s in services.values()):
        sys.exit("Unexpected network exposure in test configuration")
    private = work / "isolated.json"
    private.write_text(json.dumps(config))
    compose += ["-f", str(private)]
    if not image_id(ZAP):
        subprocess.run(["docker", "pull", ZAP], check=True)
    info["zap_image"] = image_id(ZAP)
    try:
        subprocess.run([*compose, "up", "-d", "--build", "--wait", "--wait-timeout", "200"],
                       cwd=app, env=env, check=True)
        networks = [n["name"] for n in config["networks"].values()]
        if any(read("docker", "network", "inspect", "-f", "{{.Internal}}", n) != "true"
               for n in networks):
            sys.exit("Non-internal test network")
        ids = read(*compose, "ps", "-q", cwd=app, env=env).splitlines()
        containers = json.loads(read("docker", "inspect", *ids))
        if any(c["HostConfig"]["PortBindings"] for c in containers):
            sys.exit("Unexpected port bindings")
        info["images"] = {c["Config"]["Labels"]["com.docker.compose.service"]: c["Image"]
                          for c in containers}
        if set(info["images"]) != set(services):
            sys.exit("Incomplete test environment")
        gateway = next(c for c in containers if c["Config"]["Labels"]["com.docker.compose.service"] == "gateway")
        backend = config["networks"]["backend"]["name"]
        info["gateway_backend_ip"] = gateway["NetworkSettings"]["Networks"][backend]["IPAddress"]
        info["same_as_s11"] = [s for s, name in SERVICES.items()
                               if info["images"][s] == previous["images"][name]["id"]]
        info["internal_networks"] = sorted(config["networks"])
        info["published_ports"] = []
        # The client can only see the gateway. Neither the Docker socket nor the repo is mounted.
        cmd = ["docker", "run", "--rm", "-i", "--network", config["networks"]["frontend"]["name"],
               "-e", "ADMIN_PASSWORD", "-e", "DEMO_PASSWORD", "--entrypoint", "python3",
               info["zap_image"], "-"]
        result = read(*cmd, input=(HERE / "checks.py").read_text(), env=env)
        return json.loads(result)
    finally:
        subprocess.run([*compose, "down", "-v", "--timeout", "8"], cwd=app, env=env, check=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 security/s12/run.py NEW_OUTPUT_DIRECTORY")
    out = Path(sys.argv[1]).resolve()
    out.mkdir(mode=0o700, parents=True)
    commit = git("rev-parse", "HEAD")
    info = dict(commit=commit, application_tree=git("rev-parse", commit + ":application"),
                started=datetime.now(timezone.utc).isoformat(),
                scripts={p.name: sha(p) for p in (HERE / "checks.py", HERE / "run.py")},
                docker=read("docker", "version", "--format", "{{.Server.Version}}"),
                compose=read("docker", "compose", "version", "--short"), complete=False)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            results = run(Path(tmp), info)
        for key in ("anon", "auth"):
            (out / (key + ".json")).write_bytes(results[key].encode("utf-8"))
        (out / "checks.json").write_text(json.dumps(results["checks"], indent=2) + "\n")
        info["complete"] = True
        print("S12 completed:", out)
    finally:
        info["sha256"] = {p.name: sha(p) for p in out.glob("*.json")}
        (out / "run.json").write_text(json.dumps(info, indent=2) + "\n")
