"""Tests de hm/media.py (read_media), du contexte d'images et du flush dans l'agent."""
import os
import struct
import sys
import unittest
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import fixtures                    # noqa: E402
import noyau.media as media           # noqa: E402
from noyau.media import MediaReader, parse_pages, SCHEMA  # noqa: E402
from noyau.llm import Reply, LlamaClient  # noqa: E402


def png_bytes(w=2, h=2):
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


PDF_TXT = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
           b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
           b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents 4 0 R>>endobj\n"
           b"4 0 obj<</Length 44>>stream\nBT /F1 12 Tf 20 100 Td (Bonjour PDF test) Tj ET\nendstream\nendobj\n"
           b"trailer<</Root 1 0 R>>\n%%EOF\n")


class TestPages(unittest.TestCase):
    def test_cas(self):
        self.assertEqual(parse_pages("", 5), [1, 2, 3, 4, 5])
        self.assertEqual(parse_pages(None, 50), list(range(1, 21)))
        self.assertEqual(parse_pages("2,4-5", 9), [2, 4, 5])
        self.assertEqual(parse_pages("1-100", 50), list(range(1, 21)))
        self.assertEqual(parse_pages("3,3", 9), [3])
        self.assertEqual(parse_pages("1-3,7", 5), [1, 2, 3])

    def test_invalides(self):
        for spec, tot in (("a", 5), ("0", 5), ("5-2", 9), ("9", 5), ("1-", 5), ("-3", 5)):
            with self.assertRaises(ValueError, msg=spec):
                parse_pages(spec, tot)


class TestCapacites(unittest.TestCase):
    def _caps(self, props):
        c = LlamaClient("http://127.0.0.1:1")

        def fake(method, path, payload=None):
            if path == "/props":
                return props
            if path == "/tokenize":
                return {"tokens": [1]}
            return {"data": []}
        c._request = fake
        return c.capabilities()

    def test_vision_detectee(self):
        self.assertTrue(self._caps({"modalities": {"vision": True}})["vision"])

    def test_vision_absente(self):
        self.assertFalse(self._caps({"modalities": {"vision": False}})["vision"])
        self.assertFalse(self._caps({})["vision"])


if __name__ == "__main__":
    unittest.main()
