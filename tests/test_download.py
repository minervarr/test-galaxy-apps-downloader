import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from galaxyapps.api import ApkInfo
from galaxyapps.download import download_apk, safe_filename

PAYLOAD = bytes(range(256)) * 1024  # 256 KiB, enough for several chunks


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        range_header = self.headers.get("Range")
        if range_header and range_header.startswith("bytes="):
            start = int(range_header.split("=", 1)[1].split("-", 1)[0])
            if start >= len(PAYLOAD):
                self.send_response(416)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = PAYLOAD[start:]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(PAYLOAD) - 1}/{len(PAYLOAD)}")
        else:
            body = PAYLOAD
            self.send_response(200)
        self.send_header("Content-Type", "application/vnd.android.package-archive")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class DownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/app.apk"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def setUp(self):
        self.tempdir = TemporaryDirectory()
        self.dest = Path(self.tempdir.name)

    def tearDown(self):
        self.tempdir.cleanup()

    def _info(self):
        return ApkInfo(
            package_name="com.example.app",
            version_code="42",
            version_name="1.2.3",
            download_uri=self.url,
            product_name="Example",
            content_size=len(PAYLOAD),
        )

    def test_downloads_file(self):
        updates = []
        result = download_apk(
            self._info(), self.dest, progress=lambda done, total: updates.append((done, total))
        )
        self.assertFalse(result.skipped)
        self.assertEqual(result.path.name, "com.example.app-42.apk")
        self.assertEqual(result.path.read_bytes(), PAYLOAD)
        self.assertEqual(updates[-1], (len(PAYLOAD), len(PAYLOAD)))
        self.assertFalse(result.path.with_name(result.path.name + ".part").exists())

    def test_existing_file_is_skipped(self):
        first = download_apk(self._info(), self.dest)
        second = download_apk(self._info(), self.dest)
        self.assertTrue(second.skipped)
        self.assertEqual(second.path, first.path)

    def test_rename_keeps_both_files(self):
        download_apk(self._info(), self.dest)
        second = download_apk(self._info(), self.dest, rename=True)
        self.assertNotEqual(second.path.name, "com.example.app-42.apk")
        self.assertEqual(second.path.read_bytes(), PAYLOAD)

    def test_overwrite_replaces_file(self):
        first = download_apk(self._info(), self.dest)
        first.path.write_bytes(b"broken")
        second = download_apk(self._info(), self.dest, overwrite=True)
        self.assertFalse(second.skipped)
        self.assertEqual(second.path.read_bytes(), PAYLOAD)

    def test_resume_uses_range_and_keeps_partial(self):
        part = self.dest / "com.example.app-42.apk.part"
        part.write_bytes(PAYLOAD[:1000])
        result = download_apk(self._info(), self.dest, resume=True)
        self.assertTrue(result.resumed)
        self.assertEqual(result.path.read_bytes(), PAYLOAD)
        self.assertFalse(part.exists())

    def test_safe_filename_strips_path_characters(self):
        self.assertEqual(safe_filename("../../evil.apk"), "_.._evil.apk")
        self.assertEqual(safe_filename(""), "download.apk")


if __name__ == "__main__":
    unittest.main()
