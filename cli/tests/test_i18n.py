"""Tes dua bahasa: Bahasa Indonesia (id) dan English (en)."""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from flux import i18n


class LangTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp}, clear=False)
        self.env.start()
        os.environ.pop("FLUX_LANG", None)
        self.sysfile = mock.patch.object(i18n, "SYSTEM_FILE", os.path.join(self.tmp, "system-lang"))
        self.sysfile.start()
        i18n.reset()

    def tearDown(self):
        self.sysfile.stop()
        self.env.stop()
        os.environ["FLUX_LANG"] = "id"
        i18n.reset()

    def run_cli(self, *argv):
        from flux.cli import main
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(list(argv))
        return code, buf.getvalue()

    def test_precedence(self):
        with mock.patch.dict(os.environ, {"LANG": "en_US.UTF-8"}):
            self.assertEqual(i18n.detect(), ("en", "LANG"))
        with mock.patch.dict(os.environ, {"LANG": "id_ID.UTF-8"}):
            self.assertEqual(i18n.detect()[0], "id")
        with mock.patch.dict(os.environ, {"LANG": "C.UTF-8", "LC_ALL": "", "LC_MESSAGES": ""}):
            self.assertEqual(i18n.detect(), ("id", "default"))
            i18n.save("en", system=True)
            self.assertEqual(i18n.detect(), ("en", "system"))
            i18n.save("id")
            self.assertEqual(i18n.detect(), ("id", "user"))          # pengguna menang atas sistem
            with mock.patch.dict(os.environ, {"FLUX_LANG": "en"}):
                self.assertEqual(i18n.detect(), ("en", "FLUX_LANG"))

    def test_flux_lang_command_switches_output(self):
        code, out = self.run_cli("lang", "en")
        self.assertEqual(code, 0)
        self.assertIn("Language: English", out)
        i18n.reset()
        os.environ.pop("FLUX_LANG", None)
        code, out = self.run_cli("version")
        _, out = self.run_cli("update", "--dry-run")
        _, out = self.run_cli()
        self.assertIn("Security", out)
        self.assertIn("for all commands", out)
        code, out = self.run_cli("lang", "id")
        i18n.reset()
        os.environ.pop("FLUX_LANG", None)
        _, out = self.run_cli()
        self.assertIn("Keamanan", out)

    def test_english_everywhere(self):
        i18n.set_lang("en")
        from flux import audit, fetch, status
        self.assertIn("Website", dict(fetch.details()))
        self.assertEqual(status.verdict(90)[0], "Healthy")
        titles = [c.title for c in audit.run_checks(tempfile.mkdtemp(), "")]
        self.assertIn("Root login via SSH", titles)
        with mock.patch("sys.stderr", new=io.StringIO()):
            with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()) as buf:
                from flux.cli import build_parser
                build_parser().parse_args(["--help"])
        self.assertIn("server health card", buf.getvalue())

    def test_english_quick_install(self):
        from flux import installer
        answers = iter(["", "eddy", "vda"])
        buf = io.StringIO()
        with mock.patch("builtins.input", lambda *_: next(answers)), \
             mock.patch("getpass.getpass", lambda *_: "secret-123"), redirect_stdout(buf):
            code = installer.main(["--dry-run", "--firmware", "bios", "--lang", "en"])
        out = buf.getvalue()
        self.assertEqual(code, 0, out)
        for needle in ("Quick Install", "Step 1/2", "Your account", "SUMMARY", "Fluxa OS is installed"):
            self.assertIn(needle, out)
        self.assertIn("/etc/flux/lang", out)

    def test_language_prompt_first(self):
        from flux import installer
        answers = iter(["2", "", "eddy", "salah"])   # 2 = English, ENTER = Quick, user, wrong confirm
        buf = io.StringIO()
        with mock.patch("builtins.input", lambda *_: next(answers)), \
             mock.patch("getpass.getpass", lambda *_: "secret-123"), redirect_stdout(buf):
            code = installer.main(["--dry-run", "--firmware", "bios"])
        out = buf.getvalue()
        self.assertEqual(code, 0, out)
        self.assertIn("1) Bahasa Indonesia", out)
        self.assertIn("2) English", out)
        self.assertIn("Cancelled. The disk was not changed.", out)


if __name__ == "__main__":
    unittest.main()
