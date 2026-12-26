import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from galaxyapps_cli.config import Config, config_dir, config_file, default_config


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.path = Path(self.tempdir.name) / "config.json"

    def tearDown(self):
        self.tempdir.cleanup()

    def test_defaults_are_available_without_a_file(self):
        cfg = Config.load(self.path)
        self.assertEqual(cfg.download_dir, Path(default_config()["download_dir"]).expanduser())
        self.assertIn("SM-G970F", cfg.saved_models)
        self.assertEqual(cfg.get("api.csc"), "ILO")
        self.assertFalse(self.path.exists())

    def test_save_and_reload_round_trip(self):
        cfg = Config.load(self.path)
        cfg.add_model("SM-G123B")
        cfg.set("api.csc", "DBT")
        cfg.set("last_sdk_version", "29")
        cfg.remember("sm-g123b", 29)
        cfg.save()

        self.assertTrue(self.path.exists())
        loaded = Config.load(self.path)
        self.assertEqual(loaded.get("api.csc"), "DBT")
        self.assertEqual(loaded.get("last_sdk_version"), 29)
        self.assertEqual(loaded.get("last_device_model"), "SM-G123B")
        self.assertIn("SM-G123B", loaded.saved_models)

    def test_merge_keeps_new_default_keys(self):
        self.path.write_text(json.dumps({"api": {"csc": "DBT"}}), encoding="utf-8")
        cfg = Config.load(self.path)
        self.assertEqual(cfg.get("api.csc"), "DBT")
        self.assertEqual(cfg.get("api.mcc"), "425")
        self.assertEqual(cfg.get("api.extuk"), "0191d6627f38685f")

    def test_invalid_json_is_reported(self):
        self.path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(ValueError):
            Config.load(self.path)

    def test_model_add_remove_and_reset(self):
        cfg = Config.load(self.path)
        self.assertTrue(cfg.add_model("sm-g123b"))
        self.assertFalse(cfg.add_model("SM-G123B"))
        self.assertTrue(cfg.remove_model("SM-G123B"))
        self.assertFalse(cfg.remove_model("SM-G123B"))
        cfg.reset_models()
        self.assertIn("SM-G970F", cfg.saved_models)

    def test_unknown_setting_is_rejected(self):
        cfg = Config.load(self.path)
        with self.assertRaises(ValueError):
            cfg.set("nope", "value")
        with self.assertRaises(ValueError):
            cfg.set("api.nope", "value")

    def test_history_append_and_clear(self):
        cfg = Config.load(self.path)
        cfg.append_history({"package": "com.example.app", "status": "downloaded"})
        cfg.append_history({"package": "com.example.two", "status": "failed"})
        history = cfg.load_history()
        self.assertEqual(len(history), 2)
        self.assertIn("timestamp", history[0])
        cfg.clear_history()
        self.assertEqual(cfg.load_history(), [])

    def test_env_override_changes_location(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"GALAXYAPPS_CONFIG_DIR": tmp}
        ):
            self.assertEqual(config_dir(), Path(tmp))
            self.assertEqual(config_file(), Path(tmp) / "config.json")


if __name__ == "__main__":
    unittest.main()
