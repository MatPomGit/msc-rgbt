"""Offline downloader tests; no network or source images required."""
import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import download_flir as flir


class Response(io.BytesIO):
    def __init__(self, content, status=200, headers=None):
        super().__init__(content)
        self.status = status
        self.headers = headers or {}


class DownloadTests(unittest.TestCase):
    def test_owner_links_and_reject_other_host(self):
        parser = flir.PortalLinks()
        parser.feed('<a href="/dataset/parts/FLIR_ADAS_v2.zip.00">part</a>')
        self.assertEqual(parser.links["FLIR_ADAS_v2.zip.00"], flir.PORTAL
                         + "dataset/parts/FLIR_ADAS_v2.zip.00")
        with self.assertRaises(ValueError):
            parser.feed('<a href="https://example.com/FLIR_ADAS_v2.zip.00">part</a>')

    def test_verified_existing_file_skips_network(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "part"
            path.write_bytes(b"abc")
            md5 = hashlib.md5(b"abc", usedforsecurity=False).hexdigest()
            with patch.object(flir.OPENER, "open") as opener:
                self.assertEqual(flir.download(flir.PORTAL, path, md5),
                                 hashlib.sha256(b"abc").hexdigest())
                opener.assert_not_called()
            with self.assertRaises(ValueError):
                flir.download(flir.PORTAL, path, "0" * 32)
            self.assertEqual(path.read_bytes(), b"abc")

    def test_resume_and_range_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "part.partial"
            path.write_bytes(b"abc")
            response = Response(b"def", 206, {"Content-Range": "bytes 3-5/6"})
            with patch.object(flir.OPENER, "open", return_value=response) as opener:
                flir.transfer(flir.PORTAL, path)
                self.assertEqual(opener.call_args.args[0].get_header("Range"), "bytes=3-")
            self.assertEqual(path.read_bytes(), b"abcdef")
            response = Response(b"x", 206, {"Content-Range": "bytes 0-0/1"})
            with patch.object(flir.OPENER, "open", return_value=response):
                with self.assertRaises(ValueError):
                    flir.transfer(flir.PORTAL, path)
            self.assertEqual(path.read_bytes(), b"abcdef")

    def test_server_ignores_range_safely(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "part.partial"
            path.write_bytes(b"OLD")
            response = Response(b"new", 200, {"Content-Length": "3"})
            with patch.object(flir.OPENER, "open", return_value=response):
                flir.transfer(flir.PORTAL, path)
            self.assertEqual(path.read_bytes(), b"new")

    def test_owner_checksum_inventory(self):
        self.assertEqual(len(flir.PART_MD5), 12)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "md5sums_parts.txt"
            path.write_text("\n".join(f"{h}  {n}" for n, h in flir.PART_MD5.items()))
            self.assertEqual(flir.read_checksum_list(path), flir.PART_MD5)
            path.write_text("0" * 32 + "  FLIR_ADAS_v2.zip.00")
            with self.assertRaises(ValueError):
                flir.read_checksum_list(path)


if __name__ == "__main__":
    unittest.main()
