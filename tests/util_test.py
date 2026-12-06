"""Tests for the public utility enum representations."""

import unittest

from eltakobus.util import DefaultEnum


class PlainEnum(DefaultEnum):
    VALUE = 7


class DescribedEnum(DefaultEnum):
    VALUE = (7, 0x2A, "A described value")


class CustomValueEnum(DefaultEnum):
    VALUE = (7, 0x2A, "A described value")


CustomValueEnum._value_repr_ = staticmethod(lambda value: "0x%02X" % value)


class DefaultEnumRepresentationTest(unittest.TestCase):
    def test_repr_without_custom_value_renderer(self):
        value = PlainEnum.VALUE
        self.assertEqual("<PlainEnum.VALUE: 7 >", repr(value))
        self.assertEqual(repr(value), f"{value!r}")

    def test_repr_with_custom_value_renderer(self):
        value = CustomValueEnum.VALUE
        self.assertEqual(
            '<CustomValueEnum.VALUE: 0x07 "42""A described value">',
            repr(value),
        )
        self.assertEqual(repr(value), f"{value!r}")

    def test_repr_with_code_and_description(self):
        value = DescribedEnum.VALUE
        self.assertEqual(
            '<DescribedEnum.VALUE: 7 "42""A described value">',
            repr(value),
        )

    def test_normal_f_string_formatting_remains_enum_string(self):
        self.assertEqual("PlainEnum.VALUE", f"{PlainEnum.VALUE}")


if __name__ == "__main__":
    unittest.main()
