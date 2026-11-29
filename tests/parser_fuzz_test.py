"""Deterministic bounded-input robustness tests for stream parsers."""

import random
import unittest

from eltakobus.esp2_frame import ESP2FrameParser
from eltakobus.esp3_frame import ESP3Frame, ESP3FrameParser
from eltakobus.message import classify_message


class ParserFuzzTest(unittest.TestCase):
    def test_esp2_parser_accepts_arbitrary_bounded_chunks(self):
        parser = ESP2FrameParser(max_errors=8)
        randomizer = random.Random(0xEE502)
        for _ in range(400):
            chunk = bytes(randomizer.randrange(256) for _ in range(randomizer.randrange(32)))
            parser.feed(chunk)
            self.assertLessEqual(len(parser.buffered_bytes), 14)
            self.assertLessEqual(len(parser.errors), 8)

    def test_esp3_parser_accepts_arbitrary_bounded_chunks(self):
        parser = ESP3FrameParser(max_data_length=32, max_optional_length=8, max_errors=8)
        randomizer = random.Random(0xEE503)
        for _ in range(400):
            chunk = bytes(randomizer.randrange(256) for _ in range(randomizer.randrange(32)))
            parser.feed(chunk)
            self.assertLessEqual(len(parser.buffered_bytes), 6 + 32 + 8 + 1)
            self.assertLessEqual(len(parser.errors), 8)

    def test_valid_esp3_frame_survives_noise_and_corruption(self):
        parser = ESP3FrameParser(max_errors=8)
        valid = ESP3Frame(4, b"\x01\x02", b"\x03").to_bytes()
        corrupted = bytearray(valid)
        corrupted[-1] ^= 0xFF
        frames = parser.feed(b"noise" + bytes(corrupted) + valid)
        self.assertEqual([ESP3Frame(4, b"\x01\x02", b"\x03")], frames)
        self.assertTrue(parser.errors)

    def test_message_classification_is_total_for_arbitrary_bounded_input(self):
        randomizer = random.Random(0xC1A55)
        for _ in range(1000):
            data = bytes(randomizer.randrange(256) for _ in range(randomizer.randrange(40)))
            result = classify_message(data)
            self.assertTrue(result is None or isinstance(result, type))


if __name__ == "__main__":
    unittest.main()
