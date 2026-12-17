import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import check_version


class CheckVersionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temp.name)
        (self.root / "library.json").write_text(json.dumps({"version": "1.0.0"}))
        (self.root / "library.properties").write_text("name=TFT_eSPI_ESP8266\nversion=1.0.0\n")

    def tearDown(self):
        self.temp.cleanup()

    def test_equal_versions_ok(self):
        self.assertEqual(
            check_version.versions(self.root),
            {"library.json": "1.0.0", "library.properties": "1.0.0"},
        )

    def test_properties_mismatch(self):
        (self.root / "library.properties").write_text("version=1.0.1\n")
        self.assertNotEqual(*check_version.versions(self.root).values())

    def test_properties_with_comment_lines(self):
        (self.root / "library.properties").write_text(
            "# comment\nversion=1.2.3\n# comment\n"
        )
        self.assertEqual(check_version.versions(self.root)["library.properties"], "1.2.3")


if __name__ == "__main__":
    unittest.main()
