#!/usr/bin/env python3
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from map_pipeline import validate_otmm


class MinimapValidationTests(unittest.TestCase):
    def make_otmm(self):
        block = zlib.compress(bytes(64 * 64 * 3))
        return (b'OTMM' + struct.pack('<HHIH', 14, 1, 0, 0) +
                struct.pack('<HHBH', 64, 128, 7, len(block)) + block +
                struct.pack('<HHB', 65535, 65535, 255))

    def run_validation(self, content):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.otmm'
            path.write_bytes(content)
            return validate_otmm(path)

    def test_valid_block(self):
        self.assertEqual(self.run_validation(self.make_otmm()), 1)

    def test_truncation_and_invalid_header_are_rejected(self):
        valid = self.make_otmm()
        for content in (valid[:-1], b'BAD!' + valid[4:], valid + b'extra'):
            with self.subTest(length=len(content)), self.assertRaises((ValueError, zlib.error)):
                self.run_validation(content)

    def test_corrupted_compressed_block_is_rejected(self):
        valid = bytearray(self.make_otmm())
        valid[22] ^= 0xff
        with self.assertRaises((ValueError, zlib.error)):
            self.run_validation(valid)


if __name__ == '__main__':
    unittest.main()
