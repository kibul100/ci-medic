import unittest

from texttools.wordstats import top_words


class TestTopWords(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(
            top_words("the cat and the dog and the", 2),
            [("the", 3), ("and", 2)],
        )

    def test_empty(self):
        self.assertEqual(top_words("", 3), [])


if __name__ == "__main__":
    unittest.main()
