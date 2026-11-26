import io
import json
import sys

from scripts.run_all_verifications import _browser_checks, _run


def test_run_streams_utf8_output_to_a_legacy_windows_console(monkeypatch):
    console = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", console)

    code = _run(
        "UTF-8 output probe",
        [sys.executable, "-X", "utf8", "-c", "print(chr(0x2714))"],
        False,
        io.StringIO(),
    )

    console.flush()
    assert code == 0
    assert "✔" in console.buffer.getvalue().decode("utf-8")


def test_browser_evidence_requires_marker_and_successful_exit(tmp_path):
    suite = "fixture.cjs"
    contract = {suite: {"field": "workflows", "steps": {"E2E-01": "observed", "E2E-02": "missing"}}}
    (tmp_path / f"{suite}.txt").write_text(
        'diagnostic\n' + json.dumps({"passed": True, "workflows": ["observed"]}, indent=2),
        encoding="utf-8",
    )
    results = {suite: {"exit_code": 0}}
    assert {key: step["status"] for key, step in _browser_checks(contract, tmp_path, results).items()} == {
        "E2E-01": "PASS", "E2E-02": "FAIL",
    }
    results[suite]["exit_code"] = 1
    assert all(step["status"] == "FAIL" for step in _browser_checks(contract, tmp_path, results).values())
