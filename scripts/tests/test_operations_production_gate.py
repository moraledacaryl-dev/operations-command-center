from pathlib import Path
import sys
import unittest
import json
import os
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from production_deploy_ci_gate import REPOSITORY, certify, certified_run, validated_release
from verify_operations_public_release import verify

SHA = "a" * 40
ENV = {
    "GITHUB_REPOSITORY": REPOSITORY, "GITHUB_REF": "refs/heads/main",
    "GITHUB_SHA": SHA, "RELEASE_SHA": SHA, "OPERATIONS_PRODUCTION_DEPLOY_ENABLED": "true",
}


def run(name="Verify", **overrides):
    return dict(
        name=name, head_sha=SHA, head_branch="main", event="push",
        status="completed", conclusion="success", id=10, created_at="2026-12-27T00:00:00Z",
    ) | overrides


class ReleaseGateTests(unittest.TestCase):
    def test_exact_main_only_and_explicit_enable(self):
        self.assertEqual(validated_release(ENV), SHA)
        for key, value in {
            "GITHUB_REPOSITORY": "other/repo", "GITHUB_REF": "refs/heads/feature",
            "GITHUB_SHA": "b" * 40, "RELEASE_SHA": "invalid",
            "OPERATIONS_PRODUCTION_DEPLOY_ENABLED": "false",
        }.items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                validated_release(ENV | {key: value})

    def test_wrong_sha_pr_run_or_wrong_workflow_is_not_accepted(self):
        for overrides in (
            {"head_sha": "b" * 40}, {"event": "pull_request"}, {"head_branch": "draft"},
            {"name": "Different workflow"}, {"id": 0},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                certified_run({"workflow_runs": [run(**overrides)]}, sha=SHA, name="Verify")

    def test_newer_failure_or_pending_blocks_old_success(self):
        for conclusion, status in (("failure", "completed"), (None, "in_progress")):
            with self.subTest(conclusion=conclusion), self.assertRaises(ValueError):
                certified_run({"workflow_runs":[run(),run(id=11,conclusion=conclusion,status=status,
                               created_at="2026-12-27T01:00:00Z")]}, sha=SHA, name="Verify")

    def test_latest_success_exact(self):
        self.assertEqual(certified_run({"workflow_runs":[run(),run(id=11,created_at="2026-12-27T01:00:00Z")]},
                         sha=SHA, name="Verify"), 11)

    def test_both_workflow_names_mandatory_and_query_scoped(self):
        calls = []
        def fake(path):
            calls.append(path)
            if path.endswith("commits/main"):
                return {"sha":SHA}
            if "verify.yml/runs?" in path:
                return {"workflow_runs":[run()]}
            return {"workflow_runs":[run("Security Audit",id=20)]}
        self.assertEqual(certify(ENV, fake), (SHA,{"Verify":10,"Security Audit":20}))
        self.assertEqual(len(calls),3)
        self.assertTrue(all(f"head_sha={SHA}" in p and "event=push" in p and "branch=main" in p for p in calls[1:]))
        def missing_security(path):
            return {"sha":SHA} if path.endswith("commits/main") else {"workflow_runs":[run()]}
        with self.assertRaises(ValueError):
            certify(ENV,missing_security)

    def test_main_movement_stops_before_workflow_queries(self):
        calls=[]
        def fake(path):
            calls.append(path)
            return {"sha":"b"*40}
        with self.assertRaises(ValueError):
            certify(ENV,fake)
        self.assertEqual(len(calls),1)

    def test_missing_or_invalid_run_evidence(self):
        for payload in ({}, {"workflow_runs":[]}, {"workflow_runs":None}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                certified_run(payload,sha=SHA,name="Verify")


class PublicReadOnlyTests(unittest.TestCase):
    def test_public_three_get_checks_and_exact_sha(self):
        calls=[]
        def fixture(path):
            calls.append(path)
            return b'<script src="/_next/static/example.js"></script>' if path=="/login" else json.dumps({"release_sha":SHA,"ready":True}).encode()
        verify(SHA,fixture)
        self.assertEqual(calls,["/api/livez","/api/readyz","/login"])

    def test_wrong_release_or_unready_fails_before_login(self):
        for data in ({"release_sha":"b"*40,"ready":True},{"release_sha":SHA,"ready":False}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                verify(SHA,lambda _path:json.dumps(data).encode())

    def test_missing_login_asset_fails(self):
        with self.assertRaises(ValueError):
            verify(SHA,lambda path:b'<html>unavailable</html>' if path=="/login" else json.dumps({"release_sha":SHA,"ready":True}).encode())


class LocalShellGateTests(unittest.TestCase):
    def test_invalid_or_missing_credentials_fail_before_ssh(self):
        script=Path(__file__).resolve().parents[1]/"request_operations_production_release.sh"
        minimal={"PATH":os.environ["PATH"],"RELEASE_SHA":SHA}
        for fixture in (
            {"OPS_HOST":"-oCommand","OPS_PORT":"22"},
            {"OPS_HOST":"localhost","OPS_PORT":"22"},
            {"OPS_HOST":"localhost","OPS_PORT":"99999","OPS_PRIVATE_KEY":"test-only","OPS_HOST_KEY":"test-only"},
            {"OPS_HOST":"localhost","OPS_PORT":"22","OPS_PRIVATE_KEY":"test-only","OPS_HOST_KEY":"invalid-pin"},
        ):
            with self.subTest(fixture=fixture):
                r=subprocess.run(["bash",str(script)],env=minimal|fixture,capture_output=True,text=True,timeout=5)
                self.assertNotEqual(r.returncode,0)
                self.assertNotIn("test-only",r.stdout+r.stderr)
                self.assertNotIn("invalid-pin",r.stdout+r.stderr)
                self.assertNotIn("Connection refused",r.stdout+r.stderr)


if __name__ == "__main__":
    unittest.main()
