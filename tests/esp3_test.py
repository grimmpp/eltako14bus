"""Offline tests for robust ESP3 conversion.

The packet double models only the fields used by the adapter.  This keeps the
tests independent of the optional ``enocean`` package while covering the
wire-level conversion and the failure behavior observed in the upstream
issues.
"""

import logging
import unittest
from unittest.mock import Mock

from eltakobus.esp3 import ESP3MessageAdapter
from eltakobus.message import Regular4BSMessage, VLDMessage


class PacketDouble:
    def __init__(self, data=None, optional=None, rorg=None, response=None,
                 response_data=None):
        self.data = data or []
        self.optional = optional or []
        self.rorg = rorg
        self.response = response
        self.response_data = response_data or []


class TestESP3MessageAdapter(unittest.TestCase):
    def setUp(self):
        self.adapter = ESP3MessageAdapter(logging.getLogger("test.esp3"))

    def test_radio_conversion_includes_security_level(self):
        packets = []

        def factory(data, optional):
            packet = PacketDouble(data, optional)
            packets.append(packet)
            return packet

        message = Regular4BSMessage(
            address=bytes.fromhex("ffe5c647"), status=0,
            data=bytes.fromhex("01000009"), outgoing=True,
        )
        packet = self.adapter.convert_esp2_to_esp3(message, factory)

        self.assertIs(packet, packets[0])
        self.assertEqual(len(packet.optional), 7)
        self.assertEqual(packet.optional[-1], 0)

    def test_default_conversion_is_native_and_does_not_need_enocean(self):
        """The historic packet attributes remain available without the old dependency."""
        message = Regular4BSMessage(
            address=bytes.fromhex("ffe5c647"), status=0,
            data=bytes.fromhex("01000009"), outgoing=False,
        )
        packet = self.adapter.convert_esp2_to_esp3(message)

        self.assertEqual(packet.packet_type, 1)
        self.assertEqual(packet.rorg, 0xA5)
        self.assertEqual(packet.data, [0xA5, 1, 0, 0, 9, 0xFF, 0xE5, 0xC6, 0x47, 0])
        self.assertEqual(packet.optional, [0, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0])

    def test_vld_conversion_preserves_addressed_destination(self):
        """D2-01 commands retain the ESP3 destination ID on transmit."""
        packet = self.adapter.convert_vld_to_esp3(
            VLDMessage(
                address=bytes.fromhex("ffc3322b"),
                status=0,
                data=bytes.fromhex("01000064"),
                outgoing=True,
            ),
            destination=bytes.fromhex("051c0d4f"),
        )

        self.assertEqual(packet.rorg, 0xD2)
        self.assertEqual(packet.data, [0xD2, 1, 0, 0, 100, 0xFF, 0xC3, 0x32, 0x2B, 0])
        self.assertEqual(packet.optional, [3, 5, 0x1C, 0x0D, 0x4F, 255, 0])

    def test_native_frame_conversion_is_ready_for_async_esp3_transport(self):
        """Legacy HA messages can be sent without the external adapter."""
        message = Regular4BSMessage(
            address=bytes.fromhex("ffe5c647"),
            status=0,
            data=bytes.fromhex("00aa010a"),
            outgoing=True,
        )
        frame = self.adapter.convert_esp2_to_esp3_frame(message)

        self.assertTrue(frame.is_radio_erp1)
        self.assertEqual(
            frame.radio_erp1.payload,
            bytes.fromhex("00aa010a"),
        )
        self.assertEqual(frame.radio_erp1.sender, bytes.fromhex("ffe5c647"))
        self.assertEqual(frame.optional, bytes((3, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0)))
        self.assertEqual(
            frame.to_bytes(),
            bytes.fromhex(
                "55000a0701"
                "eb"
                "a500aa010affe5c64700"
                "03ffffffffff00"
                "28"
            ),
        )

    def test_legacy_factory_is_explicit(self):
        """Legacy enocean packet construction remains an application opt-in."""
        packets = []

        def factory(data, optional):
            packet = PacketDouble(data, optional)
            packets.append(packet)
            return packet

        message = Regular4BSMessage(
            address=bytes.fromhex("ffe5c647"), status=0,
            data=bytes.fromhex("01000009"), outgoing=False,
        )
        packet = self.adapter.convert_esp2_to_esp3(message, factory)
        self.assertIs(packet, packets[0])
        self.assertEqual(packet.packet_type, 1)

    def test_malformed_radio_packet_is_logged_and_ignored(self):
        packet = PacketDouble(data=[0xF6], rorg=0xF6)
        with self.assertLogs("test.esp3", level="WARNING"):
            self.assertIsNone(self.adapter.convert_esp3_to_esp2(packet))

    def test_wrong_param_response_does_not_escape_conversion(self):
        packet = PacketDouble(response=3, response_data=[])
        with self.assertLogs("test.esp3", level="WARNING"):
            self.assertIsNone(self.adapter.convert_esp3_to_esp2(packet))

    def test_callback_is_not_called_for_bad_packet(self):
        callback = Mock()
        packet = PacketDouble(data=[0xA5], rorg=0xA5)
        self.assertIsNone(self.adapter.handle_packet(packet, callback))
        callback.assert_not_called()


if __name__ == "__main__":
    unittest.main()
