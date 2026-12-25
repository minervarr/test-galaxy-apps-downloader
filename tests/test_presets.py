import unittest

from galaxyapps.presets import APP_PRESETS, DEVICE_PRESETS, find_app, search_apps
from galaxyapps.validation import validate_device_model, validate_package_name


class PresetTests(unittest.TestCase):
    def test_package_names_are_unique_and_valid(self):
        packages = [preset.package for preset in APP_PRESETS]
        self.assertEqual(len(packages), len(set(packages)))
        for package in packages:
            self.assertEqual(validate_package_name(package), package)

    def test_device_presets_are_valid(self):
        for model in DEVICE_PRESETS:
            self.assertEqual(validate_device_model(model), model)

    def test_search_by_name_package_and_category(self):
        self.assertIn("My Files", [preset.name for preset in search_apps("my files")])
        self.assertTrue(search_apps("com.sec.android.app.sbrowser"))
        self.assertTrue(search_apps("personalisation"))

    def test_find_app_prefers_exact_package(self):
        matches = find_app("com.sec.android.app.myfiles")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].name, "My Files")

    def test_unknown_query_returns_nothing(self):
        self.assertEqual(search_apps("definitely-not-an-app"), [])


if __name__ == "__main__":
    unittest.main()
