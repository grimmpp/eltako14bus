"""Keep the generated-style EEP reference aligned with runtime metadata."""

import unittest

from tools.validate_eep_reference import validate


class EEPReferenceValidationTest(unittest.TestCase):
    def test_reference_covers_registered_profiles_and_fields(self):
        self.assertEqual([], validate())


if __name__ == "__main__":
    unittest.main()
