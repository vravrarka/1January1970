"""Run from a full checkout. Write only reviewed fields to the artifact directory."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import re

ROOT = Path(__file__).resolve().parents[1]
SEMGREP = "semgrep/semgrep:1.175.0@sha256:b94b53d02fd4a022f9eac4e2af1380f5c3c4c21400e79d3336bdff1d1db5e796"
GITLEAKS = "ghcr.io/gitleaks/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f"
RULES = "security/semgrep.yml"
HISTORY = ["--all", "--full-history", "--diff-merges=first-parent", "--no-renames"]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(image, *args, output=None):
    cmd = ["docker", "run", "--rm", "--network", "none", "-v", f"{ROOT}:/src:ro", "-w", "/src"]
    if image == GITLEAKS and args[0] == "git":
        # The Linux runner and the scanner may have different UIDs.
        cmd += ["-e", "GIT_CONFIG_COUNT=1", "-e", "GIT_CONFIG_KEY_0=safe.directory",
                "-e", "GIT_CONFIG_VALUE_0=/src"]
    if output:
        cmd += ["-v", f"{output}:/out"]
    result = subprocess.run([*cmd, image, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode not in (0, 10) or (result.returncode and not output):
        sys.exit(f"{image.split('@')[0]} failed: {result.returncode}")
    return result


def save(name, data):
    (out / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def without_additions():
    # Gitleaks counts patches with added lines, including merges against parent 1.
    counts = {}
    for line in git("log", *HISTORY, "--format=%H", "--numstat").splitlines():
        if re.fullmatch(r"[a-f0-9]{40,64}", line):
            commit = line
            counts[commit] = 0
        elif "\t" in line:
            added = line.split("\t", 1)[0]
            if added.isdigit():
                counts[commit] += int(added)
    return sorted(key for key, n in counts.items() if not n)


if git("rev-parse", "--is-shallow-repository") != "false":
    sys.exit("Full Git history required")
out = Path(sys.argv[1]).resolve()
if ROOT == out or ROOT in out.parents:
    sys.exit("Choose a new report directory outside the checkout")
out.mkdir(parents=True, mode=0o700)
print(f"Reports: {out}")
# Keep unmodified scanner output locally only. Never include it in CI uploads.
raw = None
if "--private" in sys.argv[2:]:
    raw = out.with_name(out.name + "-private")
    raw.mkdir(mode=0o700)
info = dict(checked_commit=git("rev-parse", "HEAD"), dirty=bool(git("status", "--porcelain")),
            commits=int(git("rev-list", "--all", "--count")),
            tips=sorted(set(git("rev-parse", "--all").splitlines())),
            semgrep=SEMGREP, gitleaks=GITLEAKS, rules_sha256=digest(ROOT / RULES),
            script_sha256=digest(Path(__file__)))
changes = git("diff", "--name-only", "HEAD").splitlines()
changes += git("ls-files", "-o", "--exclude-standard").splitlines()
info["changed"] = {f: digest(ROOT / f) if (ROOT / f).is_file() else None for f in changes}
info["without_added_lines"] = without_additions()
save("run.json", info)
scan = run(SEMGREP, "semgrep", "scan", "--config", RULES, "--metrics=off",
           "--disable-version-check", "--no-git-ignore", "--exclude", "**/obj/**",
           "--exclude", "**/bin/**", "--json", "application/src")
if raw:
    (raw / "semgrep.json").write_bytes(scan.stdout)
report = json.loads(scan.stdout)
expected = {str(p.relative_to(ROOT)) for p in (ROOT / "application/src").rglob("*.cs")
            if not {"obj", "bin"}.intersection(p.relative_to(ROOT).parts)}
if report["errors"] or not expected or set(report["paths"]["scanned"]) != expected:
    sys.exit(f"Semgrep errors: {len(report['errors'])}, expected {len(expected)} C# files, "
             f"scanned {len(report['paths']['scanned'])}")
# Omit source snippets, metadata and matched values from published reports.
for finding in report["results"]:
    finding["extra"] = {k: finding["extra"][k] for k in ("severity", "message")}
save("semgrep.json", {k: report[k] for k in ("version", "results", "paths", "errors")})
info.update(semgrep_exit=scan.returncode, files=len(expected), signals=len(report["results"]))
print(f"Semgrep {report['version']}: {len(expected)} files, {info['signals']} signals")
info["gitleaks_version"] = run(GITLEAKS, "version").stdout.decode().strip()
leaks = 0
for mode in ("dir", "git"):
    options = ["--log-opts=" + " ".join(HISTORY)] if mode == "git" else []
    with tempfile.TemporaryDirectory() as tmp:
        result = run(GITLEAKS, mode, ".", *options, "--no-banner", "--redact=100",
                     "--exit-code=10", "--report-format=json", "--report-path=/out/report.json",
                     output=tmp)
        data = (Path(tmp) / "report.json").read_bytes()
        if raw:
            (raw / f"gitleaks-{mode}.json").write_bytes(data)
        rows = json.loads(data)
        if b"ERR" in result.stderr or b"FTL" in result.stderr:
            sys.exit(f"Gitleaks {mode} reported a technical error")
    if mode == "git":
        count = re.search(rb"(\d+) commits? scanned", result.stderr)
        if not count:
            sys.exit("Gitleaks did not confirm history coverage")
        info["commits_scanned"] = int(count[1])
        print(f"History: {info['commits_scanned']} of {info['commits']} commits")
    if not isinstance(rows, list) or bool(rows) != (result.returncode == 10):
        sys.exit("Unexpected Gitleaks result")
    safe = [{k: row[k] for k in ("RuleID", "File", "StartLine", "Commit", "Fingerprint")}
            for row in rows]
    save(f"gitleaks-{mode}.json", safe)
    info[mode] = dict(exit=result.returncode, signals=len(rows))
    leaks += len(rows)
    print(f"Gitleaks {mode}: {len(rows)} signals")
save("run.json", info)
if info["commits_scanned"] + len(info["without_added_lines"]) != info["commits"]:
    sys.exit("Incomplete Git coverage; check empty commits and merge diffs")
if leaks or info["signals"]:
    print("::warning::Review scanner signals in the S09 artifact and findings register")
