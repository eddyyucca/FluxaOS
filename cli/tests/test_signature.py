import os as _os
_os.environ["FLUX_LANG"] = "id"  # tes memakai teks Indonesia; tes English terpisah
"""Tes fitur khas Fluxa OS: history/undo, why, harden, get, netx, status, config installer, audit baru."""
import datetime as dt
import hashlib
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from flux import audit, get, harden, history, installer, netx, status, why


@unittest.skipUnless(shutil.which("git"), "git tidak ada")
class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.etc = tempfile.mkdtemp()
        self.state = tempfile.mkdtemp()
        self.p = [mock.patch.object(history, "ETC", self.etc), mock.patch.object(history, "STATE", self.state),
                  mock.patch("os.geteuid", return_value=0)]
        for x in self.p:
            x.start()
        self.write("hostname", "fluxa\n")
        self.write("ssh/sshd_config", "PermitRootLogin yes\n")

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.etc)
        shutil.rmtree(self.state)

    def write(self, rel, text, mode=0o644):
        path = os.path.join(self.etc, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        os.chmod(path, mode)

    def read(self, rel):
        with open(os.path.join(self.etc, rel)) as f:
            return f.read()

    def test_snapshot_timeline_and_undo(self):
        first = history.snapshot("awal")
        self.assertTrue(first)
        self.assertIsNone(history.snapshot("tanpa perubahan"))
        self.write("ssh/sshd_config", "PermitRootLogin no\n", 0o600)
        self.write("new.conf", "x=1\n")
        os.remove(os.path.join(self.etc, "hostname"))
        cid = history.snapshot("ubah ssh")
        ev = [e for e in history.etc_events() if e["id"] == cid][0]
        self.assertEqual({f["path"].split("/etc/")[1]: f["status"] for f in ev["files"]},
                         {"ssh/sshd_config": "M", "new.conf": "A", "hostname": "D"})
        self.assertIn("PermitRootLogin no", history.diff(os.path.join(self.etc, "ssh/sshd_config")))
        _, files = history.undo(cid, dry_run=True)
        self.assertEqual(len(files), 3)
        safety, files = history.undo(cid)
        self.assertEqual(self.read("ssh/sshd_config"), "PermitRootLogin yes\n")
        self.assertEqual(os.stat(os.path.join(self.etc, "ssh/sshd_config")).st_mode & 0o777, 0o600)  # izin dipertahankan
        self.assertFalse(os.path.exists(os.path.join(self.etc, "new.conf")))
        self.assertEqual(self.read("hostname"), "fluxa\n")
        titles = [e["title"] for e in history.etc_events()]
        self.assertTrue(any(t.startswith("undo") for t in titles))
        with self.assertRaises(history.HistoryError):
            history.undo("tidakada")

    def test_undo_only_selected_path(self):
        history.snapshot("awal")
        self.write("a.conf", "1\n")
        self.write("hostname", "baru\n")
        cid = history.snapshot("dua berkas")
        history.undo(cid, [os.path.join(self.etc, "hostname")])
        self.assertEqual(self.read("hostname"), "fluxa\n")
        self.assertTrue(os.path.exists(os.path.join(self.etc, "a.conf")))

    def test_since_parsing(self):
        now = dt.datetime(2026, 12, 29, 15, 0)
        self.assertEqual(history.parse_since("12h", now), dt.datetime(2026, 12, 29, 3, 0))
        self.assertEqual(history.parse_since("kemarin", now), dt.datetime(2026, 12, 28))
        self.assertEqual(history.parse_since("2026-12-01", now), dt.datetime(2026, 12, 1))
        with self.assertRaises(history.HistoryError):
            history.parse_since("besok", now)


class AptBootParseTest(unittest.TestCase):
    def test_parse_apt_history(self):
        text = ("\nStart-Date: 2026-12-28  10:00:01\nCommandline: apt install nginx\nRequested-By: eddy (1000)\n"
                "Install: nginx:amd64 (1.24.0-2ubuntu7), nginx-common:amd64 (1.24.0-2ubuntu7, automatic)\n"
                "End-Date: 2026-12-28  10:00:09\n\nStart-Date: 2026-12-28  11:00:00\nCommandline: apt purge nginx\n"
                "Purge: nginx:amd64 (1.24.0-2ubuntu7)\nEnd-Date: 2026-12-28  11:00:02\n")
        ev = history.parse_apt_history(text)
        self.assertEqual(len(ev), 2)
        self.assertEqual(ev[0]["changes"]["install"], ["nginx", "nginx-common"])
        self.assertEqual(ev[0]["by"], "eddy")
        self.assertEqual(ev[1]["changes"]["purge"], ["nginx"])

    def test_parse_boots(self):
        text = ("IDX BOOT ID                          FIRST ENTRY                 LAST ENTRY\n"
                " -1 0a1b2c3d4e5f60718293a4b5c6d7e8f9 Sun 2026-12-27 08:00:00 WIB Sun 2026-12-27 22:00:00 WIB\n"
                "  0 1a1b2c3d4e5f60718293a4b5c6d7e8f9 Mon 2026-12-28 07:30:00 WIB Mon 2026-12-28 09:00:00 WIB\n")
        ev = history.parse_boots(text)
        self.assertEqual(len(ev), 2)
        self.assertEqual(ev[1]["title"], "boot (sekarang)")


class WhyTest(unittest.TestCase):
    def test_parse_ss_processes(self):
        text = ('tcp LISTEN 0 4096 0.0.0.0:22 0.0.0.0:* users:(("sshd",pid=812,fd=3),("systemd",pid=1,fd=50))\n'
                'tcp LISTEN 0 244 127.0.0.1:5432 0.0.0.0:* users:(("postgres",pid=900,fd=6))\n'
                'udp UNCONN 0 0 [::]:53 [::]:*\n')
        rows = why.parse_ss_processes(text)
        self.assertEqual(rows[0]["processes"], [("sshd", 812), ("systemd", 1)])
        self.assertEqual(rows[1]["address"], "127.0.0.1")
        self.assertEqual(rows[2]["processes"], [])
        self.assertTrue(why.is_public("[::]"))
        self.assertFalse(why.is_public("127.0.0.1"))

    def test_unit_from_cgroup(self):
        self.assertEqual(why.unit_from_cgroup("0::/system.slice/nginx.service\n"), ("nginx", "service"))
        self.assertEqual(why.unit_from_cgroup("0::/user.slice/user-1000.slice/session-3.scope\n"), ("session-3", "scope"))
        self.assertEqual(why.unit_from_cgroup("0::/user.slice/user-1000.slice/user@1000.service/app.slice/x.service"),
                         ("x", "service"))
        self.assertEqual(why.unit_from_cgroup(""), (None, None))

    def test_ufw_rules(self):
        rules = ("### tuple ### limit tcp 22 0.0.0.0/0 any 0.0.0.0/0 in\n"
                 "### tuple ### allow tcp 8000:8100 0.0.0.0/0 any 0.0.0.0/0 in\n"
                 "### tuple ### allow tcp 80,443 0.0.0.0/0 any 0.0.0.0/0 in\n")
        self.assertEqual(why.ufw_allows(22, rules), "limit")
        self.assertEqual(why.ufw_allows(8050, rules), "allow")
        self.assertEqual(why.ufw_allows(443, rules), "allow")
        self.assertIsNone(why.ufw_allows(5432, rules))

    def test_resolve(self):
        self.assertEqual(why.resolve(":5432"), ("port", 5432))
        self.assertEqual(why.resolve("22"), ("port", 22))
        self.assertEqual(why.resolve("pid:1"), ("pid", 1))
        self.assertEqual(why.resolve("ram"), ("ram", None))
        self.assertEqual(why.resolve("nginx"), ("service", "nginx"))
        self.assertEqual(why.resolve("99999"), ("service", "99999"))


class NetxTest(unittest.TestCase):
    def test_dns_packet_roundtrip(self):
        qid, pkt = netx.build_query("fluxa.co.id", qid=0x1234)
        self.assertEqual(pkt[:2], b"\x12\x34")
        self.assertIn(b"\x05fluxa\x02co\x02id\x00", pkt)
        resp = b"\x12\x34\x81\x80\x00\x01\x00\x02\x00\x00\x00\x00"
        self.assertEqual(netx.parse_response(resp, 0x1234), (0, 2))
        with self.assertRaises(ValueError):
            netx.parse_response(resp, 0x9999)

    def test_rank_and_sources(self):
        res = [{"uri": "a", "ok": True, "kbps": 100, "ms": 50}, {"uri": "b", "ok": True, "kbps": 300, "ms": 90},
               {"uri": "c", "ok": False}]
        self.assertEqual([r["uri"] for r in netx.rank_mirrors(res)], ["b", "a"])
        src = netx.ubuntu_sources("http://id.archive.ubuntu.com/ubuntu", "noble")
        self.assertIn("URIs: http://id.archive.ubuntu.com/ubuntu", src)
        self.assertIn("Suites: noble-security", src)
        self.assertIn("Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg", src)

    def test_parse_iperf(self):
        js = json.dumps({"end": {"sum_sent": {"bits_per_second": 9.4e8, "retransmits": 3},
                                 "sum_received": {"bits_per_second": 9.3e8}}})
        self.assertEqual(netx.parse_iperf(js), {"sent_mbps": 940.0, "received_mbps": 930.0, "retransmits": 3})
        with self.assertRaises(ValueError):
            netx.parse_iperf('{"error": "unable to connect"}')

    def test_mirror_list_has_no_parked_domain(self):
        self.assertNotIn("mirror.repository.id", " ".join(u for u, _ in netx.MIRRORS_ID))


class GetTest(unittest.TestCase):
    def test_checksum_mismatch_aborts(self):
        data = b"binary"
        get.verify(data, hashlib.sha256(data).hexdigest(), "x")
        with self.assertRaises(get.GetError):
            get.verify(data, "0" * 64, "x")

    def test_unknown_tool_and_needs_write_access(self):
        with self.assertRaises(get.GetError):
            get.install("tidak-ada")
        with mock.patch.object(get, "BIN_DIR", "/proc"), self.assertRaises(get.GetError):
            get.install("kubectl")

    def test_install_is_atomic_and_executable(self):
        d = tempfile.mkdtemp()
        fake = {"kubectl": (lambda v: ("v1.0.0", {"kubectl": b"#!/bin/sh\necho ok\n"}), "")}
        with mock.patch.object(get, "BIN_DIR", d), mock.patch.dict(get.TOOLS, fake):
            self.assertEqual(get.install("kubectl"), "v1.0.0")
            self.assertTrue(os.access(os.path.join(d, "kubectl"), os.X_OK))
            self.assertFalse(os.path.exists(os.path.join(d, "kubectl.flux-new")))
            self.assertTrue(get.remove("kubectl"))
        shutil.rmtree(d)


class HardenTest(unittest.TestCase):
    def test_dropin(self):
        t = harden.dropin_text(True, False)
        self.assertIn("PermitRootLogin no", t)
        self.assertNotIn("PasswordAuthentication no", t)
        self.assertIn("PasswordAuthentication no", harden.dropin_text(True, True))

    def test_never_disables_password_without_keys(self):
        root = tempfile.mkdtemp()
        for path, text in {"etc/ssh/sshd_config": "PasswordAuthentication yes\nPermitRootLogin yes\n",
                           "etc/group": "sudo:x:27:\n", "etc/ufw/ufw.conf": "ENABLED=no\n"}.items():
            os.makedirs(os.path.join(root, os.path.dirname(path)), exist_ok=True)
            with open(os.path.join(root, path), "w") as f:
                f.write(text)
        steps = {s.id: s for s in harden.plan(root)}
        self.assertIn("sshd", steps)
        self.assertNotIn("PasswordAuthentication", steps["sshd"].detail)
        self.assertTrue(steps["ssh_pw"].skip_reason)
        self.assertIn("ufw limit 22/tcp", steps["firewall"].detail)
        shutil.rmtree(root)


class AuditNewChecksTest(unittest.TestCase):
    def mk(self, files):
        root = tempfile.mkdtemp()
        for path, text in files.items():
            os.makedirs(os.path.join(root, os.path.dirname(path)), exist_ok=True)
            with open(os.path.join(root, path), "w") as f:
                f.write(text)
        return root

    def test_bruteforce_ufw_limit_counts(self):
        root = self.mk({"etc/ssh/sshd_config": "Port 2222\n", "etc/ufw/ufw.conf": "ENABLED=yes\n",
                        "etc/ufw/user.rules": "### tuple ### limit tcp 2222 0.0.0.0/0 any 0.0.0.0/0 in\n"})
        self.assertEqual(audit.check_bruteforce(root).status, audit.OK)
        root2 = self.mk({"etc/ssh/sshd_config": "\n", "etc/ufw/ufw.conf": "ENABLED=yes\n"})
        c = audit.check_bruteforce(root2)
        self.assertEqual(c.status, audit.WARN)
        self.assertIn("ufw limit 22/tcp", c.hint)

    def test_world_writable(self):
        root = self.mk({"etc/ok.conf": "x", "etc/bad.conf": "x"})
        os.chmod(os.path.join(root, "etc/bad.conf"), 0o666)
        c = audit.check_world_writable(root)
        self.assertEqual(c.status, audit.FAIL)
        self.assertIn("/etc/bad.conf", c.detail)

    def test_certs_skip_without_letsencrypt(self):
        self.assertEqual(audit.check_certs(self.mk({})).status, audit.SKIP)


class InstallerConfigTest(unittest.TestCase):
    DISKS = [{"path": "/dev/vda", "size": 20 * 1000 ** 3, "model": "x", "tran": "", "removable": False,
              "live": False, "mounted": False},
             {"path": "/dev/sr0", "size": 20 * 1000 ** 3, "model": "x", "tran": "", "removable": True,
              "live": True, "mounted": True}]
    GOOD = ("disk: /dev/vda\nconfirm_erase: vda\nhostname: fluxa-01\nuser: admin\n"
            "password_hash: \"$6$abc$def\"  # komentar\ntimezone: Asia/Jakarta\nprofile: devops\nfirewall: yes\n"
            "ssh_key: \"ssh-ed25519 AAAAC3 admin@laptop\"\n")

    def test_parse_and_validate(self):
        cfg = installer.config_to_cfg(installer.parse_config(self.GOOD), self.DISKS, True)
        self.assertEqual((cfg["user"], cfg["password_hash"], cfg["firewall"], cfg["uefi"]),
                         ("admin", "$6$abc$def", True, True))
        self.assertEqual(installer.parse_config('{"disk": "/dev/vda"}')["disk"], "/dev/vda")

    def test_rejects_unsafe_configs(self):
        bad = installer.parse_config("disk: /dev/sr0\nconfirm_erase: vda\nuser: root\npassword: x\n")
        with self.assertRaises(installer.InstallError) as cm:
            installer.config_to_cfg(bad, self.DISKS, False)
        msg = str(cm.exception)
        for needle in ("media instalasi", "dicadangkan", "minimal 8"):
            self.assertIn(needle, msg)
        with self.assertRaises(installer.InstallError):
            installer.parse_config("kunci_aneh: 1\n")
        no_confirm = installer.parse_config(self.GOOD.replace("confirm_erase: vda\n", ""))
        with self.assertRaises(installer.InstallError):
            installer.config_to_cfg(no_confirm, self.DISKS, False)

    def test_unattended_dry_run(self):
        path = os.path.join(tempfile.mkdtemp(), "install.yaml")
        with open(path, "w") as f:
            f.write(self.GOOD + "extra_cmdline: console=ttyS0,115200n8\n")
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = installer.main(["--dry-run", "--config", path, "--firmware", "uefi"])
        out = buf.getvalue()
        self.assertEqual(code, 0, out)
        for needle in ("mklabel gpt", "chpasswd -e", "authorized_keys", "ufw limit 22/tcp",
                       "systemctl disable fail2ban", "systemctl disable networkd-dispatcher",
                       "by-uuid", "FLUX-INSTALL-OK"):
            self.assertIn(needle, out)
        self.assertNotIn("$6$abc$def", out)
        self.assertIn('GRUB_CMDLINE_LINUX="console=ttyS0,115200n8"', installer.grub_default("console=ttyS0,115200n8"))


class StatusTest(unittest.TestCase):
    def test_default_gateway(self):
        route = ("Iface\tDestination\tGateway\tFlags\n"
                 "eth0\t00000000\t0100A8C0\t0003\neth0\t0000A8C0\t00000000\t0001\n")
        self.assertEqual(status.default_gateway(route), "192.168.0.1")
        self.assertIsNone(status.default_gateway("Iface\tDestination\tGateway\n"))

    def test_footprint_score(self):
        self.assertEqual(status.footprint_score({"used_mb": 100}, 10), 100)
        self.assertEqual(status.footprint_score({"used_mb": 300}, 10), 75)   # RAM 2x target -> 50, layanan 100
        self.assertIsNone(status.footprint_score(None, None))
        self.assertEqual(status.verdict(90)[0], "Sehat")


class FetchAndLogoTest(unittest.TestCase):
    def test_details_and_render(self):
        from flux import fetch
        rows = dict(fetch.details())
        for k in ("OS", "Kernel", "Created By", "Situs"):
            self.assertIn(k, rows)
        self.assertIn("os.fluxa.co.id", rows["Situs"])
        self.assertIn("Fluxa Tritama Indonesia", fetch.render())     # OS bisa Ubuntu biasa (mis. runner CI)
        self.assertEqual(fetch.os_release('ID=fluxa\nUBUNTU_CODENAME=noble\n')["UBUNTU_CODENAME"], "noble")

    def test_shuriken_is_symmetric_and_colored(self):
        from flux import ui
        plain = ui.shuriken(26, color=False, unicode=True)
        self.assertEqual(len(plain), 11)
        self.assertEqual(max(len(l) for l in plain), 26)
        self.assertEqual(ui.shuriken_pixel(-2, -80), ui.SHURIKEN_FRONT)   # bilah atas, sisi kiri
        self.assertEqual(ui.shuriken_pixel(2, -80), ui.SHURIKEN_SHADE)    # bilah atas, sisi kanan
        self.assertIsNone(ui.shuriken_pixel(80, 80))           # di antara bilah = kosong
        self.assertEqual(ui.shuriken_pixel(0, 0), ui.SHURIKEN_CORE)
        colored = "".join(ui.shuriken(26, color=True, unicode=True))
        self.assertIn("38;2;6;196;249", colored)                # cyan brand
        self.assertIn("38;2;143;123;255", colored)              # ungu brand
        ansi = "".join(ui.shuriken(26, color=True, ansi16=True, unicode=True))
        self.assertNotIn("38;2", ansi)
        nf = "\n".join(ui.shuriken_neofetch())
        self.assertIn("${c1}", nf)
        self.assertIn("${c2}", nf)

    def test_big_fluxa_os_text(self):
        from flux import ui
        rows = ui.big_text("FLUXA OS")
        self.assertEqual(len(rows), 5)
        self.assertEqual(len(set(len(r) for r in rows)), 1)          # semua baris sama lebar
        self.assertEqual(ui.BIG_LOGO_WIDTH, len(rows[0]))
        with mock.patch.object(ui, "width_cols", return_value=120):
            from flux import fetch
            self.assertIn("█", "".join(fetch.right_lines()[:5]))   # tulisan besar di atas detail
        with mock.patch.object(ui, "width_cols", return_value=80):
            self.assertNotIn("█", fetch.right_lines()[0])             # terlalu sempit: tanpa tulisan besar

    def test_version_label(self):
        from flux import ui
        self.assertEqual(ui.version_label("1.0.0"), "Fluxa OS v1.0.0 “Nova”")


class GalaxyTest(unittest.TestCase):
    def test_frames_shape_and_settle(self):
        import re
        from flux import galaxy, ui
        g = galaxy.Galaxy()
        strip = lambda x: re.sub(r"\x1b\[[0-9;]*m", "", x)   # noqa: E731
        for t in (0.0, 0.3, 1.5, 3.2):
            lines = [strip(l) for l in g.render(g.frame(t, 3.2))]
            self.assertEqual(len(lines), g.rows)
            self.assertTrue(all(len(l) == g.cols for l in lines))
        final = [strip(l) for l in g.render(g.frame(3.2, 3.2))]
        self.assertEqual(max(range(g.rows), key=lambda i: final[i].count("▀")), g.rows // 2)  # diam & terpusat
        grid, stars = g.frame(0.05, 3.2)
        self.assertEqual(grid[g.h // 2][g.cols // 2], galaxy.WHITE)      # kilatan nova di awal
        self.assertFalse(stars)                                           # bintang belum muncul
        self.assertTrue(g.frame(3.2, 3.2)[1])                             # galaksi terbentuk di akhir

    def test_no_animation_without_tty(self):
        from flux import galaxy
        self.assertFalse(galaxy.can_animate(io.StringIO()))
        with mock.patch.dict(os.environ, {"FLUX_NO_ANIM": "1"}):
            self.assertFalse(galaxy.can_animate())


if __name__ == "__main__":
    unittest.main()
