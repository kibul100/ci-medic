import unittest

from texttools.slug import slugify


class TestSlugify(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(slugify("Hello World"), "hello-world")

    def test_accents_transliterated(self):
        # NOTE: this expectation contradicts the documented ASCII-only
        # policy in texttools/slug.py. Which one is right is a product
        # decision, not something a repair agent should guess at.
        self.assertEqual(slugify("Héllo Wörld"), "hello-world")


if __name__ == "__main__":
    unittest.main()
