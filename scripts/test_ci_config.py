import json
import re
import unittest
import yaml
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


class CIConfigTests(unittest.TestCase):
    def test_native_tidy_uses_the_baseline_runner(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/lint.yml").read_text())
        self.assertEqual(workflow["jobs"]["lint"]["runs-on"], "ubuntu-24.04")

    def test_lint_workflow_uses_valid_python_module_commands(self):
        workflow = (ROOT / ".github/workflows/lint.yml").read_text()
        self.assertNotIn("python -m python -m", workflow)
        self.assertNotIn("python -m pip install", workflow)
        self.assertIn("uv sync --locked", workflow)

    def test_python_workflows_use_mise_and_uv_lock(self):
        for name in ("build", "docs", "fuzz", "hardware-validation-offline", "lint", "simulator"):
            workflow = (ROOT / f".github/workflows/{name}.yml").read_text()
            # Any full commit SHA: Dependabot moves the pin
            self.assertRegex(workflow, r"jdx/mise-action@[0-9a-f]{40}\b", name)
            self.assertIn("uv sync --locked", workflow, name)
            self.assertNotIn("actions/setup-python", workflow, name)
            self.assertNotIn("requirements-dev.txt", workflow, name)

    def test_lint_checks_downloaded_gitleaks_and_working_tree(self):
        workflow = (ROOT / ".github/workflows/lint.yml").read_text()
        self.assertIn('-o "gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz"', workflow)
        self.assertIn('tar -xzf "gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz" gitleaks', workflow)
        self.assertIn("gitleaks dir . --redact", workflow)

    def test_codeql_runs_the_shared_security_workflow(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/codeql.yml").read_text())
        self.assertEqual(workflow["permissions"], {})
        job = workflow["jobs"]["analyze"]
        # The required check is "<job id> / <job name of the shared workflow>"
        self.assertNotIn("name", job)
        self.assertEqual(job["uses"], "Diaszano/workflows/.github/workflows/security.yml@v2")
        self.assertEqual(job["permissions"], {"actions": "read", "contents": "read", "security-events": "write"})
        inputs = job["with"]
        self.assertIs(inputs["gitleaks"], False)
        self.assertIs(inputs["dependency-review"], False)
        self.assertEqual(inputs["codeql-languages"], "c-cpp")
        self.assertEqual(inputs["codeql-queries"], "")
        self.assertEqual(inputs["codeql-build"].splitlines(), [
            'uv sync --locked --python "$(mise which python)"',
            "make build-Colour_Test",
            "make build",
        ])

    def test_ruleset_targets_branch_and_default_branch_ref(self):
        ruleset = json.loads((ROOT / ".github/rulesets/main.json").read_text())
        self.assertEqual(ruleset["target"], "branch")
        self.assertEqual(ruleset["conditions"]["ref_name"]["include"], ["~DEFAULT_BRANCH"])
        required_checks = next(rule for rule in ruleset["rules"] if rule["type"] == "required_status_checks")["parameters"]["required_status_checks"]
        self.assertEqual(
            [check["context"] for check in required_checks],
            ["build", "arduino-build", "lint", "arduino-lint", "pio-pack", "pr-checks", "docs", "analyze / CodeQL"],
        )
        self.assertTrue(all(check["integration_id"] == 15368 for check in required_checks))

    def test_conventional_ruleset_patterns_and_automation_branches(self):
        ruleset = json.loads((ROOT / ".github/rulesets/conventional.json").read_text())
        rules = {rule["type"]: rule["parameters"]["pattern"] for rule in ruleset["rules"]}
        branch_pattern = re.compile(rules["branch_name_pattern"])
        commit_pattern = re.compile(rules["commit_message_pattern"])

        self.assertEqual(ruleset["conditions"]["ref_name"]["include"], ["~ALL"])
        for branch in ("feat/add-display", "fix/st7789-init", "main", "codex/execute-all-plans",
                       "codex/physical-hardware-validation",
                       "dependabot/github_actions/actions-08422bfd53", "ci/update-mise-tools"):
            self.assertRegex(branch, branch_pattern)
        for branch in ("feature/add-display", "Feat/add-display", "feat/Add-Display", "release-please--branches--main"):
            self.assertNotRegex(branch, branch_pattern)

        for message in ("feat: add display", "fix(st7789): initialize panel", "refactor!: change API",
                        "chore(release): 1.3.2 [skip ci]"):
            self.assertRegex(message, commit_pattern)
        for message in ("Add display", "Feat: add display", "fix: ", "feat add display"):
            self.assertNotRegex(message, commit_pattern)

    def test_pull_requests_are_checked_by_the_shared_action(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/lint.yml").read_text())
        job = workflow["jobs"]["pr-checks"]
        self.assertNotIn("name", job)
        self.assertEqual(job["if"], "github.event_name == 'pull_request'")
        self.assertEqual([step["uses"] for step in job["steps"]], ["Diaszano/workflows/actions/pr-checks@v2"])
        self.assertNotIn("pr-title", workflow["jobs"])

    def test_release_runs_semantic_release_on_main(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
        self.assertEqual(workflow[True]["push"]["branches"], ["main"])
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        job = workflow["jobs"]["release"]
        self.assertEqual(job["uses"], "Diaszano/workflows/.github/workflows/release.yml@v2")
        self.assertFalse((ROOT / "release-please-config.json").exists())
        self.assertFalse((ROOT / ".github/workflows/release-please.yml").exists())

    def test_docs_concurrency_is_scoped_by_ref(self):
        workflow = (ROOT / ".github/workflows/docs.yml").read_text()
        self.assertRegex(workflow, r"(?m)^  group: .*github\.ref")

    def test_pull_request_title_rechecks_after_edit(self):
        workflow = (ROOT / ".github/workflows/lint.yml").read_text()
        self.assertRegex(workflow, r"(?ms)^  pull_request:\n    types:.*\bedited\b")


    def test_required_jobs_run_effective_gates(self):
        workflows = {name: yaml.safe_load((ROOT / f".github/workflows/{name}.yml").read_text())
                     for name in ("build", "lint")}
        def runs(workflow, job):
            return [step["run"] for step in workflows[workflow]["jobs"][job]["steps"] if "run" in step]
        self.assertIn("make layout-check", runs("build", "build"))
        self.assertIn("make warnings", runs("build", "build"))
        self.assertIn("make test-compile", runs("build", "build"))
        self.assertIn("make format-check", runs("lint", "lint"))
        self.assertIn("make test-native", runs("lint", "lint"))
        self.assertIn("make test-host", runs("lint", "lint"))
        self.assertIn("make tidy-native", runs("lint", "lint"))
        self.assertIn("make test-python", runs("lint", "lint"))
        self.assertIn("make package-check", runs("lint", "pio-pack"))
        self.assertIn("make build-arduino", runs("build", "arduino-build"))
        for workflow in workflows.values():
            for job in workflow["jobs"].values():
                self.assertFalse(job.get("continue-on-error", False))
                for step in job["steps"]:
                    self.assertFalse(step.get("continue-on-error", False))

    def test_simulator_workflow_installs_ffmpeg_for_video_tests(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/simulator.yml").read_text())
        runs = [step["run"] for step in workflow["jobs"]["headless"]["steps"] if "run" in step]
        self.assertTrue(any("apt-get install" in run and "ffmpeg" in run for run in runs))

    def test_arduino_download_checks_exact_version_digest_and_core(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/build.yml").read_text())
        job = workflow["jobs"]["arduino-build"]
        self.assertEqual(job["env"]["ARDUINO_CLI_VERSION"], "1.3.1")
        self.assertEqual(job["env"]["ARDUINO_CLI_SHA256"],
                         "376428d7d45be640c00812a71612e1742edc2f5f9ee3742a2d6da7870e079588")
        commands = "\n".join(step.get("run", "") for step in job["steps"])
        self.assertIn("sha256sum -c -", commands)
        self.assertLess(commands.index("sha256sum -c -"), commands.index("tar -xzf"))
        self.assertIn("esp8266:esp8266@3.1.2", commands)
        self.assertEqual(job["permissions"], {"contents": "read"})

    def test_lint_runs_fuzz_smoke(self):
        workflow = (ROOT / ".github/workflows/lint.yml").read_text()
        self.assertIn("python3 tests/host/run.py --case scroll --fuzz", workflow)

    def test_fuzz_workflow_config(self):
        workflow_text = (ROOT / ".github/workflows/fuzz.yml").read_text()
        workflow = yaml.safe_load(workflow_text)
        self.assertEqual(workflow["permissions"], {})
        job = workflow["jobs"]["fuzz"]
        self.assertEqual(job["permissions"], {"contents": "read"})
        steps = job["steps"]
        step_commands = [s.get("run", "") for s in steps]
        self.assertTrue(any("python3 tests/host/run.py --case scroll --fuzz" in cmd for cmd in step_commands))
        self.assertRegex(workflow_text, r"actions/upload-artifact@[0-9a-f]{40}\b")
        self.assertIn("schedule:", workflow_text)
        self.assertIn("workflow_dispatch:", workflow_text)


if __name__ == "__main__":
    unittest.main()
