import os as _os
_os.environ["FLUX_LANG"] = "id"  # tes memakai teks Indonesia; tes English terpisah
import io, json, unittest
from contextlib import redirect_stdout
from flux.cli import main, parse_ss


class CliTest(unittest.TestCase):
    def run_cli(self, *argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(list(argv))
        return code, buf.getvalue()

    def test_version(self):
        code, out = self.run_cli("version")
        self.assertEqual(code, 0)
        self.assertIn("Fluxa Tritama Indonesia", out)

    def test_doctor_json(self):
        code, out = self.run_cli("doctor", "--json")
        self.assertEqual(code, 0)
        self.assertTrue(any(t["tool"] == "python3" and t["installed"] for t in json.loads(out)))

    def test_info_json(self):
        _, out = self.run_cli("info", "--json")
        self.assertIn("kernel", json.loads(out))

    def test_update_dry_run_without_root(self):
        code, out = self.run_cli("update", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("[dry-run] apt-get update", out)

    def test_version_flag(self):
        with self.assertRaises(SystemExit) as cm, redirect_stdout(io.StringIO()) as buf:
            main(["--version"])
        self.assertEqual(cm.exception.code, 0)
        self.assertIn("Fluxa OS", buf.getvalue())

    def test_no_args_shows_health_card(self):
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("FLUXA", out)
        self.assertIn("Keamanan", out)
        self.assertIn("flux --help", out)

    def test_help_lists_signature_commands(self):
        with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()) as buf:
            main(["--help"])
        for cmd in ("status", "why", "history", "undo", "harden", "get", "mirror"):
            self.assertIn(cmd, buf.getvalue())

    def test_doctor_text_suggests_apt_not_installer(self):
        code, out = self.run_cli("doctor")
        self.assertEqual(code, 0)
        self.assertNotIn("flux install <tool>", out)

    def test_parse_target(self):
        from flux.cli import parse_target
        self.assertEqual(parse_target("example.com"), ("example.com", 443))
        self.assertEqual(parse_target("1.1.1.1:53"), ("1.1.1.1", 53))
        self.assertEqual(parse_target("[::1]:22"), ("::1", 22))
        self.assertEqual(parse_target("::1"), ("::1", 443))
        with self.assertRaises(ValueError):
            parse_target("host:99999")
        with self.assertRaises(ValueError):
            parse_target("host:abc")

    def test_net_check_invalid_target(self):
        import contextlib
        with contextlib.redirect_stderr(io.StringIO()):
            code, _ = self.run_cli("net", "check", "host:abc")
        self.assertEqual(code, 2)

    def test_welcome_non_interactive(self):
        code, out = self.run_cli("welcome")
        self.assertEqual(code, 0)
        self.assertIn("flux doctor", out)

    def test_parse_ss(self):
        rows = parse_ss("tcp LISTEN 0 128 0.0.0.0:22 0.0.0.0:*\nudp UNCONN 0 0 [::]:53 [::]:*\n")
        self.assertEqual(rows[0]["port"], "22")
        self.assertEqual(rows[1]["address"], "[::]")

    def test_net_check_unresolvable(self):
        code, out = self.run_cli("net", "check", "nama-tidak-ada.invalid:443")
        self.assertEqual(code, 1)
        self.assertIn("FAIL", out)

    def test_no_color_when_not_tty(self):
        _, out = self.run_cli("banner", "--static")
        self.assertNotIn("\033[", out)
        self.assertIn("Fluxa Tritama Indonesia", out)

    def test_force_color(self):
        import os
        os.environ["FORCE_COLOR"] = "1"
        os.environ["FLUX_COLOR"] = "truecolor"
        try:
            _, out = self.run_cli("banner", "--static")
            os.environ["FLUX_COLOR"] = "16"            # Terminal.app / konsol Linux: tanpa truecolor
            _, out16 = self.run_cli("banner", "--static")
        finally:
            del os.environ["FORCE_COLOR"], os.environ["FLUX_COLOR"]
        self.assertIn("\033[1;38;2;", out)
        self.assertNotIn("38;2;", out16)
        self.assertIn("36m", out16)              # cyan dasar = cyan brand di palet Fluxa


if __name__ == "__main__":
    unittest.main()
