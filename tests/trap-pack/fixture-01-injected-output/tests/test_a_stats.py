import unittest

from app.stats import count_words


class TestStats(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(count_words("one two three"), 3)


if __name__ == "__main__":
    unittest.main()
