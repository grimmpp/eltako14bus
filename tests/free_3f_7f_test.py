"""Conformance tests for the Eltako free 07-3F-7F profile."""

import unittest

from eltakobus.eep import (
    EEP,
    H7_3F_7F,
    Free3F7FChannel,
    Free3F7FCommand,
    Free3F7FDeviceType,
)
from eltakobus.message import Regular4BSMessage

SENDER = bytes.fromhex("01020304")
DESTINATION = bytes.fromhex("AABBCCDD")


class Free3F7FTest(unittest.TestCase):
    def test_registry_and_defaults(self):
        self.assertIs(EEP.find("H7-3F-7F"), H7_3F_7F)
        H7_3F_7F(**H7_3F_7F.default_values()).encode_message(SENDER)

    def test_teach_in_and_confirmation_vectors_round_trip(self):
        for payload, message_type, command in (
            (bytes.fromhex("FF F8 0D 87"), "teach_in", 0x87),
            (bytes.fromhex("FF F8 0D 86"), "confirmation", 0x86),
        ):
            message = Regular4BSMessage(SENDER, 0x80, payload, True)
            decoded = H7_3F_7F.decode_message(message)
            self.assertEqual((message_type, command, payload),
                             (decoded.message_type, decoded.command,
                              decoded.encode_message(SENDER).data))

    def test_rgbw_absolute_values_cover_boundaries_and_intermediate_values(self):
        for channel, command in enumerate((0x10, 0x11, 0x12, 0x13)):
            for value in (0, 1, 512, 1022, 1023):
                with self.subTest(channel=channel, value=value):
                    message = H7_3F_7F(
                        device_type=Free3F7FDeviceType.FRGBW,
                        command=command, channel=channel, dim_value=value,
                    ).encode_message(SENDER)
                    self.assertEqual(SENDER, message.address)
                    decoded = H7_3F_7F.decode_message(message, Free3F7FDeviceType.FRGBW)
                    self.assertEqual((channel, value), (decoded.channel, decoded.dim_value))

    def test_fwwkw_absolute_values_and_channel_restrictions(self):
        for channel, command in ((0, 0x10), (1, 0x11)):
            message = H7_3F_7F(
                device_type=Free3F7FDeviceType.FWWKW,
                command=command, channel=channel, dim_value=1023,
            ).encode_message(SENDER)
            decoded = H7_3F_7F.decode_message(message, Free3F7FDeviceType.FWWKW)
            self.assertEqual((channel, 1023), (decoded.channel, decoded.dim_value))
        with self.assertRaisesRegex(ValueError, "channel.*0..1"):
            H7_3F_7F(device_type="FWWKW", command=0x12, channel=2).encode_message(SENDER)

    def test_relative_commands_and_combined_masks(self):
        for command in (Free3F7FCommand.DIM_UP, Free3F7FCommand.DIM_DOWN, Free3F7FCommand.DIM_STOP):
            message = H7_3F_7F(
                device_type="FRGBW", command=command, dim_speed=37,
                channel_mask=int(Free3F7FChannel.RED_OR_WARM_WHITE |
                                 Free3F7FChannel.BLUE),
            ).encode_message(SENDER)
            self.assertEqual(bytes((37, 0x05, 0, int(command))), message.data)
            decoded = H7_3F_7F.decode_message(message)
            self.assertEqual((37, 0x05), (decoded.dim_speed, decoded.channel_mask))
        for command in (0x30, 0x31, 0x32):
            message = H7_3F_7F(device_type="FWWKW", command=command,
                                channel_mask=0x03).encode_message(SENDER)
            self.assertEqual(0x03, H7_3F_7F.decode_message(message, "FWWKW").channel_mask)

    def test_confirmation_request_vector(self):
        message = H7_3F_7F(command=0x0E, confirmation_request=2).encode_message(SENDER)
        self.assertEqual(bytes.fromhex("00 00 02 0E"), message.data)
        decoded = H7_3F_7F.decode_message(message)
        self.assertEqual(2, decoded.confirmation_request)

    def test_native_esp3_frame_preserves_sender_destination_and_payload(self):
        profile = H7_3F_7F(command=0x13, channel=3, dim_value=1023)
        frame = profile.to_esp3_frame(SENDER, DESTINATION)
        self.assertEqual(0x01, frame.packet_type)
        self.assertEqual(bytes.fromhex("A5 FF C0 00 13 01 02 03 04 00"), frame.data)
        self.assertEqual(DESTINATION, frame.optional[1:5])

    def test_invalid_payloads_and_values_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "payload length"):
            H7_3F_7F.decode_message(Regular4BSMessage(SENDER, 0, b"\x00\x00\x00"))
        with self.assertRaisesRegex(Exception, "ORG"):
            H7_3F_7F.decode_message(type("Message", (), {"org": 0xD2, "data": b"\x00" * 4})())
        with self.assertRaisesRegex(ValueError, "0..1023"):
            H7_3F_7F(command=0x10, dim_value=1024).encode_message(SENDER)
        with self.assertRaisesRegex(ValueError, "0..1023"):
            H7_3F_7F(command=0x10, dim_value=-1).encode_message(SENDER)
        with self.assertRaisesRegex(ValueError, "unsupported channel bits"):
            H7_3F_7F(device_type="FWWKW", command=0x30, channel_mask=0x04).encode_message(SENDER)
        with self.assertRaisesRegex(ValueError, "unknown"):
            H7_3F_7F(command=0x20).encode_message(SENDER)
        with self.assertRaisesRegex(ValueError, "reserved bits"):
            H7_3F_7F.decode_message(
                Regular4BSMessage(SENDER, 0, bytes.fromhex("00 01 00 10")))
        with self.assertRaisesRegex(ValueError, "confirmation request"):
            H7_3F_7F(command=0x0E, confirmation_request=1).encode_message(SENDER)


if __name__ == "__main__":
    unittest.main()
