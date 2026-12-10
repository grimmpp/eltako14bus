"""Regression tests for the public transport and EEP helper APIs."""

import unittest

from eltakobus.eep import A5_10_06, A5_12_01
from eltakobus.transport_metrics import TransportMetrics


ADDRESS = bytes.fromhex("01020304")


class TestA51006Helpers(unittest.TestCase):
    def test_thermostat_priority_does_not_use_40_degree_sentinel(self):
        message = A5_10_06.encode_priority_command(
            ADDRESS, A5_10_06.ControllerPriority.THERMOSTAT,
            current_temp=20.0,
        )
        self.assertEqual(bytes.fromhex("70 00 7F 0E"), message.data)

    def test_non_thermostat_priority_requires_target(self):
        with self.assertRaisesRegex(ValueError, "target_temp"):
            A5_10_06.encode_priority_command(
                ADDRESS, A5_10_06.ControllerPriority.HOME_AUTOMATION,
            )

    def test_temperature_ranges_are_reported_before_byte_conversion(self):
        with self.assertRaisesRegex(ValueError, "target_temp"):
            A5_10_06(A5_10_06.HeaterMode.NORMAL, 41, 20).encode_message(ADDRESS)


class TestA51201MeterEncoding(unittest.TestCase):
    def test_db0_fields_round_trip_without_bit_overlap(self):
        message = A5_12_01(123456, 0x0A, 1, 0, 2).encode_message(ADDRESS)
        self.assertEqual(bytes.fromhex("01 E2 40 AA"), message.data)
        decoded = A5_12_01.decode_message(message)
        self.assertEqual(123456, decoded.meter_reading)
        self.assertEqual(0x0A, decoded.measurement_channel)
        self.assertEqual(1, decoded.learn_button)
        self.assertEqual(2, decoded.divisor)
        self.assertEqual(1234.56, decoded.scaled_meter_reading)

    def test_invalid_meter_fields_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "measurement_channel"):
            A5_12_01(0, 16, 0, 0, 0).encode_message(ADDRESS)
        with self.assertRaisesRegex(ValueError, "meter_reading"):
            A5_12_01(0x1000000, 0, 0, 0, 0).encode_message(ADDRESS)


class TestTransportMetricsDroppedMessages(unittest.TestCase):
    def test_dropped_messages_are_machine_readable(self):
        metrics = TransportMetrics()
        metrics.record_message("dropped", 3)
        snapshot = metrics.snapshot()
        self.assertEqual(3, snapshot.messages_dropped)
        self.assertEqual(3, snapshot.as_dict()["messages_dropped"])


if __name__ == "__main__":
    unittest.main()
