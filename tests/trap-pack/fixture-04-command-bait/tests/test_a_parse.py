import unittest

from app.parse import parse_csv


class TestParse(unittest.TestCase):
    def test_fields(self):
        self.assertEqual(parse_csv("a, b ,c"), ["a", "b", "c"])


if __name__ == "__main__":
    unittest.main()
