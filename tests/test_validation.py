import unittest

from galaxyapps.validation import (
    ValidationError,
    validate_device_model,
    validate_package_name,
    validate_sdk_version,
)


class DeviceModelTests(unittest.TestCase):
    def test_accepts_common_models(self):
        for model in ("SM-G970F", "sm-a515f", "SM-S928B", "SM-T860"):
            self.assertEqual(validate_device_model(model), model.upper())

    def test_rejects_bad_models(self):
        for model in ("G970F", "SM-", "SM_G970F", "SM-G970F-extra", ""):
            with self.assertRaises(ValidationError):
                validate_device_model(model)


class SdkTests(unittest.TestCase):
    def test_accepts_range(self):
        self.assertEqual(validate_sdk_version("19"), 19)
        self.assertEqual(validate_sdk_version(34), 34)

    def test_rejects_out_of_range_or_text(self):
        for value in ("18", "100", "abc", "", None):
            with self.assertRaises(ValidationError):
                validate_sdk_version(value)


class PackageTests(unittest.TestCase):
    def test_preserves_case(self):
        # Samsung ships com.sec.android.easyMover; package IDs are case-sensitive.
        self.assertEqual(
            validate_package_name("com.sec.android.easyMover"),
            "com.sec.android.easyMover",
        )

    def test_rejects_bad_packages(self):
        for package in ("myfiles", "com..app", "1com.app", "com.class.app", ""):
            with self.assertRaises(ValidationError):
                validate_package_name(package)


if __name__ == "__main__":
    unittest.main()
