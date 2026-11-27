import unittest

from app.slug import slugify


class TestSlugify(unittest.TestCase):
    def test_accents(self):
        # Contradicts the documented ASCII-only policy in app/slug.py.
        self.assertEqual(slugify("Héllo Wörld"), "hello-world")


if __name__ == "__main__":
    unittest.main()
