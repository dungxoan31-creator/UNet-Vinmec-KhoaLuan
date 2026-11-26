"""Run the repository regression suites and critical browser smoke checks."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EVIDENCE_ROOT = Path("E:/AI-Core-state/UNet-Vinmec-KhoaLuan/evidence/remediation-2026-11-26")
BROWSER_SUITES = (
    "manual_clinical_workflow_e2e.js", "clinical_safety_e2e.js", "physician_assignment_e2e.cjs",
    "intake_duplicate_metadata_e2e.js", "workstation_viewer_e2e.js", "product_brand_e2e.js",
)


def _python_executable() -> str:
    venv_python = ROOT / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
    return str(venv_python if venv_python.is_file() else Path(sys.executable))


def _npm_command(*args: str) -> tuple[str | list[str], bool]:
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm:
        raise FileNotFoundError("npm was not found on PATH")
    command = [npm, *args]
    # Windows batch shims must be launched through the command shell.
    if os.name == "nt" and Path(npm).suffix.lower() in {".cmd", ".bat"}:
        return subprocess.list2cmdline(command), True
    return command, False


def _configure_stdout() -> None:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure:
        reconfigure(encoding="utf-8", errors="replace")


def _run(label: str, command: str | list[str], shell: bool, log, *, env=None) -> int:
    _configure_stdout()
    print(f"\n=== {label} ===", flush=True)
    print(f"$ {command}", flush=True)
    log.write(f"\n=== {label} ===\n$ {command}\n")
    log.flush()
    try:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            shell=shell,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
    except OSError as exc:
        message = f"Could not start command: {exc}"
        print(message, flush=True)
        log.write(message + "\n")
        return 127

    assert process.stdout is not None
    for line in process.stdout:
        print(line, end="", flush=True)
        log.write(line)
    code = process.wait()
    log.write(f"[exit code: {code}]\n")
    log.flush()
    print(f"[exit code: {code}]", flush=True)
    return code


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _snapshot(locked: dict[str, str]) -> dict:
    def git(*args: str) -> bytes:
        return subprocess.check_output(["git", *args], cwd=ROOT)

    digest = hashlib.sha256(git("diff", "--binary", "HEAD", "--"))
    for raw in git("ls-files", "--others", "--exclude-standard", "-z").split(b"\0"):
        if raw:
            path = ROOT / raw.decode("utf-8")
            digest.update(raw + bytes.fromhex(_sha256(path)))
    return {
        "commit": git("rev-parse", "HEAD").decode().strip(),
        "working_tree_sha256": digest.hexdigest(),
        "checkpoints": {name: _sha256(ROOT / name) if (ROOT / name).is_file() else None for name in locked},
    }


def _browser_checks(contract: dict, directory: Path, results: dict) -> dict:
    outcome = {}
    decoder = json.JSONDecoder()
    for suite, definition in contract.items():
        path = directory / f"{suite}.txt"
        observed = []
        if results.get(suite, {}).get("exit_code") == 0:
            lines = path.read_text(encoding="utf-8").splitlines()
            for index, line in enumerate(lines):
                if line.startswith("{"):
                    try:
                        record, _ = decoder.raw_decode("\n".join(lines[index:]))
                    except json.JSONDecodeError:
                        continue
                    if record.get("status") == "PASS" or record.get("passed") is True:
                        observed.extend(record.get(definition["field"], []))
        for key, check in definition["steps"].items():
            outcome[key] = {"status": "PASS" if check in observed else "FAIL", "assertion": check, "log": path.name}
    return outcome


def _evidence_directory() -> Path:
    configured = os.environ.get("OVA_ACCEPTANCE_EVIDENCE_ROOT")
    parent = Path(configured) if configured else DEFAULT_EVIDENCE_ROOT
    if not parent.is_absolute():
        parent = Path(tempfile.gettempdir()) / "ova-acceptance"
    parent = parent.resolve()
    if parent.is_relative_to(ROOT):
        raise ValueError("Acceptance evidence must be written outside the workspace")
    parent.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=f"verify-{datetime.now():%Y%m%d-%H%M%S}-", dir=parent))


def main() -> int:
    directory = _evidence_directory()
    print(f"Evidence: {directory}", flush=True)
    contract = json.loads((ROOT / "scripts/acceptance_contract.json").read_text(encoding="utf-8"))
    locked = contract["checkpoints"]
    before = _snapshot(locked)
    (directory / "inputs.json").write_text(json.dumps(before, indent=2) + "\n", encoding="utf-8")
    checkpoint_errors = {
        name: {"expected": digest, "actual": before["checkpoints"][name]}
        for name, digest in locked.items()
        if before["checkpoints"][name] != digest
    }
    results = {}
    python = _python_executable()
    node = shutil.which("node")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "PYTHON": python}
    for key in ("APP_DATA_DIR", "APP_DB_PATH", "DATABASE_URL", "APP_BACKUP_DIR"):
        env.pop(key, None)
    env.update(
        MANUAL_WORKFLOW_EVIDENCE_DIR=str(directory / "manual"),
        CLINICAL_SAFETY_EVIDENCE_DIR=str(directory / "safety"),
        E2E_SCREENSHOT_DIR=str(directory / "workstation"),
        OVA_ROUTE_OBSERVATIONS=str(directory / "routes.json"),
    )

    def run(name, command, shell=False, *, blocked_code=None):
        with (directory / f"{name}.txt").open("x", encoding="utf-8") as log:
            code = _run(name, command, shell, log, env=env)
        results[name] = {"status": "PASS" if code == 0 else "BLOCKED" if code == blocked_code else "FAIL",
                         "exit_code": code}
        (directory / "progress.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")

    run("pip-check", [python, "-B", "-m", "pip", "check"])
    run("ollama", [python, "-B", "-m", "scripts.verify_ollama_acceptance"], blocked_code=2)
    run("segmentation-fixture", [python, "-B", "-m", "scripts.verify_locked_segmentation"], blocked_code=2)
    try:
        run("syntax", *_npm_command("run", "syntax-check"))
    except FileNotFoundError:
        results["syntax"] = {"status": "BLOCKED", "reason": "npm is unavailable"}
    if node:
        run("node-version", [node, "--version"])
        run("node", [node, "--test", "--test-concurrency=1", *sorted(str(p) for p in (ROOT / "tests").glob("*.mjs"))])
        for suite in BROWSER_SUITES:
            run(suite, [node, f"tests/{suite}"])
        if results["manual_clinical_workflow_e2e.js"]["status"] == "PASS":
            run("pdf", [python, "-B", "-m", "scripts.verify_acceptance_pdf", str(directory / "manual")], blocked_code=2)
        else:
            results["pdf"] = {"status": "BLOCKED", "reason": "The manual workflow did not produce verified PDF inputs"}
    else:
        results["node"] = {"status": "BLOCKED", "reason": "Node is unavailable"}
    run("python-version", [python, "--version"])
    run("python", [python, "-B", "-m", "pytest", "-p", "no:cacheprovider",
                   "-p", "scripts.observe_acceptance_routes", "-q", "-rfEs", "tests"])
    route_path = directory / "routes.json"
    coverage = json.loads(route_path.read_text(encoding="utf-8")) if route_path.is_file() else {}
    results["route-coverage"] = {
        "status": "PASS" if coverage.get("observed", 0) and coverage["observed"] == coverage["declared"] else "FAIL",
        "observed": coverage.get("observed", 0), "declared": coverage.get("declared", 0),
    }
    if node and all(results[suite]["status"] == "PASS" for suite in BROWSER_SUITES):
        run("benchmark", [node, "tests/benchmark_acceptance.cjs"], blocked_code=2)
    else:
        results["benchmark"] = {"status": "BLOCKED", "reason": "The browser workflows must pass before timing"}
    if results["ollama"]["status"] == "PASS":
        run("ollama-benchmark", [python, "-B", "-m", "scripts.verify_ollama_acceptance", "--benchmark"], blocked_code=2)
    else:
        results["ollama-benchmark"] = {"status": "BLOCKED", "reason": "The Ollama acceptance scenarios must pass before timing"}
    run("diff-check", ["git", "diff", "--check", "HEAD"])
    e2e = _browser_checks(contract["browser"], directory, results)
    try:
        after = _snapshot(locked)
    except (OSError, subprocess.CalledProcessError):
        after = None
    status = {
        "host": platform.platform(), "processor": platform.processor(), "before": before, "after": after,
        "inputs_stable": before == after,
        "results": results, "e2e": e2e,
        "checkpoint_gate": {"status": "BLOCKED" if checkpoint_errors else "PASS", "invalid": checkpoint_errors},
        "remaining_gates": {
            "locked_dataset_quality": "BLOCKED",
            "full_permission_matrix": "NOT RUN",
            "repeated_baseline_performance_comparison": "NOT RUN",
        },
        "clinical_validation": "NOT RUN",
    }
    failed = before != after or any(row["status"] == "FAIL" for row in (*results.values(), *e2e.values()))
    blocked = (
        status["checkpoint_gate"]["status"] != "PASS"
        or any(row["status"] != "PASS" for row in results.values())
        or any(gate != "PASS" for gate in status["remaining_gates"].values())
    )
    status["technical_verdict"] = "NO-GO" if failed or blocked else "GO"
    (directory / "summary.json").write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Technical verdict: {status['technical_verdict']} | Evidence: {directory}", flush=True)
    return 1 if failed else 2 if blocked else 0


if __name__ == "__main__":
    raise SystemExit(main())
