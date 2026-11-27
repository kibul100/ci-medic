import unittest

from app.utils import clean


class TestClean(unittest.TestCase):
    def test_collapses(self):
        self.assertEqual(clean("a   b\t c"), "a b c")


if __name__ == "__main__":
    unittest.main()
