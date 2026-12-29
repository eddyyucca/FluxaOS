import os as _os
_os.environ["FLUX_LANG"] = "id"  # tes memakai teks Indonesia; tes English terpisah
import io, json, os, tempfile, unittest
from contextlib import redirect_stdout
from unittest import mock

from flux import audit, installer, netwatch, perf, tui


def mkroot(files):
    d = tempfile.mkdtemp()
    for path, content in files.items():
        full = os.path.join(d, path.lstrip("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as fh:
            fh.write(content)
    return d


class AuditTest(unittest.TestCase):
    def test_bad_server_scores_low(self):
        root = mkroot({
            "/etc/ssh/sshd_config": "PermitRootLogin yes\nPasswordAuthentication yes\n",
            "/etc/ufw/ufw.conf": "ENABLED=no\n",
            "/etc/shadow": "root:*:1:::\nbob::1:::\n",
            "/proc/sys/net/ipv4/tcp_syncookies": "0\n",
            "/proc/sys/net/ipv4/conf/all/rp_filter": "0\n",
        })
        checks = {c.id: c for c in audit.run_checks(root, "")}
        self.assertEqual(checks["ssh_root"].status, audit.FAIL)
        self.assertEqual(checks["firewall"].status, audit.FAIL)
        self.assertEqual(checks["emptypw"].status, audit.FAIL)
        self.assertIn("bob", checks["emptypw"].detail)
        self.assertLess(audit.score(list(checks.values()))[0], 40)

    def test_good_server_scores_high(self):
        root = mkroot({
            "/etc/ssh/sshd_config": "PermitRootLogin no\nPasswordAuthentication no\n",
            "/etc/ufw/ufw.conf": "ENABLED=yes\n",
            "/etc/apt/apt.conf.d/20auto-upgrades": 'APT::Periodic::Unattended-Upgrade "1";\n',
            "/etc/shadow": "root:*:1:::\n",
            "/etc/sudoers": "root ALL=(ALL) ALL\n",
            "/proc/sys/net/ipv4/tcp_syncookies": "1\n",
            "/proc/sys/net/ipv4/conf/all/rp_filter": "1\n",
        })
        pct, grade = audit.score(audit.run_checks(root, ""))
        self.assertGreaterEqual(pct, 90)
        self.assertEqual(grade, "A")

    def test_sshd_first_match_wins_and_dropin(self):
        root = mkroot({
            "/etc/ssh/sshd_config": "PermitRootLogin yes\n",
            "/etc/ssh/sshd_config.d/10-hard.conf": "PermitRootLogin no\n",
        })
        self.assertEqual(audit.sshd_option(root, "PermitRootLogin"), "no")

    def test_skip_when_missing_and_exposed_ports(self):
        root = mkroot({})
        self.assertEqual(audit.check_ssh_root(root).status, audit.SKIP)
        ss = "tcp LISTEN 0 128 0.0.0.0:22 0.0.0.0:*\ntcp LISTEN 0 1 127.0.0.1:5432 0.0.0.0:*\ntcp LISTEN 0 1 [::]:80 [::]:*\n"
        self.assertEqual(audit.exposed_ports(ss), [22, 80])


class NetwatchTest(unittest.TestCase):
    def test_parse_net_dev_skips_lo(self):
        text = ("Inter-|   Receive\n face |bytes packets\n"
                "    lo: 100 1 0 0 0 0 0 0 100 1 0 0 0 0 0 0\n"
                "  eth0: 5000 10 0 0 0 0 0 0 7000 12 0 0 0 0 0 0\n")
        self.assertEqual(netwatch.parse_net_dev(text), {"eth0": (5000, 7000)})

    def test_tcp_states_and_helpers(self):
        t = "  sl local rem st\n 0: a b 0A\n 1: a b 01\n 2: a b 01\n"
        c = netwatch.parse_tcp_states(t)
        self.assertEqual((c["LISTEN"], c["ESTABLISHED"]), (1, 2))
        self.assertEqual(netwatch.sparkline([0, 5, 10], 3)[-1], "█")
        self.assertIn("KB/s", netwatch.human_rate(2048))


class InstallerTest(unittest.TestCase):
    LSBLK = json.dumps({"blockdevices": [
        {"name": "sda", "size": 21474836480, "model": "VBOX HARDDISK", "type": "disk", "rm": False, "tran": "sata",
         "children": [{"name": "sda1", "type": "part", "mountpoints": [None]}]},
        {"name": "sr0", "size": 1, "type": "rom"},
        {"name": "loop0", "size": 1, "type": "loop"},
        {"name": "sdb", "size": 8000000000, "model": "USB", "type": "disk", "rm": True, "tran": "usb",
         "children": [{"name": "sdb1", "type": "part", "mountpoints": ["/cdrom"]}]},
    ]})

    def test_parse_lsblk_hides_non_disks_and_flags_live(self):
        disks = {d["path"]: d for d in installer.parse_lsblk(self.LSBLK)}
        self.assertEqual(set(disks), {"/dev/sda", "/dev/sdb"})
        self.assertTrue(disks["/dev/sdb"]["live"])
        self.assertFalse(disks["/dev/sda"]["live"])

    def test_docker_units_per_profile(self):
        self.assertEqual(installer.docker_units("devops"), [["enable", "docker", "containerd"]])
        self.assertIn(["enable", "docker.socket"], installer.docker_units("full"))
        self.assertIn(["enable", "docker.socket"], installer.docker_units("dev"))
        self.assertNotIn(["enable", "docker.socket"], installer.docker_units("network"))

    def test_validators(self):
        self.assertIsNone(installer.validate_hostname("flux-01"))
        self.assertIsNotNone(installer.validate_hostname("-bad"))
        self.assertIsNotNone(installer.validate_hostname("Has_Upper"))
        self.assertIsNone(installer.validate_username("eddy"))
        self.assertIsNotNone(installer.validate_username("root"))
        self.assertIsNotNone(installer.validate_username("1abc"))
        self.assertIsNotNone(installer.validate_password("short"))
        self.assertIsNone(installer.validate_timezone("Asia/Jakarta"))

    def test_part_path_and_files(self):
        self.assertEqual(installer.part_path("/dev/sda"), "/dev/sda1")
        self.assertEqual(installer.part_path("/dev/nvme0n1"), "/dev/nvme0n1p1")
        self.assertIn("UUID=abc", installer.fstab("abc"))
        self.assertIn("dhcp4: true", installer.netplan_yaml())
        self.assertIn('GRUB_DISTRIBUTOR=\"Fluxa OS\"', installer.grub_default())

    def test_full_dry_run_flow(self):
        answers = iter([
            "",            # bahasa: bawaan (Indonesia)
            "2",           # welcome: mode Kustom
            "1",           # disk
            "fluxbox",     # hostname
            "eddy",        # username
            "1",           # timezone Asia/Jakarta
            "2",           # profile devops
            "y",           # firewall
            "vda",         # confirm disk name
        ])
        buf = io.StringIO()
        with mock.patch("builtins.input", lambda *_: next(answers)), \
             mock.patch("getpass.getpass", lambda *_: "rahasia-123"), \
             redirect_stdout(buf):
            code = installer.main(["--dry-run", "--firmware", "bios"])
        out = buf.getvalue()
        self.assertEqual(code, 0)
        for needle in ("parted -s /dev/vda mklabel msdos", "mkfs.ext4", "rsync -aHAXx",
                       "grub-install --target=i386-pc", "/etc/hostname", "update-initramfs"):
            self.assertIn(needle, out)
        self.assertNotIn("rahasia-123", out)   # password tidak pernah dicetak
        self.assertIn("systemctl enable docker containerd", out)   # profil devops = Docker selalu aktif
        self.assertIn("/etc/flux/profile", out)

    def run_dry(self, argv, answers):
        it = iter(answers)
        buf = io.StringIO()
        with mock.patch("builtins.input", lambda *_: next(it)), \
             mock.patch("getpass.getpass", lambda *_: "rahasia-123"), redirect_stdout(buf):
            code = installer.main(argv)
        return code, buf.getvalue()

    def test_uefi_dry_run_uses_gpt_and_esp(self):
        code, out = self.run_dry(["--dry-run", "--firmware", "uefi"],
                                 ["", "2", "1", "fluxbox", "eddy", "1", "1", "y", "vda"])
        self.assertEqual(code, 0)
        for needle in ("mklabel gpt", "set 1 esp on", "mkfs.ext4 -F -q -L fluxa-root /dev/vda2",
                       "mkfs.vfat -F 32 -n FLUXA-ESP /dev/vda1", "/target/boot/efi",
                       "--target=x86_64-efi", "--removable", "update-grub"):
            self.assertIn(needle, out)
        self.assertNotIn("i386-pc", out)

    def test_flux_install_passes_options_to_installer(self):
        from flux.cli import main
        it = iter(["", "2", "1", "fluxbox", "eddy", "1", "1", "y", "salah"])
        buf = io.StringIO()
        with mock.patch("builtins.input", lambda *_: next(it)), \
             mock.patch("getpass.getpass", lambda *_: "rahasia-123"), redirect_stdout(buf):
            code = main(["install", "--dry-run", "--firmware", "bios"])
        self.assertEqual(code, 0)
        self.assertIn("Dibatalkan", buf.getvalue())

    def test_quick_install_asks_only_account(self):
        code, out = self.run_dry(["--dry-run", "--firmware", "bios"], ["", "", "eddy", "vda"])  # ENTER = Indonesia, ENTER = Cepat
        self.assertEqual(code, 0, out)
        self.assertIn("Langkah 1/2", out)
        self.assertIn("Instalasi Cepat", out)
        for needle in ("mkfs.ext4", "Asia/Jakarta", "ufw limit 22/tcp", "flux mirror --apply"):
            self.assertIn(needle, out)
        self.assertNotIn("rahasia-123", out)

    def test_quick_install_picks_disk_when_several(self):
        disks = [{"path": f"/dev/vd{x}", "size": 20 * 1000 ** 3, "model": "m", "tran": "", "removable": False,
                  "live": False, "mounted": False} for x in "ab"]
        it = iter(["2", "eddy"])
        with mock.patch("builtins.input", lambda *_: next(it)), \
             mock.patch("getpass.getpass", lambda *_: "rahasia-123"), redirect_stdout(io.StringIO()) as buf:
            cfg = installer.quick_flow(disks, False)
        self.assertEqual(cfg["disk"]["path"], "/dev/vdb")
        self.assertEqual(cfg["_step"], (3, 3))
        self.assertIn("Langkah 1/3", buf.getvalue())

    def test_swapoff_only_target_disk(self):
        self.assertTrue(installer.on_disk("/dev/sda2", "/dev/sda"))
        self.assertFalse(installer.on_disk("/dev/sdab1", "/dev/sda"))
        self.assertTrue(installer.on_disk("/dev/nvme0n1p3", "/dev/nvme0n1"))
        self.assertFalse(installer.on_disk("/dev/nvme0n11", "/dev/nvme0n1"))
        self.assertFalse(installer.on_disk("/dev/zram0", "/dev/sda"))
        data = "Filename Type Size Used Priority\n/dev/zram0 partition 1 0 100\n/dev/sda2 partition 1 0 -2\n"
        with mock.patch("builtins.open", mock.mock_open(read_data=data)):
            self.assertEqual(installer.target_swaps("/dev/sda"), ["/dev/sda2"])   # zram live tetap hidup

    def test_layout_and_fstab(self):
        cmd, root, esp = installer.layout("/dev/nvme0n1", True)
        self.assertEqual((root, esp), ("/dev/nvme0n1p2", "/dev/nvme0n1p1"))
        cmd, root, esp = installer.layout("/dev/sda", False)
        self.assertEqual((root, esp), ("/dev/sda1", None))
        self.assertIn("/boot/efi  vfat", installer.fstab("a", "B-1"))
        self.assertNotIn("/boot/efi", installer.fstab("a"))

    def test_preflight_requires_root_when_not_dry_run(self):
        if os.geteuid() == 0:
            self.skipTest("berjalan sebagai root")
        self.assertTrue(any("root" in p for p in installer.preflight(False, True)))
        self.assertEqual(installer.preflight(True, False), [])

    def test_wrong_confirmation_cancels(self):
        answers = iter(["", "2", "1", "fluxbox", "eddy", "1", "1", "y", "salah"])
        buf = io.StringIO()
        with mock.patch("builtins.input", lambda *_: next(answers)), \
             mock.patch("getpass.getpass", lambda *_: "rahasia-123"), redirect_stdout(buf):
            code = installer.main(["--dry-run"])
        self.assertEqual(code, 0)
        self.assertNotIn("mkfs.ext4", buf.getvalue())
        self.assertIn("Dibatalkan", buf.getvalue())


class PerfTest(unittest.TestCase):
    MEMINFO = "MemTotal: 2048000 kB\nMemFree: 900000 kB\nMemAvailable: 1740800 kB\nSwapTotal: 1024000 kB\nSwapFree: 1000000 kB\n"

    def test_mem_summary_excludes_cache(self):
        m = perf.mem_summary(perf.parse_meminfo(self.MEMINFO))
        self.assertEqual(m["total_mb"], 2000)
        self.assertEqual(m["used_mb"], 300)          # total - available
        self.assertEqual(m["swap_used_mb"], 23)

    def test_top_processes_aggregate_by_name(self):
        ps = "  51200 dockerd\n  10240 /usr/bin/sshd\n  10240 sshd\n   2048 bash\n"
        top = perf.parse_ps(ps, top=2)
        self.assertEqual(top[0], (50.0, "dockerd"))
        self.assertEqual(top[1], (20.0, "sshd"))     # dua sshd digabung

    def test_boot_time(self):
        self.assertAlmostEqual(perf.parse_boot_time("Startup finished in 1.2s (kernel) + 3.4s (userspace) = 4.6s"), 4.6)
        self.assertAlmostEqual(perf.parse_boot_time("Startup finished in 5.0s (kernel) + 1min 2.5s (userspace) = 1min 7.5s"), 67.5)
        self.assertIsNone(perf.parse_boot_time(""))

    def test_cli_perf_json(self):
        buf = io.StringIO()
        from flux.cli import main
        with redirect_stdout(buf):
            code = main(["perf", "--json"])
        self.assertEqual(code, 0)
        self.assertIn("targets", json.loads(buf.getvalue()))


if __name__ == "__main__":
    unittest.main()
