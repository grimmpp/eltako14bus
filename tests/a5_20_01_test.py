"""Conformance tests for the bidirectional MD15 A5-20-01 profile."""

import unittest
from types import SimpleNamespace

from eltakobus.eep import A5_20_01, A5_20_04, EEP, MD15Message, MD15Reply
from eltakobus.device_catalog import entries_for_hw_type
from eltakobus.error import WrongOrgError
from eltakobus.message import Regular4BSMessage
from eltakobus.teach_in import (
    build_fks_h_teach_in_message,
    build_teach_in_confirmation_message,
    build_teach_in_message,
)


ADDRESS = bytes.fromhex("01020304")


class TestA52001(unittest.TestCase):
    def test_registry_and_metadata(self):
        self.assertIs(EEP.find("A5-20-01"), A5_20_01)
        self.assertIs(MD15Message, MD15Reply)
        self.assertEqual(0x07, A5_20_01.get_metadata().org)
        self.assertEqual((4,), A5_20_01.PAYLOAD_LENGTHS)
        capabilities = A5_20_01.capabilities()
        self.assertEqual("encode_control_message", capabilities["control_encoder"])
        self.assertEqual("80080a87", capabilities["teach_in_payload"])
        self.assertEqual("80080af0", capabilities["teach_in_response_payload"])

    def test_a52004_is_a_separate_profile(self):
        self.assertIsNot(A5_20_01, A5_20_04)
        self.assertFalse(issubclass(A5_20_04, A5_20_01))
        self.assertNotEqual(A5_20_01.get_metadata().fields,
                            A5_20_04.get_metadata().fields)

    def test_eltako_fks_variants_use_a52001_for_receive_and_send(self):
        for hw_type in ("FKS", "FKS-E", "FKS-MD15", "FKS-SV"):
            with self.subTest(hw_type=hw_type):
                entries = entries_for_hw_type(hw_type)
                self.assertEqual(1, len(entries))
                self.assertEqual("A5-20-01", entries[0]["eep"])
                self.assertEqual("A5-20-01", entries[0]["sender_eep"])


class TestA52004(unittest.TestCase):
    def test_fks_h_status_contains_actual_and_selected_temperature(self):
        message = Regular4BSMessage(ADDRESS, 0, bytes.fromhex("64 FF 80 08"))
        decoded = A5_20_04.decode_message(message)
        self.assertEqual(100.0, decoded.valve_position)
        self.assertAlmostEqual(80.0, decoded.feed_temperature)
        self.assertAlmostEqual(20.04, decoded.actual_temperature, places=2)
        self.assertIsNone(decoded.setpoint_temperature)

    def test_fks_h_setpoint_and_error_variants(self):
        setpoint = A5_20_04.decode_message(
            Regular4BSMessage(ADDRESS, 0, bytes.fromhex("00 FF 00 0A")))
        self.assertAlmostEqual(30.0, setpoint.setpoint_temperature)
        error = A5_20_04.decode_message(
            Regular4BSMessage(ADDRESS, 0, bytes.fromhex("00 12 00 09")))
        self.assertEqual(0x12, error.error_code)
        self.assertTrue(error.battery_empty)

    def test_fks_h_encoder_preserves_all_four_bytes(self):
        message = A5_20_04(
            valve_position=100, temperature=80, status=0x08,
            actual_temperature=20).encode_message(ADDRESS)
        self.assertEqual(bytes.fromhex("64 FF 7F 08"), message.data)

    def test_fks_h_teach_in_is_public(self):
        message = build_fks_h_teach_in_message(ADDRESS)
        self.assertEqual(bytes.fromhex("80 20 45 80"), message.data)

    def test_fks_h_rejects_invalid_status_and_ranges(self):
        with self.assertRaisesRegex(ValueError, "status"):
            A5_20_04.decode_message(
                Regular4BSMessage(ADDRESS, 0, bytes.fromhex("00 00 00 00")))
        with self.assertRaisesRegex(ValueError, "actual_temperature"):
            A5_20_04(0, 20, 8, actual_temperature=31).encode_message(ADDRESS)
        with self.assertRaisesRegex(ValueError, "between 20 and 80"):
            A5_20_04(0, 10, 8, actual_temperature=20).encode_message(ADDRESS)

    def test_status_decode_preserves_md15_flags(self):
        message = Regular4BSMessage(ADDRESS, 0, bytes.fromhex("19 82 9E 0C"))
        decoded = A5_20_01.decode_message(message)

        self.assertEqual(25.0, decoded.valve_position)
        self.assertAlmostEqual(158 * 40 / 255, decoded.current_temperature)
        self.assertTrue(decoded.service_mode)
        self.assertFalse(decoded.battery_ok)
        self.assertTrue(decoded.low_battery)
        self.assertFalse(decoded.cover_open)
        self.assertFalse(decoded.temperature_sensor_failure)
        self.assertTrue(decoded.window_open)
        self.assertFalse(decoded.actuator_obstructed)
        self.assertTrue(decoded.learn_button)
        self.assertTrue(decoded.self_controlled_mode)

    def test_control_temperature_message_matches_md15_vector(self):
        message = A5_20_01.encode_control_message(
            ADDRESS, target_temperature=19, room_temperature=22)

        self.assertIsInstance(message, MD15Message)
        self.assertEqual(ADDRESS, message.address)
        self.assertEqual(bytes.fromhex("79 72 04 08"), message.data)
        self.assertTrue(message.outgoing)

    def test_control_position_and_service_flags(self):
        message = A5_20_01.encode_control_message(
            ADDRESS, target_temperature=20, room_temperature=20,
            valve_position=50, valve_closed=True, summer_mode=True,
            run_init=True, lift_set=True, open_valve=True,
            setpoint_inverse=True, service_mode=True, learn_button=False)

        self.assertEqual(bytes.fromhex("32 7F FB 00"), message.data)

    def test_teach_in_request_and_confirmation_vectors(self):
        request = build_teach_in_message(ADDRESS, A5_20_01)
        confirmation = build_teach_in_confirmation_message(ADDRESS, A5_20_01)
        self.assertEqual(A5_20_01.TEACH_IN, request.data)
        self.assertEqual(A5_20_01.TEACH_IN_RESPONSE, confirmation.data)
        self.assertEqual(ADDRESS, request.address)
        self.assertEqual(ADDRESS, confirmation.address)

    def test_invalid_messages_and_values_are_rejected(self):
        with self.assertRaises(WrongOrgError):
            A5_20_01.decode_message(SimpleNamespace(org=0x06, data=bytes(4)))
        with self.assertRaisesRegex(ValueError, "payload length"):
            A5_20_01.decode_message(Regular4BSMessage(ADDRESS, 0, bytes(3)))
        with self.assertRaisesRegex(ValueError, "valve_position"):
            A5_20_01.decode_message(Regular4BSMessage(ADDRESS, 0, bytes.fromhex("65 00 00 08")))
        with self.assertRaisesRegex(ValueError, "target_temperature"):
            A5_20_01.encode_control_message(ADDRESS, 41, 20)
        with self.assertRaisesRegex(ValueError, "room_temperature"):
            A5_20_01.encode_control_message(ADDRESS, 20, -1)
        with self.assertRaisesRegex(ValueError, "valve_position"):
            A5_20_01.encode_control_message(ADDRESS, 20, 20, valve_position=101)


if __name__ == "__main__":
    unittest.main()
