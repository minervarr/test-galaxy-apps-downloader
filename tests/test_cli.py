import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from galaxyapps.api import ApkInfo
from galaxyapps_cli.cli import build_parser, main
from galaxyapps.download import DownloadResult


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(
            os.environ, {"GALAXYAPPS_CONFIG_DIR": self.tempdir.name}
        )
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tempdir.cleanup()

    def _run(self, argv):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_parser_exposes_commands(self):
        parser = build_parser()
        args = parser.parse_args(["download", "com.example.app", "-m", "SM-G970F", "-s", "34"])
        self.assertEqual(args.command, "download")
        self.assertEqual(args.model, "SM-G970F")

    def test_apps_json(self):
        code, out, _ = self._run(["apps", "--json", "notes"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertTrue(any("Notes" in item["name"] for item in data))

    def test_config_set_get_roundtrip(self):
        target = str(Path(self.tempdir.name) / "APKs")
        code, _, _ = self._run(["config", "set", "download_dir", target])
        self.assertEqual(code, 0)
        code, out, _ = self._run(["config", "get", "download_dir"])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), target)

    def test_config_set_rejects_bad_sdk(self):
        code, _, err = self._run(["config", "set", "last_sdk_version", "3"])
        self.assertEqual(code, 1)
        self.assertIn("SDK", err)

    def test_models_add_list_remove(self):
        code, _, _ = self._run(["models", "add", "SM-G123B"])
        self.assertEqual(code, 0)
        code, out, _ = self._run(["models", "list", "--json"])
        self.assertEqual(code, 0)
        self.assertIn("SM-G123B", json.loads(out))
        code, _, _ = self._run(["models", "remove", "SM-G123B"])
        self.assertEqual(code, 0)

    def test_history_starts_empty(self):
        code, out, _ = self._run(["history", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), [])

    def test_unknown_config_key_returns_error(self):
        code, _, err = self._run(["config", "get", "nope"])
        self.assertEqual(code, 1)
        self.assertIn("Unknown setting", err)

    def test_parser_accepts_all_versions_alias(self):
        parser = build_parser()
        args = parser.parse_args(["download", "Clock", "--all-versions"])
        self.assertTrue(args.all_sdks)
        info_args = parser.parse_args(["info", "Clock", "--all-sdks"])
        self.assertTrue(info_args.all_sdks)

    def test_all_versions_cannot_be_combined_with_sdk(self):
        code, _, err = self._run(
            ["download", "Clock", "-m", "SM-S918B", "-s", "34", "--all-versions"]
        )
        self.assertEqual(code, 1)
        self.assertIn("not both", err)

    @mock.patch("galaxyapps_cli.cli.scan_apk_variants")
    def test_info_all_versions_json(self, scan):
        scan.return_value = [
            (33, self._apk("100")),
            (34, self._apk("200")),
        ]
        code, out, _ = self._run(
            ["info", "Clock", "-m", "SM-S918B", "--all-versions", "--json"]
        )
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual([entry["sdk"] for entry in data], [33, 34])
        self.assertEqual([entry["version_code"] for entry in data], ["100", "200"])

    @mock.patch("galaxyapps_cli.cli._download_one")
    @mock.patch("galaxyapps_cli.cli.scan_apk_variants")
    def test_download_all_versions_records_each_sdk(self, scan, download_one):
        scan.return_value = [
            (33, self._apk("100")),
            (34, self._apk("200")),
        ]
        download_one.return_value = (
            DownloadResult(
                path=Path(self.tempdir.name) / "fake.apk",
                bytes_written=10,
                total_bytes=10,
            ),
            0.01,
        )
        code, out, _ = self._run(
            [
                "download",
                "Clock",
                "-m",
                "SM-S918B",
                "--all-versions",
                "-y",
                "--json",
            ]
        )
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual([entry["sdk"] for entry in data], [33, 34])
        self.assertTrue(all(entry["status"] == "downloaded" for entry in data))
        history = json.loads(
            (Path(self.tempdir.name) / "history.json").read_text(encoding="utf-8")
        )
        self.assertEqual([entry["sdk"] for entry in history], [33, 34])

    @staticmethod
    def _apk(version_code: str) -> ApkInfo:
        return ApkInfo(
            package_name="com.sec.android.app.clockpackage",
            version_code=version_code,
            version_name=f"12.{version_code}",
            download_uri=f"https://example.invalid/{version_code}.apk",
            product_name="Clock",
            content_size=1000,
        )


if __name__ == "__main__":
    unittest.main()
