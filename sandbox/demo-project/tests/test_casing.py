import unittest

from texttools.casing import title_case


class TestTitleCase(unittest.TestCase):
    def test_headline(self):
        self.assertEqual(title_case("the quick brown fox"), "The Quick Brown Fox")

    def test_single_word(self):
        self.assertEqual(title_case("hello"), "Hello")


if __name__ == "__main__":
    unittest.main()
