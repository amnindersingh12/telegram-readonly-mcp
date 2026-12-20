import os
import tempfile
import unittest

import tgconf


class Conf(unittest.TestCase):
    def test_parse_allowed(self):
        self.assertEqual(tgconf.parse_allowed(" -1001234, @Foo ; bar,,12 "), {"-1001234", "@foo", "@bar", "12"})
        self.assertEqual(tgconf.parse_allowed(""), set())
        self.assertEqual(tgconf.parse_allowed("*"), {"*"})

    def test_is_allowed_fails_closed(self):
        self.assertFalse(tgconf.is_allowed(set(), 5, "x"))
        self.assertTrue(tgconf.is_allowed({"*"}, 5))
        self.assertTrue(tgconf.is_allowed({"-1001234"}, -1001234))
        self.assertTrue(tgconf.is_allowed({"@foo"}, 9, "FOO"))
        self.assertFalse(tgconf.is_allowed({"@foo"}, 9, None))
        self.assertFalse(tgconf.is_allowed({"12"}, 13, "twelve"))

    def test_api_credentials(self):
        os.environ.pop("TG_API_ID", None)
        os.environ.pop("TG_API_HASH", None)
        self.assertIsNone(tgconf.api_credentials())
        os.environ["TG_API_ID"], os.environ["TG_API_HASH"] = "123", "abc"
        self.assertEqual(tgconf.api_credentials(), (123, "abc"))
        os.environ["TG_API_ID"] = "notanumber"
        self.assertIsNone(tgconf.api_credentials())

    def test_load_env_keeps_existing(self):
        with tempfile.NamedTemporaryFile("w", suffix=".env", delete=False) as f:
            f.write('# c\nTGT_A="quoted"\nTGT_B=plain=x\nTGT_C=new\n\nnot a line\n')
        os.environ["TGT_C"] = "old"
        tgconf.load_env(f.name)
        os.unlink(f.name)
        self.assertEqual((os.environ["TGT_A"], os.environ["TGT_B"], os.environ["TGT_C"]), ("quoted", "plain=x", "old"))

    def test_session_path_uses_data_dir(self):
        os.environ.pop("TG_DATA_DIR", None)
        self.assertEqual(tgconf.session_path(), os.path.join(tgconf.HERE, "tg"))
        os.environ["TG_DATA_DIR"] = "/data"
        self.assertEqual(tgconf.session_path(), "/data/tg")
        self.assertEqual(tgconf.session_file(), "/data/tg.session")
        os.environ.pop("TG_DATA_DIR")


if __name__ == "__main__":
    unittest.main()
