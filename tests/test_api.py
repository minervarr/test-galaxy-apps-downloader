import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

from galaxyapps.api import (
    ApiError,
    ApiNetworkError,
    ApiSettings,
    ApkInfo,
    build_url,
    parse_response,
    scan_apk_variants,
)
from galaxyapps.validation import ValidationError

SAMPLE = """<result>
<appId>com.sec.android.app.myfiles</appId>
<resultCode>1</resultCode>
<resultMsg>Download URI Available</resultMsg>
<downloadURI><![CDATA[https://example.invalid/prePost.apk?token=abc]]></downloadURI>
<contentSize>12307258</contentSize>
<versionCode>1150803531</versionCode>
<versionName>11.5.08.531</versionName>
<productId>000006639254</productId>
<productName><![CDATA[Samsung My Files]]></productName>
<serverType>PRD</serverType>
</result>
"""


class BuildUrlTests(unittest.TestCase):
    def test_query_contains_expected_parameters(self):
        url = build_url("com.sec.android.app.myfiles", "sm-g970f", 34)
        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        self.assertEqual(parsed.netloc, "vas.samsungapps.com")
        self.assertEqual(query["appId"], ["com.sec.android.app.myfiles"])
        self.assertEqual(query["deviceId"], ["SM-G970F"])
        self.assertEqual(query["sdkVer"], ["34"])
        self.assertEqual(query["mcc"], ["425"])
        self.assertEqual(query["csc"], ["ILO"])
        self.assertEqual(query["abiType"], ["64"])

    def test_custom_api_settings(self):
        settings = ApiSettings(csc="DBT", mcc="262", mnc="01")
        url = build_url("com.sec.android.app.myfiles", "SM-G970F", 29, settings)
        query = parse_qs(urlparse(url).query)
        self.assertEqual(query["csc"], ["DBT"])
        self.assertEqual(query["mcc"], ["262"])

    def test_rejects_bad_inputs(self):
        with self.assertRaises(ValidationError):
            build_url("not-a-package", "SM-G970F", 34)
        with self.assertRaises(ValidationError):
            build_url("com.sec.app", "G970F", 34)
        with self.assertRaises(ValidationError):
            build_url("com.sec.app", "SM-G970F", 10)


class ParseResponseTests(unittest.TestCase):
    def test_parses_success_response(self):
        info = parse_response(SAMPLE, "com.sec.android.app.myfiles")
        self.assertEqual(info.package_name, "com.sec.android.app.myfiles")
        self.assertEqual(info.version_code, "1150803531")
        self.assertEqual(info.version_name, "11.5.08.531")
        self.assertEqual(info.product_name, "Samsung My Files")
        self.assertEqual(info.content_size, 12307258)
        self.assertTrue(info.download_uri.startswith("https://example.invalid"))
        self.assertEqual(info.filename, "com.sec.android.app.myfiles-1150803531.apk")

    def test_accepts_legacy_success_code(self):
        xml = SAMPLE.replace("<resultCode>1</resultCode>", "<resultCode>1000</resultCode>")
        info = parse_response(xml, "com.sec.android.app.myfiles")
        self.assertEqual(info.result_code, "1000")

    def test_reports_samsung_error_with_friendly_message(self):
        xml = SAMPLE.replace(
            "<resultCode>1</resultCode>", "<resultCode>0</resultCode>"
        ).replace("Download URI Available", "No download")
        with self.assertRaises(ApiError) as caught:
            parse_response(xml, "com.sec.android.app.myfiles")
        self.assertEqual(caught.exception.result_code, "0")
        self.assertIn("no download", str(caught.exception).lower())

    def test_rejects_missing_download_uri(self):
        xml = SAMPLE.replace(
            "<downloadURI><![CDATA[https://example.invalid/prePost.apk?token=abc]]></downloadURI>",
            "",
        )
        with self.assertRaises(ApiError):
            parse_response(xml, "com.sec.android.app.myfiles")

    def test_rejects_malformed_xml(self):
        with self.assertRaises(ApiError):
            parse_response("<result><oops>", "com.sec.android.app.myfiles")


def _info(version_code: str) -> ApkInfo:
    return ApkInfo(
        package_name="com.sec.android.app.clockpackage",
        version_code=version_code,
        version_name=f"1.0.{version_code}",
        download_uri=f"https://example.invalid/{version_code}.apk",
        product_name="Clock",
        content_size=1000,
    )


class ScanVariantsTests(unittest.TestCase):
    @mock.patch("galaxyapps.api.fetch_apk_info")
    def test_scans_range_and_dedupes_version_codes(self, fetch):
        served = {33: _info("100"), 34: _info("200"), 35: _info("200")}

        def side_effect(package, model, sdk, settings=None, timeout=20.0):
            if sdk in served:
                return served[sdk]
            raise ApiError("not available", result_code="0")

        fetch.side_effect = side_effect
        variants = scan_apk_variants(
            "com.sec.android.app.clockpackage",
            "SM-S918B",
            sdk_min=33,
            sdk_max=35,
        )
        self.assertEqual(
            [(sdk, info.version_code) for sdk, info in variants],
            [(33, "100"), (34, "200")],
        )

    @mock.patch("galaxyapps.api.fetch_apk_info")
    def test_network_errors_are_not_swallowed(self, fetch):
        fetch.side_effect = ApiNetworkError("offline")
        with self.assertRaises(ApiNetworkError):
            scan_apk_variants(
                "com.sec.android.app.clockpackage",
                "SM-S918B",
                sdk_min=33,
                sdk_max=35,
            )


if __name__ == "__main__":
    unittest.main()
