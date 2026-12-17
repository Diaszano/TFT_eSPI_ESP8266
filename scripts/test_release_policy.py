import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class ReleasePolicyTests(unittest.TestCase):
    def test_release_bumps_every_version_file(self):
        config = json.loads((ROOT / ".releaserc.json").read_text())
        plugins = {plugin[0]: plugin[1] for plugin in config["plugins"] if isinstance(plugin, list)}
        self.assertEqual(plugins["@semantic-release/git"]["assets"], ["CHANGELOG.md", "library.json", "library.properties"])
        prepare = plugins["@semantic-release/exec"]["prepareCmd"].replace("${nextRelease.version}", "9.8.7")
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "scripts").mkdir()
            for name in ("library.json", "library.properties", "scripts/check_version.py"):
                shutil.copyfile(ROOT / name, root / name)
            # The command ends with scripts/check_version.py, so a file left behind fails it
            result = subprocess.run(["bash", "-euo", "pipefail", "-c", prepare], cwd=root, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("version OK 9.8.7", result.stdout)
            current = json.loads((ROOT / "library.json").read_text())["version"]
            # Only the version changes
            for name in ("library.json", "library.properties"):
                self.assertEqual((root / name).read_text(), (ROOT / name).read_text().replace(current, "9.8.7", 1), name)

    def test_metadata_test_accepts_future_consistent_versions(self):
        for version in ("1.0.1", "2.0.0"):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as directory:
                root = pathlib.Path(directory)
                (root / "scripts").mkdir()
                for name in ("library.json", "library.properties", "keywords.txt"):
                    shutil.copyfile(ROOT / name, root / name)
                for name in ("test_package_check.py", "package_check.py", "check_version.py"):
                    shutil.copyfile(ROOT / "scripts" / name, root / "scripts" / name)
                manifest = json.loads((root / "library.json").read_text())
                old = manifest["version"]
                manifest["version"] = version
                (root / "library.json").write_text(json.dumps(manifest))
                properties = (root / "library.properties").read_text().replace(f"version={old}\n", f"version={version}\n")
                (root / "library.properties").write_text(properties)
                result = subprocess.run([sys.executable, "-m", "unittest", "scripts/test_package_check.py", "-q"], cwd=root, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                result = subprocess.run([sys.executable, "scripts/check_version.py"], cwd=root, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(f"version OK {version}", result.stdout)
                (root / "library.properties").write_text(properties.replace(f"version={version}\n", "version=0.0.0\n"))
                result = subprocess.run([sys.executable, "scripts/check_version.py"], cwd=root, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
