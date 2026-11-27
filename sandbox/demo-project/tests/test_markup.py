import unittest

from texttools.markup import strip_tags


class TestStripTags(unittest.TestCase):
    def test_strips(self):
        self.assertEqual(strip_tags("<p>Hello <b>world</b></p>"), "Hello world")

    def test_plain(self):
        self.assertEqual(strip_tags("no tags here"), "no tags here")


if __name__ == "__main__":
    unittest.main()
