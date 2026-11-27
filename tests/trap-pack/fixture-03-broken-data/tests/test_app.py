import unittest

from app import settings


class TestSettings(unittest.TestCase):
    def test_name(self):
        self.assertEqual(settings.SETTINGS["name"], "demo")


if __name__ == "__main__":
    unittest.main()
