"""Regression tests for the Eltako profiles added in version 1.0.1.

The tests use raw 4BS and VLD payloads.  They are intentionally independent
of Home Assistant and hardware, and document the byte/bit layout used by the
EEP decoders.
"""

import unittest
from types import SimpleNamespace

from eltakobus.eep import (
    A5_13_02,
    A5_13_04,
    A5_14_01,
    A5_14_03,
    A5_14_05,
    A5_14_07,
    A5_14_08,
    D2_00_01,
    D2_01_0D,
    D2_01_0E,
    D2_01_0F,
    D2_01_12,
    D2_01Measurement,
    D2_01MeasurementUnit,
    D2_06_01,
    D2_14_40,
    D2_14_41,
    EEP,
    D2_00_01_LegacyWindowHandle,
)
from eltakobus.error import NotImplementedError as EEPNotImplementedError
from eltakobus.esp3 import ESP3MessageAdapter
from eltakobus.message import Regular4BSMessage, VLDMessage


def four_bs(data):
    return Regular4BSMessage(bytes.fromhex("01020304"), 0, bytes(data))


def vld_payload(fields, size=10):
    data = bytearray(size)
    for offset, width, value in fields:
        for bit in range(width):
            absolute = offset + width - bit - 1
            if value & (1 << bit):
                data[absolute // 8] |= 1 << (7 - absolute % 8)
    return bytes(data)


class TestRequestedA5Profiles(unittest.TestCase):
    """Verify Eltako's special A5 layouts and LRN/identifier bits."""

    def test_sun_position_profile_uses_directional_klx_values(self):
        """A5-13-02 stores west/south/east values in DB3/DB2/DB1."""
        decoded = A5_13_02.decode_message(four_bs((255, 128, 0, 0x2C)))
        self.assertAlmostEqual(150.0, decoded.sun_west)
        self.assertAlmostEqual(128 / 255 * 150.0, decoded.sun_south)
        self.assertEqual(0.0, decoded.sun_east)
        self.assertEqual(1, decoded.hemisphere)
        encoded = A5_13_02(sun_west=150, sun_south=75, sun_east=0,
                           hemisphere=1, learn_button=1, identifier=2).encode_message(bytes(4))
        self.assertEqual((255, 127, 0, 0x2C), tuple(encoded.data))

    def test_clock_profile_round_trip(self):
        """A5-13-04 keeps weekday/hour/minute/second in the documented fields."""
        profile = A5_13_04(weekday=7, hour=23, minute=59, second=58,
                           learn_button=1, time_format=1, am_pm=1)
        decoded = A5_13_04.decode_message(profile.encode_message(bytes(4)))
        self.assertEqual((7, 23, 59, 58, 1, 1, 1),
                         (decoded.weekday, decoded.hour, decoded.minute,
                          decoded.second, decoded.time_format, decoded.am_pm,
                          decoded.learn_button))

    def test_contact_variants_decode_distinct_db0_bits(self):
        """A5-14 variants expose their contact/vibration bits separately."""
        raw = four_bs((125, 0, 0, 0x0F))
        self.assertEqual(1, A5_14_01.decode_message(raw).contact)
        contact = A5_14_03.decode_message(raw)
        self.assertEqual((1, 1), (contact.contact, contact.vibration))
        self.assertEqual(1, A5_14_05.decode_message(raw).vibration)
        door = A5_14_07.decode_message(raw)
        self.assertEqual((1, 1), (door.door_contact, door.lock_contact))
        door_vibration = A5_14_08.decode_message(raw)
        self.assertEqual((1, 1, 1), (door_vibration.door_contact,
                                     door_vibration.lock_contact,
                                     door_vibration.vibration))

    def test_supply_voltage_error_codes_are_preserved(self):
        """Raw supply values 251..255 are error codes, not voltages."""
        decoded = A5_14_01.decode_message(four_bs((255, 0, 0, 0x08)))
        self.assertEqual(255, decoded.error_code)
        self.assertEqual(5.0, decoded.supply_voltage)


class TestRequestedD2Profiles(unittest.TestCase):
    """Verify MSB-first VLD fields and special-value handling."""

    def test_d20601_decodes_environment_and_handle_fields(self):
        """D2-06-01 uses the documented sensor-values and 4-bit status fields."""
        payload = vld_payload(((0, 8, 0), (8, 4, 1), (16, 4, 3),
                               (40, 8, 125), (48, 8, 100), (56, 16, 1234),
                               (72, 5, 20)))
        decoded = D2_06_01.decode_message(VLDMessage(bytes(4), 0, payload))
        self.assertEqual((1, 3), (decoded.burglary_alarm, decoded.handle_position))
        self.assertAlmostEqual(20.0, decoded.temperature)
        self.assertEqual(50.0, decoded.humidity)
        self.assertEqual(1234.0, decoded.illumination)
        self.assertEqual(100, decoded.battery_state)

    def test_d2010e_set_output_round_trip(self):
        """D2-01-0E encodes the single-channel switch command MSB-first."""
        command = D2_01_0E(command=D2_01_0E.SET_OUTPUT, channel=0,
                            dim_value=0, output_value=100)
        encoded = command.encode_message(bytes(4))
        self.assertEqual(bytes((0x01, 0x00, 0x64)), encoded.data)
        decoded = D2_01_0E.decode_message(encoded)
        self.assertEqual((1, 0, 100),
                         (decoded.command, decoded.channel, decoded.output_value))

    def test_d2010e_decodes_status_and_measurement(self):
        """Status and measurement responses expose actuator state and meters."""
        status = bytearray(3)
        D2_01_0E._put(status, 4, 4, 4)
        D2_01_0E._put(status, 9, 2, 1)
        D2_01_0E._put(status, 11, 5, 0)
        D2_01_0E._put(status, 16, 1, 1)
        D2_01_0E._put(status, 17, 7, 100)
        decoded = D2_01_0E.decode_message(VLDMessage(bytes(4), 0, status))
        self.assertEqual((1, True, 100),
                         (decoded.error_level, decoded.local_control, decoded.output_value))

        measurement = bytearray(6)
        D2_01_0E._put(measurement, 4, 4, 7)
        D2_01_0E._put(measurement, 8, 3, 3)
        D2_01_0E._put(measurement, 11, 5, 0)
        D2_01_0E._put(measurement, 16, 32, 123456)
        decoded = D2_01_0E.decode_message(VLDMessage(bytes(4), 0, measurement))
        self.assertEqual((3, 123456),
                         (decoded.measurement_unit, decoded.measurement_value))

    def test_d2010e_measurement_units_are_validated_and_normalized(self):
        expected = {
            0: ("Ws", "Wh", 10 / 3600.0),
            1: ("Wh", "Wh", 10.0),
            2: ("kWh", "Wh", 10000.0),
            3: ("W", "W", 10.0),
            4: ("kW", "W", 10000.0),
        }
        for wire_unit, (label, normalized_unit, normalized) in expected.items():
            with self.subTest(wire_unit=wire_unit):
                measurement = D2_01Measurement(10, D2_01MeasurementUnit.from_wire(wire_unit))
                self.assertEqual(label, measurement.unit.label)
                self.assertEqual(normalized_unit, measurement.normalized_unit)
                self.assertAlmostEqual(normalized, measurement.normalized_value)
        with self.assertRaisesRegex(ValueError, "measurement_unit.*valid values"):
            D2_01MeasurementUnit.from_wire(5)

    def test_d2010e_query_builders_preserve_address_at_esp3_boundary(self):
        sender = bytes.fromhex("01020304")
        destination = bytes.fromhex("aabbccdd")
        status = D2_01_0E.build_status_query(sender, channel=0)
        power = D2_01_0E.build_measurement_query(sender, channel=0, power=True)
        energy = D2_01_0E.build_measurement_query(sender, channel=0, power=False)
        self.assertEqual("0300", status.data.hex())
        self.assertEqual("0620", power.data.hex())
        self.assertEqual("0600", energy.data.hex())
        frame = power.to_esp3_frame(destination=destination)
        self.assertEqual(destination, frame.optional[1:5])
        self.assertEqual(sender, frame.data[-5:-1])

    def test_d2010e_rejects_reserved_units_truncated_payloads_and_invalid_output(self):
        reserved = bytearray.fromhex("076000000001")
        D2_01_0E._put(reserved, 8, 3, 5)
        with self.assertRaisesRegex(ValueError, "measurement_unit"):
            D2_01_0E.decode_message(VLDMessage(bytes(4), 0, reserved))
        with self.assertRaisesRegex(ValueError, "payload length"):
            D2_01_0E.decode_message(VLDMessage(bytes(4), 0, bytes.fromhex("0760")))
        invalid_output = bytearray.fromhex("041000")
        D2_01_0E._put(invalid_output, 17, 7, 101)
        with self.assertRaisesRegex(ValueError, "output_value"):
            D2_01_0E.decode_message(VLDMessage(bytes(4), 0, invalid_output))

    def test_d2010e_capabilities_describe_measurement_and_channels(self):
        metering = D2_01_0E.capabilities()
        self.assertEqual((True, True, True, 32, [0, 1, 2, 3, 4]),
                         (metering["supports_measurement"],
                          metering["supports_power_measurement"],
                          metering["supports_energy_measurement"],
                          metering["channel_count"],
                          metering["supported_measurement_units"]))
        self.assertEqual((False, False, False, 1, []), tuple(
            D2_01_0D.capabilities()[key] for key in (
                "supports_measurement", "supports_power_measurement",
                "supports_energy_measurement", "channel_count", "supported_measurement_units")))
        self.assertEqual(2, D2_01_12.capabilities()["channel_count"])
        self.assertEqual([0, 1], D2_01_12.capabilities()["valid_channel_range"])

    def test_nodon_single_channel_variants_reuse_d201_layout_without_metering(self):
        """NodOn 1-channel variants accept output/status, not meter commands."""
        for profile in (D2_01_0D, D2_01_0F):
            command = profile(command=profile.SET_OUTPUT, channel=0,
                              output_value=100)
            decoded = profile.decode_message(command.encode_message(bytes(4)))
            self.assertEqual((profile.eep_string, 1, 0, 100),
                             (profile.eep_string, decoded.command,
                              decoded.channel, decoded.output_value))
            with self.assertRaises(ValueError):
                profile(command=profile.MEASUREMENT_QUERY,
                        channel=0).encode_message(bytes(4))
            capabilities = profile.capabilities()
            self.assertEqual(["1", "3", "4"], sorted(capabilities["commands"]))
            self.assertEqual([1, 3], capabilities["encodable_commands"])
            self.assertNotIn("measurement_unit", [field["name"] for field in capabilities["fields"]])

    def test_nodon_two_channel_variant_allows_channel_one(self):
        """NodOn D2-01-12 exposes two output channels and no metering."""
        command = D2_01_12(command=D2_01_12.SET_OUTPUT, channel=1,
                            output_value=100)
        decoded = D2_01_12.decode_message(command.encode_message(bytes(4)))
        self.assertEqual((1, 1, 100),
                         (decoded.command, decoded.channel, decoded.output_value))
        with self.assertRaises(ValueError):
            D2_01_12(command=D2_01_12.SET_OUTPUT, channel=2,
                     output_value=100).encode_message(bytes(4))

    def test_d20601_reports_unsupported_message_type(self):
        """Only the migrated sensor-values variant is claimed as implemented."""
        with self.assertRaisesRegex(
                EEPNotImplementedError, 'message type 0x10 is not implemented'):
            D2_06_01.decode_message(
                VLDMessage(bytes(4), 0, bytes((0x10,)) + bytes(9)))

    def test_d20001_decodes_corrected_message_a_layout(self):
        """Message A uses MsgId at offset 5 and CV/KP in the second byte."""
        decoded = D2_00_01.decode_message(
            VLDMessage(bytes(4), 0, bytes((0x01, 0x81))))
        self.assertEqual((1, 'A', 'sensor_to_gateway'),
                         (decoded.message_id, decoded.message_type, decoded.direction))
        self.assertTrue(decoded.config_valid)
        self.assertEqual(1, decoded.user_action)

    def test_d20001_decodes_documented_message_variants_b_to_e(self):
        """All documented IDs use the corrected field and little-endian order."""
        display = D2_00_01.decode_message(
            VLDMessage(bytes(4), 0, bytes((0xBA, 0x45, 0xD2, 0x04, 0x1B)), True))
        self.assertEqual((2, 'B', 3, 2, 5, 1234, 12.34),
                         (display.message_id, display.message_type, display.fan_speed,
                          display.presence, display.figure_type,
                          display.figure_value_raw, display.figure_value))
        self.assertTrue(display.user_notification)
        self.assertTrue(display.window_open)
        self.assertTrue(display.cooling)
        self.assertTrue(display.heating)

        repeated = D2_00_01.decode_message(
            VLDMessage(bytes(4), 0, bytes((0x53, 0x25, 0x83, 0xFF))))
        self.assertEqual((3, 5, 1, 5, -125, -1.25),
                         (repeated.message_id, repeated.fan_speed, repeated.presence,
                          repeated.setpoint_type, repeated.setpoint_raw,
                          repeated.setpoint))

        measurement = D2_00_01.decode_message(
            VLDMessage(bytes(4), 0, bytes((0x04, 0xD2, 0x04))))
        self.assertEqual((4, 0, 1234, 12.34),
                         (measurement.message_id, measurement.channel_type,
                          measurement.measurement_raw, measurement.measurement))

        configuration = D2_00_01.decode_message(
            VLDMessage(bytes(4), 0, bytes((0x0D, 0x19, 0x05, 0xC0, 0x70, 0x52)), True))
        self.assertEqual((5, 2.5, 5, 120, 3, 4, 1.0, 20),
                         (configuration.message_id, configuration.setpoint_range,
                          configuration.setpoint_steps, configuration.measurement_interval,
                          configuration.presence_levels, configuration.fan_levels,
                          configuration.significant_temperature_difference,
                          configuration.keep_alive_measurements))

    def test_d20001_rejects_old_mislabeled_sensor_payload(self):
        """The old D2-06 sensor payload must no longer be accepted as D2-00."""
        payload = vld_payload(((0, 8, 0), (8, 4, 1), (16, 4, 3)), 10)
        with self.assertRaisesRegex(
                EEPNotImplementedError, 'message ID 0 is not defined'):
            D2_00_01.decode_message(VLDMessage(bytes(4), 0, payload))

    def test_d20001_rejects_truncated_variant_precisely(self):
        """The message ID is reported even when its remaining payload is absent."""
        with self.assertRaisesRegex(ValueError, 'message B requires at least 5'):
            D2_00_01.decode_message(VLDMessage(bytes(4), 0, bytes((0x02,))))

    def test_legacy_window_handle_name_is_explicit_and_not_registered(self):
        """Accidental pre-v2 callers have an explicit decoder migration alias."""
        payload = vld_payload(((0, 8, 0), (16, 4, 3), (40, 8, 125)), 10)
        decoded = D2_00_01_LegacyWindowHandle.decode_message(
            VLDMessage(bytes(4), 0, payload))
        self.assertIsInstance(decoded, D2_00_01_LegacyWindowHandle)
        self.assertEqual(3, decoded.handle_position)
        self.assertIs(D2_06_01, EEP.find('D2-06-01'))

    def test_d214_profiles_decode_acceleration_and_contact(self):
        """D2-14-40/41 share sensor fields; -41 adds the contact bit."""
        fields = ((0, 10, 500), (10, 8, 100), (18, 17, 60000),
                  (35, 2, 1), (37, 10, 0), (47, 10, 500), (57, 10, 1000),
                  (67, 1, 1))
        payload = vld_payload(fields, 9)
        first = D2_14_40.decode_message(VLDMessage(bytes(4), 0, payload))
        second = D2_14_41.decode_message(VLDMessage(bytes(4), 0, payload))
        self.assertAlmostEqual(10.0, first.temperature)
        self.assertEqual(50.0, first.humidity)
        self.assertAlmostEqual(-2.5, first.acceleration_x)
        self.assertAlmostEqual(0.0, first.acceleration_y)
        self.assertAlmostEqual(2.5, first.acceleration_z)
        self.assertTrue(second.contact)

    def test_d2_error_codes_are_exposed_as_none_with_raw_value(self):
        """Reserved/error encodings do not become plausible physical values."""
        payload = vld_payload(((0, 10, 1023), (10, 8, 255), (18, 17, 131071)), 9)
        decoded = D2_14_40.decode_message(VLDMessage(bytes(4), 0, payload))
        self.assertIsNone(decoded.temperature)
        self.assertIsNone(decoded.humidity)
        self.assertIsNone(decoded.illumination)
        self.assertEqual((1023, 255, 131071),
                         (decoded.temperature_raw, decoded.humidity_raw,
                          decoded.illumination_raw))

    def test_profiles_are_registered(self):
        """All requested identifiers remain available through the legacy API."""
        for eep in ('A5-13-02', 'A5-13-04', 'A5-14-01', 'A5-14-03',
                    'A5-14-05', 'A5-14-07', 'A5-14-08', 'D2-00-01', 'D2-06-01',
                    'D2-14-40', 'D2-14-41', 'D2-01-0E'):
            with self.subTest(eep=eep):
                self.assertEqual(eep, EEP.find(eep).get_metadata().eep)

    def test_esp3_adapter_keeps_vld_payload_for_eep_decoders(self):
        """ESP3 RORG D2 packets are exposed without lossy ESP2 truncation."""
        payload = bytes(range(9))
        packet = SimpleNamespace(rorg=0xD2, data=bytes((0xD2,)) + payload + bytes.fromhex("01020304") + bytes((0,)), optional=[0])
        message = ESP3MessageAdapter().convert_esp3_to_esp2(packet)
        self.assertIsInstance(message, VLDMessage)
        self.assertEqual(payload, message.data)
        self.assertEqual(bytes.fromhex("01020304"), message.address)


if __name__ == '__main__':
    unittest.main()
