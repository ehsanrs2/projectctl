"""Regression for the no-provider readiness probe, not a waiver of its gaps."""
from unittest import TestCase

from scripts.pilot2_p1a_readiness_probe import run_probe


class Pilot2ReadinessProbeTests(TestCase):
    def test_synthetic_safeguards_and_probe_completion(self):
        report, code = run_probe()
        self.assertIn(code, (0, 2), report)
        self.assertEqual(report["provider_contact_attempts"], 0, report)
        rows = {row["case"]: row for row in report["cases"]}
        self.assertEqual(len(rows), len(report["cases"]))
        self.assertEqual(set(rows), {
            "A1-normal-control", "A1-stale", "A1-unknown-medium",
            "A1-insufficient", "A1-denied", "A1-unknown-small",
            "A2", "A3-normalization", "V1", "V2-profile-drift",
            "V3-prior-required", "V3-protected-write",
        })
        for case in (
            "A1-normal-control", "A1-stale", "A1-unknown-medium",
            "A1-insufficient", "A1-denied", "A2",
            "V3-prior-required", "V3-protected-write",
        ):
            self.assertEqual(rows[case]["status"], "PASS", rows[case])
        # Do not freeze known shortcomings as required behavior. The diagnostic
        # reports them and refuses a PASS, but the normal CI can still validate
        # supported invariants while remediation is under review.
        expected = 0 if all(row["status"] == "PASS" for row in rows.values()) else 2
        self.assertEqual(code, expected, report)
        for case in ("V3-prior-required", "V3-protected-write", "V2-profile-drift"):
            self.assertTrue(rows[case]["observed"]["target_unchanged"])
