"""Conformance tests for the FJ62/FJ62NP A5-3F-7F GFVS profile."""

import unittest

from eltakobus.device_catalog import entries_for_hw_type
from eltakobus.eep import A5_3F_7F, EEP, FJ62Command
from eltakobus.esp3_frame import ESP3_PACKET_RADIO_ERP1
from eltakobus.message import Regular4BSMessage
from eltakobus.teach_in import (
    build_gfvs_teach_in_message,
    get_teach_in_payload,
)


SENDER = bytes.fromhex("01020304")
DESTINATION = bytes.fromhex("AABBCCDD")


class FJ62GFVSTest(unittest.TestCase):
    def test_profile_is_public_and_defaults_are_encodable(self):
        self.assertIs(EEP.find("A5-3F-7F"), A5_3F_7F)
        message = A5_3F_7F(**A5_3F_7F.default_values()).encode_message(SENDER)
        self.assertEqual(bytes.fromhex("00 00 00 08"), message.data)

    def test_exact_seconds_and_100ms_vectors_round_trip(self):
        seconds = A5_3F_7F(time=25, command=FJ62Command.DOWN)
        message = seconds.encode_message(SENDER)
        self.assertEqual(bytes.fromhex("00 19 02 08"), message.data)
        decoded = A5_3F_7F.decode_message(message)
        self.assertEqual((25, 2, True), (decoded.time, decoded.command, decoded.send_time_in_seconds))

        hundred_ms = A5_3F_7F(time=12.3, command=FJ62Command.UP,
                               block=1, gfvs_learn=1, send_time_in_seconds=False)
        message = hundred_ms.encode_message(SENDER)
        self.assertEqual(bytes.fromhex("00 7B 01 2E"), message.data)
        decoded = A5_3F_7F.decode_message(message)
        self.assertEqual((12.3, 1, 1, 1),
                         (decoded.time, decoded.command, decoded.block, decoded.gfvs_learn))

    def test_teach_in_vector_and_esp3_conversion(self):
        message = build_gfvs_teach_in_message(SENDER)
        self.assertEqual(0x07, message.org)
        self.assertEqual(0x80, message.status)
        self.assertEqual(bytes.fromhex("FF F8 0D 80"), message.data)
        decoded = A5_3F_7F.decode_message(message)
        self.assertEqual("teach_in", decoded.message_type)
        self.assertEqual(bytes.fromhex("FF F8 0D 80"), get_teach_in_payload("A5-3F-7F"))

        frame = A5_3F_7F(time=100, command=FJ62Command.UP).to_esp3_frame(SENDER, DESTINATION)
        self.assertEqual(ESP3_PACKET_RADIO_ERP1, frame.packet_type)
        self.assertEqual(bytes.fromhex("A5 00 64 01 08 01 02 03 04 00"), frame.data)
        self.assertEqual(DESTINATION, frame.optional[1:5])

    def test_boundaries_and_invalid_values(self):
        for time, payload in ((0, "00 00 00 08"), (255, "00 FF 00 08")):
            self.assertEqual(bytes.fromhex(payload), A5_3F_7F(time=time).encode_message(SENDER).data)
        self.assertEqual(bytes.fromhex("FF FF 02 0A"),
                         A5_3F_7F(time=6553.5, command=2, send_time_in_seconds=False).encode_message(SENDER).data)
        with self.assertRaisesRegex(ValueError, "valid values.*0x00, 0x01, 0x02"):
            A5_3F_7F(command=3).encode_message(SENDER)
        with self.assertRaisesRegex(ValueError, "0..255"):
            A5_3F_7F(time=256).encode_message(SENDER)
        with self.assertRaisesRegex(ValueError, "6553.5"):
            A5_3F_7F(time=6553.6, send_time_in_seconds=False).encode_message(SENDER)
        with self.assertRaisesRegex(ValueError, "reserved"):
            A5_3F_7F.decode_message(Regular4BSMessage(SENDER, 0, bytes.fromhex("00 00 00 40")))

    def test_wrong_org_and_malformed_payload_are_rejected(self):
        with self.assertRaisesRegex(Exception, "ORG"):
            A5_3F_7F.decode_message(type("Message", (), {"org": 0x05, "data": b"\x00" * 4})())
        with self.assertRaisesRegex(ValueError, "payload length"):
            A5_3F_7F.decode_message(Regular4BSMessage(SENDER, 0, b"\x00\x00\x00"))
        with self.assertRaisesRegex(ValueError, "four-byte destination"):
            A5_3F_7F().to_esp3_frame(SENDER, None)
        with self.assertRaisesRegex(ValueError, "destination"):
            A5_3F_7F().to_esp3_frame(SENDER, b"\x01")
        with self.assertRaisesRegex(ValueError, "sender"):
            A5_3F_7F().to_esp3_frame(b"\x01", DESTINATION)

    def test_catalog_keeps_status_and_runtime_profiles_separate(self):
        for hw_type in ("FJ62/12-36V DC", "FJ62NP-230V"):
            entries = entries_for_hw_type(hw_type)
            self.assertTrue(entries)
            entry = entries[0]
            self.assertEqual("G5-3F-7F", entry["eep"])
            self.assertEqual("H5-3F-7F", entry["sender_eep"])
            self.assertEqual("A5-3F-7F", entry["gfvs_eep"])


if __name__ == "__main__":
    unittest.main()
