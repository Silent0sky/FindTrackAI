"""FindTrack AI - Python test result recorder (same contract as tests/lib/result.php).

Statuses:
    PASSED      the check ran and succeeded
    FAILED      the check ran and failed
    BLOCKED     the environment cannot run this check (missing package,
                missing model weights, service offline) - NOT a failure
    NOT TESTED  deliberately skipped (e.g. needs real hardware/credentials)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

RESULTS_DIR = Path(__file__).resolve().parents[1] / "results"


class TestRecorder:
    def __init__(self, suite: str) -> None:
        self.suite = suite
        self.results: list[dict] = []

    def passed(self, label: str) -> None:
        self.results.append({"status": "PASSED", "label": label, "reason": ""})
        print(f"  [PASSED]    {label}")

    def failed(self, label: str, reason: str = "") -> None:
        self.results.append({"status": "FAILED", "label": label, "reason": reason})
        print(f"  [FAILED]    {label}" + (f"  ({reason})" if reason else ""))

    def blocked(self, label: str, reason: str) -> None:
        self.results.append({"status": "BLOCKED", "label": label, "reason": reason})
        print(f"  [BLOCKED]   {label}  ({reason})")

    def not_tested(self, label: str, reason: str) -> None:
        self.results.append({"status": "NOT TESTED", "label": label, "reason": reason})
        print(f"  [NOT TESTED] {label}  ({reason})")

    def check(self, label: str, ok: bool, reason: str = "") -> None:
        if ok:
            self.passed(label)
        else:
            self.failed(label, reason)

    def counts(self) -> dict:
        out = {"PASSED": 0, "FAILED": 0, "BLOCKED": 0, "NOT TESTED": 0}
        for r in self.results:
            out[r["status"]] = out.get(r["status"], 0) + 1
        return out

    def summary(self) -> str:
        c = self.counts()
        return (f"{self.suite}: {c['PASSED']} passed, {c['FAILED']} failed, "
                f"{c['BLOCKED']} blocked, {c['NOT TESTED']} not tested")

    def exit_code(self) -> int:
        return 1 if self.counts()["FAILED"] > 0 else 0

    def finish(self) -> int:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        slug = self.suite.lower().replace("/", "-").replace(" ", "-")
        payload = {"suite": self.suite, "summary": self.counts(), "results": self.results}
        (RESULTS_DIR / f"python_{slug}.json").write_text(
            json.dumps(payload, indent=2), encoding="utf-8")
        print(self.summary())
        return self.exit_code()


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def module_available(name: str) -> bool:
    try:
        __import__(name)
        return True
    except Exception:
        return False
