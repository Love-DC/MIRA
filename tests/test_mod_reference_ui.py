import unittest

from desktop.mod_reference_ui import parse_reference


class LocalModReferenceTests(unittest.TestCase):
    def test_accepts_only_the_three_exact_creator_fields(self):
        digest = "a" * 64
        good = f"id=studio.fog\r\nversion=2\r\nsha256={digest.upper()}"
        self.assertEqual(parse_reference(good), ("studio.fog", 2, digest))
        for bad in (good + "\npath=C:/example.zip", good + "\nid=studio.other",
                    good.replace("version=2", "version=0"), good.replace(digest.upper(), digest[:12]),
                    good.replace("id=studio.fog", "id=../other")):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    parse_reference(bad)
