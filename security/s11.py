"""Collect S11 evidence for the committed application without starting any services."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FLAGS = ["--scanners", "vuln", "--offline-scan", "--skip-db-update", "--no-progress",
         "--list-all-pkgs", "--format", "json"]


def read(*cmd, cwd=ROOT):
    return subprocess.check_output(cmd, cwd=cwd, text=True).strip()


def run(*cmd, cwd):
    subprocess.run(cmd, check=True, cwd=cwd)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scan(kind, folder, *args, cwd=None):
    report = folder / ("sca.json" if kind == "fs" else "image-scan.json")
    run("trivy", kind, *FLAGS, "--output", report, *args, cwd=cwd or folder)
    data = json.loads(report.read_text())
    rows = data.get("Results", [])
    hits = sum(len(row.get("Vulnerabilities", [])) for row in rows)
    print(f"{folder.name}/{report.name}: {hits} signals", flush=True)
    return data


def collect(app, out, info):
    info["sdk"] = read("dotnet", "--version", cwd=app)
    run("dotnet", "restore", "InventorySystem.sln", "--use-lock-file", cwd=app)
    # Isolate resolved graphs from obj/, test results and other generated files.
    locks = out / "nuget"
    projects = sorted(app.glob("*/*/*.csproj"))
    for project in projects:
        dest = locks / project.parent.name / "packages.lock.json"
        dest.parent.mkdir(parents=True)
        shutil.copyfile(project.parent / dest.name, dest)
    run("trivy", "image", "--download-db-only", "--timeout", "20m", "--no-progress", cwd=app)
    info["trivy"] = json.loads(read("trivy", "version", "--format", "json"))
    sca = scan("fs", out, "--pkg-types", "library", "nuget")
    targets = {"/".join(Path(r["Target"]).parts[-2:]) for r in sca["Results"] if r.get("Packages")}
    expected = {p.relative_to(locks).as_posix() for p in locks.glob("*/packages.lock.json")}
    if not expected or targets != expected:
        sys.exit(f"Check NuGet coverage: {targets} vs {expected}")

    info["syft"] = json.loads(read("syft", "version", "-o", "json"))["version"]
    info["docker"] = read("docker", "version", "--format", "{{.Server.Version}}")
    images = info["images"] = {}
    dockerfiles = sorted(app.glob("src/*/Dockerfile"))
    if not dockerfiles:
        sys.exit("No application Dockerfiles")
    for recipe in dockerfiles:
        name = recipe.parent.name
        folder = out / name
        folder.mkdir()
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            # BuildKit's iidfile can contain a config digest that Docker cannot inspect.
            tag = f"inventory-s11/{name.lower()}:{info['commit'][:12]}"
            run("docker", "build", "-t", tag, "-f", recipe, ".", cwd=app)
            image = json.loads(read("docker", "image", "inspect", tag))[0]
            images[name] = dict(id=image["Id"], platform=image["Os"] + "/" + image["Architecture"])
            run("docker", "image", "save", "-o", "image.tar", image["Id"], cwd=temp)
            # Docker may identify the manifest index, while Trivy reports the image config.
            with tarfile.open(temp / "image.tar") as archive:
                manifest, = json.load(archive.extractfile("manifest.json"))
                config = archive.extractfile(manifest["Config"]).read()
            config_id = "sha256:" + hashlib.sha256(config).hexdigest()
            images[name]["config_id"] = config_id
            sbom = folder / "image.cdx.json"
            run("syft", "scan", "docker-archive:image.tar", "--source-name", name,
                "--source-version", config_id,
                "-o", f"cyclonedx-json={sbom}", cwd=temp)
            report = scan("image", folder, "--input", "image.tar", cwd=temp)
            covered = [r for r in report["Results"] if r.get("Packages")]
            bom = json.loads(sbom.read_text())
            if (bom.get("bomFormat") != "CycloneDX" or not bom.get("components")
                    or bom["metadata"]["component"]["version"] != config_id
                    or not any(r["Class"] == "os-pkgs" for r in covered)
                    or not any(r["Target"].endswith(f"{name}.deps.json") for r in covered)
                    or report["Metadata"]["ImageID"] != config_id):
                sys.exit(f"Check SBOM, image ID and package coverage for {name}")


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 security/s11.py NEW_OUTPUT_DIRECTORY")
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, mode=0o700)
    os.environ.update(SYFT_CHECK_FOR_APP_UPDATE="false", TRIVY_DISABLE_TELEMETRY="true",
                      BUILDX_NO_DEFAULT_ATTESTATIONS="1")
    commit = read("git", "rev-parse", "HEAD")
    info = dict(commit=commit, application_tree=read("git", "rev-parse", commit + ":application"),
                started=datetime.now(timezone.utc).isoformat(), script_sha256=sha(Path(__file__)),
                complete=False)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            run("git", "archive", "-o", Path(tmp) / "src.tar", commit, "application", cwd=ROOT)
            run("tar", "-xf", "src.tar", cwd=tmp)
            collect(Path(tmp) / "application", out, info)
        info["complete"] = True
    finally:
        info["sha256"] = {p.relative_to(out).as_posix(): sha(p) for p in sorted(out.rglob("*.json"))}
        (out / "run.json").write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    main()
