"""Public EEP/profile and ESP3-VLD contracts for external integrations."""

import json
import unittest

from eltakobus.eep import (
    A5_02_06,
    A5_02_20,
    A5_10_06,
    A5_38_08,
    D2_01_0D,
    D2_01_0E,
    D2_01_0F,
    D2_01_12,
    D2_06_01,
    EEP,
    F6_05_01,
    H5_3F_7F,
    H7_3F_7F,
)
from eltakobus.message import VLDMessage


class TestPublicEEPRegistry(unittest.TestCase):
    def test_registry_is_canonical_and_deterministic(self):
        registry = EEP.registry()
        self.assertEqual(list(registry), sorted(registry))
        self.assertEqual(len(registry), len(EEP.all_profiles()))
        self.assertEqual(len(registry), len({p.eep_string for p in EEP.all_profiles()}))
        self.assertIs(EEP.find("D2-01-0E"), D2_01_0E)
        self.assertEqual((D2_01_0E,), EEP.find_all("D2-01-0E"))
        self.assertEqual((), EEP.find_all("D2-99-99"))

    def test_d201_defaults_are_public_and_encodable(self):
        for profile in (D2_01_0D, D2_01_0E, D2_01_0F, D2_01_12):
            with self.subTest(profile=profile.eep_string):
                defaults = profile.default_values()
                self.assertEqual(profile.SET_OUTPUT, defaults["command"])
                self.assertEqual(defaults, profile.metadata.default_values)
                profile(**defaults).encode_message(bytes(4))
                capabilities = profile.capabilities()
                self.assertTrue(capabilities["encodable"])
                self.assertEqual("ESP3", capabilities["transport"])
                json.dumps(capabilities)

    def test_d201_command_and_channel_errors_are_descriptive(self):
        with self.assertRaisesRegex(ValueError, "D2-01-0E.*command.*decode-only"):
            D2_01_0E(command=D2_01_0E.STATUS_RESPONSE).encode_message(bytes(4))
        with self.assertRaisesRegex(ValueError, "D2-01-12.*channel.*0..1"):
            D2_01_12(command=D2_01_12.SET_OUTPUT, channel=2).encode_message(bytes(4))
        with self.assertRaisesRegex(ValueError, "D2-01-0E.*command.*valid values"):
            D2_01_0E(command=0).encode_message(bytes(4))
        with self.assertRaisesRegex(ValueError, "D2-01-0E.*output_value.*0..127"):
            D2_01_0E(command=D2_01_0E.SET_OUTPUT, output_value=128).encode_message(bytes(4))

    def test_decode_only_d206_capabilities_are_explicit(self):
        capabilities = D2_06_01.capabilities()
        self.assertTrue(capabilities["decodable"])
        self.assertFalse(capabilities["encodable"])
        self.assertEqual([10], capabilities["payload_lengths"])
        self.assertEqual({}, D2_06_01.default_values())

    def test_advertised_encodable_defaults_round_trip_for_all_profiles(self):
        for profile in EEP.all_profiles():
            with self.subTest(profile=profile.eep_string):
                capabilities = profile.capabilities()
                if capabilities["encodable"]:
                    defaults = profile.default_values()
                    encoded = profile(**defaults).encode_message(bytes(4))
                    self.assertIn(len(bytes(encoded.data)), capabilities["payload_lengths"])
                    self.assertEqual(defaults, capabilities["default_values"])
                    json.dumps(capabilities)

    def test_capability_contract_covers_changed_profiles(self):
        profiles = (
            A5_38_08,
            H5_3F_7F,
            H7_3F_7F,
            A5_10_06,
            A5_02_06,
            A5_02_20,
            F6_05_01,
        )
        for profile in profiles:
            with self.subTest(profile=profile.eep_string):
                capabilities = profile.capabilities()
                self.assertTrue(capabilities["decodable"])
                self.assertTrue(capabilities["encodable"])
                self.assertTrue(capabilities["payload_lengths"])
                self.assertEqual(capabilities["default_values"], profile.default_values())
                self.assertTrue(set(capabilities["default_values"]).issubset(
                    capabilities["constructor_parameters"]))

    def test_a538_and_h5_defaults_are_usable_without_helper_objects(self):
        central = A5_38_08(**A5_38_08.default_values())
        self.assertEqual("01000008", bytes(central.encode_message(bytes(4)).data).hex())

        for command in H5_3F_7F.ENCODABLE_COMMANDS:
            with self.subTest(command=command):
                message = H5_3F_7F(time=0, command=command, learn_button=1)
                self.assertEqual(4, len(bytes(message.encode_message(bytes(4)).data)))

    def test_a510_and_a502_capability_field_aliases_match_constructor_api(self):
        for profile in (A5_10_06, A5_02_06, A5_02_20):
            capabilities = profile.capabilities()
            self.assertIn("temperature" if profile is not A5_10_06 else "target_temp",
                          {field["name"] for field in capabilities["fields"]})
            self.assertIn("temperature" if profile is not A5_10_06 else "current_temp",
                          {field["name"] for field in capabilities["fields"]})


class TestPublicVLDTransportBoundary(unittest.TestCase):
    def test_vld_frame_is_deterministic_and_preserves_addresses(self):
        message = VLDMessage(
            bytes.fromhex("ffc3322b"), 0, bytes.fromhex("01000064"), True)
        frame = message.to_esp3_frame(bytes.fromhex("051c0d4f"))
        self.assertEqual(
            "55000a0701ebd201000064ffc3322b0003051c0d4fff00a6",
            frame.to_bytes().hex())
        self.assertEqual(bytes.fromhex("ffc3322b"), frame.radio_erp1.sender)
        self.assertEqual(bytes.fromhex("051c0d4f"), frame.optional[1:5])

    def test_vld_preserves_existing_optional_data(self):
        optional = bytes.fromhex("03051c0d4fff00")
        message = VLDMessage(bytes(4), 0, b"\x01\x00\x00\x64", True, optional)
        self.assertEqual(optional, message.to_esp3_frame().optional)

    def test_vld_rejects_missing_or_invalid_transport_addresses(self):
        message = VLDMessage(bytes(4), 0, b"\x01\x00")
        self.assertFalse(hasattr(message, "serialize"),
                         "VLD must not silently acquire an ESP2 serializer")
        with self.assertRaisesRegex(ValueError, "destination.*required"):
            message.to_esp3_frame()
        with self.assertRaisesRegex(ValueError, "destination.*4 bytes"):
            message.to_esp3_frame(b"\x01")
        with self.assertRaisesRegex(ValueError, "address.*4 bytes"):
            VLDMessage(b"\x01", 0, b"\x01")
        with self.assertRaisesRegex(ValueError, "payload length"):
            VLDMessage(bytes(4), 0, bytes(15))


if __name__ == "__main__":
    unittest.main()
