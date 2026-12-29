"""CLI `flux` - perkakas sistem Fluxa OS "Nova" by Fluxa Tritama Indonesia."""
import argparse
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import time

from . import __version__, DOWNLOAD, SITE, VENDOR, ui, tui
from .i18n import T

# (nama perintah, perintah versi, paket apt atau None bila di luar arsip Ubuntu, wajib?)
TOOLS = [
    ("git", ["git", "--version"], "git", True),
    ("docker", ["docker", "--version"], "docker.io", True),
    ("podman", ["podman", "--version"], "podman", True),
    ("python3", ["python3", "--version"], "python3", True),
    ("go", ["go", "version"], "golang-go", True),
    ("node", ["node", "--version"], "nodejs", True),
    ("ansible", ["ansible", "--version"], "ansible-core", True),
    ("kubectl", ["kubectl", "version", "--client"], None, False),
    ("terraform", ["terraform", "version"], None, False),
    ("tmux", ["tmux", "-V"], "tmux", True),
    ("nvim", ["nvim", "--version"], "neovim", True),
    ("iftop", None, "iftop", True),
    ("nload", None, "nload", True),
    ("nethogs", None, "nethogs", True),
    ("vnstat", ["vnstat", "--version"], "vnstat", True),
    ("iperf3", ["iperf3", "--version"], "iperf3", True),
    ("tshark", ["tshark", "--version"], "tshark", True),
    ("mtr", ["mtr", "--version"], "mtr-tiny", True),
    ("ss", None, "iproute2", True),
]
# Tool opsional di luar arsip Ubuntu: cara resmi memasangnya
EXTERNAL_HINTS = {
    "kubectl": "https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/",
    "terraform": "https://developer.hashicorp.com/terraform/install",
}

NET_TOP_TOOLS = {"bandwidth": ("nload", False), "process": ("nethogs", True),
                 "connections": ("iftop", True), "packets": ("iptraf-ng", True)}


def _run(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        text = (out.stdout or out.stderr).strip()
        return text.splitlines()[0] if text else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def tool_status():
    result = []
    for name, cmd, pkg, required in TOOLS:
        path = shutil.which(name)
        result.append({"tool": name, "installed": bool(path), "required": required, "package": pkg,
                       "version": _run(cmd) if path and cmd else ""})
    return result


def os_release(path="/etc/os-release"):
    data = {}
    try:
        with open(path) as f:
            for line in f:
                k, sep, v = line.strip().partition("=")
                if sep:
                    data[k] = v.strip('"')
    except OSError:
        pass
    return data


def uptime_text(path="/proc/uptime"):
    try:
        with open(path) as f:
            s = int(float(f.read().split()[0]))
    except (OSError, ValueError, IndexError):
        return None
    d, rem = divmod(s, 86400)
    h, rem = divmod(rem, 3600)
    return (f"{d}d " if d else "") + f"{h}h {rem // 60}m"


# ---------- perintah ----------

def cmd_version(args):
    print(f"{ui.version_label(__version__)} - Created By {VENDOR} ({SITE})")
    return 0


def cmd_welcome(args):
    """Layar sambutan: login pertama di sistem terpasang, atau sesi live (--live)."""
    # Logo sudah tampil di MOTD (flux fetch) saat login, jadi sambutan cukup kotak ringkas
    prof = ""
    try:
        with open("/etc/flux/profile") as f:
            prof = f.read().strip()
    except OSError:
        pass
    lines = [
        ui.paint(T("Selamat datang di ", "Welcome to ") + ui.version_label(__version__), "bold", "cyan")
        + ui.paint(f"  -  Created By {VENDOR}", "magenta"),
    ]
    if prof:
        lines.append(ui.paint(T("Profil: ", "Profile: ") + prof, "gray"))
    lines += [
        "",
        f"{ui.paint('flux', 'cyan')}              " + T("kartu kesehatan server", "server health card"),
        f"{ui.paint('flux fetch', 'cyan')}        " + T("detail sistem dengan logo Fluxa", "system details with the Fluxa logo"),
        f"{ui.paint('flux why :22', 'cyan')}      " + T("siapa yang membuka port, dan kenapa", "who opened a port, and why"),
        f"{ui.paint('flux doctor', 'cyan')}       " + T("cek toolchain dev / DevOps / jaringan", "check your dev / DevOps / network toolchain"),
        f"{ui.paint('flux audit', 'cyan')}        " + T("skor keamanan server + saran", "server security score + advice"),
        f"{ui.paint('flux net watch', 'cyan')}    " + T("dashboard jaringan live", "live network dashboard"),
        f"{ui.paint('flux lang en', 'cyan')}      " + T("ganti bahasa ke English", "switch language (id = Bahasa Indonesia)"),
        f"{ui.paint('flux --help', 'cyan')}       " + T("semua perintah", "all commands"),
        "",
        ui.paint(T(f"Resmi: {SITE}    Unduh & dokumentasi: {DOWNLOAD}", f"Official: {SITE}    Download & docs: {DOWNLOAD}"), "gray"),
    ]
    print(tui.box(lines, "FLUXA OS", "magenta"))
    if args.live:
        from . import galaxy
        if galaxy.can_animate() and ui.width_cols() >= 78:
            sys.stdout.write("\033[2J\033[H")           # momen pertama di sesi live: layar bersih + galaksi
            galaxy.play(ui.banner_text(__version__, VENDOR, SITE, DOWNLOAD), duration=3.0)
            print(tui.box(lines, "FLUXA OS", "magenta"))
        print()
        try:
            want = tui.confirm(T("  Pasang Fluxa OS ke disk sekarang?", "  Install Fluxa OS to disk now?"), True)
        except (EOFError, KeyboardInterrupt):
            want = False
            print()
        if want:
            cmd = ["flux-install"] if os.geteuid() == 0 else ["sudo", "flux-install"]
            os.execvp(cmd[0], cmd)
        print(ui.paint(T("  Mode live: jalankan 'sudo flux install' kapan saja untuk memasang.",
                         "  Live mode: run 'sudo flux install' at any time to install."), "gray"))
    return 0


def cmd_install(args):
    from . import installer
    return installer.main(args.rest)


def cmd_audit(args):
    from . import audit
    checks = audit.run_checks()
    pct, grade = audit.score(checks)
    if args.json:
        print(json.dumps(audit.to_dict(checks), indent=2))
    else:
        color = "green" if pct >= 75 else "yellow" if pct >= 50 else "red"
        n = 30
        filled = round(n * pct / 100)
        print(ui.paint("\n  FLUXA OS AUDIT", "bold", "cyan")
              + ui.paint(T("  - pemeriksaan keamanan (hanya membaca)\n", "  - security check (read-only)\n"), "gray"))
        print(f"  {T('Skor', 'Score')}  {ui.paint(f'{pct}/100', color, 'bold')}  {T('nilai', 'grade')} {ui.paint(grade, color, 'bold')}")
        print("  " + ui.paint("█" * filled, color) + ui.paint("░" * (n - filled), "gray") + "\n")
        icon = {"ok": ui.paint(" OK ", "bold", "green"), "warn": ui.paint("WARN", "bold", "yellow"),
                "fail": ui.paint("FAIL", "bold", "red"), "skip": ui.paint("SKIP", "gray")}
        for c in checks:
            print(f"  [{icon[c.status]}] {ui.paint(f'{c.title:36}', 'bold')} {ui.paint(c.detail, 'gray')}")
            if c.hint and c.status in ("warn", "fail"):
                print(f"         {ui.paint('→ ' + c.hint, 'yellow')}")
        if any(c.status == "skip" and "root" in c.detail for c in checks):
            print(ui.paint(T("\n  Beberapa pemeriksaan dilewati. Jalankan 'sudo flux audit' untuk hasil lengkap.",
                             "\n  Some checks were skipped. Run 'sudo flux audit' for the full result."), "gray"))
        print()
    return 1 if args.min and pct < args.min else 0


def cmd_perf(args):
    from . import perf
    d = perf.collect()
    problems = perf.budget_problems(d) if args.check else []
    if args.json:
        if args.check:
            d["budget_problems"] = problems
        print(json.dumps(d, indent=2))
        return 1 if problems else 0
    print(ui.paint("\n  FLUXA OS PERF", "bold", "cyan") + ui.paint(T("  - jejak sistem (hanya membaca)\n", "  - system footprint (read-only)\n"), "gray"))
    m = d["memory"]
    if m:
        color = "green" if m["used_mb"] <= perf.TARGET_IDLE_RAM_MB else "yellow" if m["used_mb"] <= 2 * perf.TARGET_IDLE_RAM_MB else "red"
        n = 30
        filled = max(1, round(n * m["percent"] / 100)) if m["used_mb"] else 0
        print(f"  {T('RAM terpakai', 'RAM used'):15}{ui.paint(str(m['used_mb']) + ' MB', color, 'bold')} / {m['total_mb']} MB ({m['percent']}%)"
              + ui.paint(f"   target idle < {perf.TARGET_IDLE_RAM_MB} MB", "gray"))
        print("  " + ui.paint("█" * filled, color) + ui.paint("░" * (n - filled), "gray"))
        if m["swap_total_mb"]:
            print(f"  Swap (zram)    {m['swap_used_mb']} / {m['swap_total_mb']} MB")
    else:
        print(ui.paint(T("  RAM            tidak terbaca (/proc/meminfo, hanya Linux)", "  RAM            unreadable (/proc/meminfo, Linux only)"), "gray"))
    sv = d["running_services"]
    if sv is not None:
        c = "green" if sv <= perf.TARGET_SERVICES else "yellow"
        print(f"  {T('Layanan jalan', 'Services'):15}{ui.paint(str(sv), c, 'bold')}" + ui.paint(f"   target < {perf.TARGET_SERVICES}", "gray"))
    boot = d["boot_seconds"]
    if boot is not None:
        print(f"  {T('Waktu boot', 'Boot time'):15}{ui.paint(f'{boot:.1f} s', 'bold')}")
    print(f"  {T('Disk terpakai', 'Disk used'):15}{d['disk_used_gb']} / {d['disk_total_gb']} GB")
    if d["top_processes"]:
        print(ui.paint(T("\n  Proses terberat (RAM)", "\n  Heaviest processes (RAM)"), "bold", "cyan"))
        for mb, name in d["top_processes"]:
            print(f"    {mb:8.1f} MB  {name}")
    if args.check:
        print()
        for pr in problems:
            print(ui.paint(T("  MELEBIHI ANGGARAN: ", "  OVER BUDGET: ") + pr, "red", "bold"))
        if not problems:
            print(ui.paint(T("  Dalam anggaran jejak.", "  Within footprint budget."), "green"))
        print(ui.paint(T("  Rincian: flux why ram", "  Details: flux why ram"), "gray"))
    print()
    return 1 if problems else 0



# ---------- ciri khas: status, why, history, undo ----------

def _bar(score, n=10):
    if score is None:
        return ui.paint("·" * n, "gray"), "gray"
    color = "green" if score >= 85 else "yellow" if score >= 65 else "red"
    filled = round(n * score / 100)
    return ui.paint("█" * filled, color) + ui.paint("░" * (n - filled), "gray"), color


def cmd_status(args):
    from . import status
    with ui.Spinner(T("memeriksa kesehatan server ...", "checking server health ...")):
        d = status.collect()
    if args.save:
        status.save(d)
        if args.quiet:
            return 0
    if args.json:
        print(json.dumps(d, indent=2))
        return 0
    word, color = status.verdict(d["overall"])
    sec, fp, net, disk = d["security"], d["footprint"], d["network"], d["disk"]
    rows = []
    b, c = _bar(sec["score"])
    sec_score = str(sec["score"]).rjust(3)
    rows.append(f"{ui.paint(T('Keamanan', 'Security').ljust(9), 'bold')} {b} {ui.paint(sec_score, c, 'bold')}  "
                + ui.paint(T(f"nilai {sec['grade']}, {sec['advice']} saran", f"grade {sec['grade']}, {sec['advice']} advice"), "gray")
                + (ui.paint("  → flux audit", "cyan") if sec["advice"] else ""))
    b, c = _bar(fp["score"])
    ram = f"RAM {fp['ram_used_mb']} MB" if fp["ram_used_mb"] is not None else "RAM ?"
    svc = f", {fp['services']} {T('layanan', 'services')}" if fp["services"] is not None else ""
    rows.append(f"{ui.paint(T('Jejak', 'Footprint').ljust(9), 'bold')} {b} {ui.paint(str(fp['score'] if fp['score'] is not None else '-').rjust(3), c, 'bold')}  "
                + ui.paint(ram + svc, "gray") + (ui.paint("  → flux why ram", "cyan") if (fp["score"] or 100) < 85 else ""))
    b, c = _bar(net["score"])
    dns = f"DNS {net['dns_ms']} ms" if net["dns_ok"] else ui.paint(T("DNS GAGAL", "DNS FAILED"), "red")
    gw = (f", gateway {net['gateway_ms']} ms" if net["gateway_ms"] is not None else
          T(", gateway tidak menjawab", ", gateway not responding") if net["gateway"] else "")
    rows.append(f"{ui.paint(T('Jaringan', 'Network').ljust(9), 'bold')} {b} {ui.paint(str(net['score']).rjust(3), c, 'bold')}  " + ui.paint(dns + gw, "gray"))
    b, c = _bar(disk["score"])
    rows.append(f"{ui.paint('Disk     ', 'bold')} {b} {ui.paint(str(disk['score']).rjust(3), c, 'bold')}  "
                + ui.paint(f"{disk['used_percent']}% {T('terpakai', 'used')}", "gray"))
    if d["history_enabled"]:
        rows.append(f"{ui.paint(T('Perubahan', 'Changes').ljust(9), 'bold')} {ui.paint(str(d['changes_24h']), 'cyan', 'bold')} "
                    + T("dalam 24 jam", "in 24 hours")
                    + ui.paint("  → flux history", "cyan"))
    else:
        rows.append(f"{ui.paint(T('Perubahan', 'Changes').ljust(9), 'bold')} "
                    + ui.paint(T("pencatatan belum aktif", "tracking not active yet") + "  → sudo flux history snapshot", "gray"))
    if d["reboot_required"]:
        rows.append(ui.paint(T("Reboot diperlukan setelah update.", "Reboot required after updates."), "yellow"))
    title = f"FLUXA · {d['hostname']}"
    head = ui.paint(f"{word} {d['overall']}/100", color, "bold")
    print(tui.box([head, ""] + rows, title, "magenta"))
    print(ui.paint(T("  flux --help untuk semua perintah", "  flux --help for all commands"), "gray"))
    return 0


def cmd_fetch(args):
    from . import fetch
    if args.json:
        print(json.dumps(dict(fetch.details()), indent=2))
        return 0
    if args.pane:
        from . import galaxy
        if not sys.stdout.isatty():
            print(fetch.render())
            return 0
        # Panel tanpa henti (panel atas tmux di Mac): galaksi + FLUXA OS + detail lengkap, diperbarui tiap 5 detik
        return galaxy.play_pane(lambda cols: fetch.right_lines(palette=False, big=cols >= 34 + 3 + ui.BIG_LOGO_WIDTH + 2),
                                refresh=5.0)
    if args.anim:
        from . import galaxy
        right = fetch.right_lines()
        width = 34 + 3 + max(len(galaxy.strip_ansi(l)) for l in right)
        if galaxy.can_animate() and ui.width_cols() >= width:
            galaxy.play(right, duration=args.duration, until_key=args.until_key,
                        hint=T("tekan tombol apa saja untuk mulai", "press any key to start"))
            return 0
    print(fetch.render())
    return 0


def cmd_why(args):
    from . import why
    if not os.path.isdir("/proc/self"):
        print(T("flux why butuh Linux (/proc).", "flux why requires Linux (/proc)."), file=sys.stderr)
        return 1
    kind, value = why.resolve(args.target)
    if kind == "ram":
        rows = why.why_ram(args.top)
        if args.json:
            print(json.dumps(rows, indent=2))
            return 0
        print(ui.paint(T("\n  Siapa yang memakan RAM (per layanan)\n", "\n  What is using RAM (per service)\n"), "bold", "cyan"))
        vc = {"penting": "red", "bisa dimatikan": "green", "periksa": "yellow", "-": "gray"}
        vt = {"penting": T("penting", "essential"), "bisa dimatikan": T("bisa dimatikan", "can be disabled"),
              "periksa": T("periksa", "review"), "-": "-"}
        for g in rows:
            name, verdict = g["name"][:34].ljust(34), vt.get(g["verdict"], g["verdict"]).ljust(15)
            print(f"  {g['rss_mb']:8.1f} MB  {ui.paint(name, 'bold')} "
                  f"{ui.paint(verdict, vc.get(g['verdict'], 'gray'))}"
                  + ui.paint(f" {g['hint']}", "gray"))
        print(ui.paint(T("\n  RSS dijumlah per unit systemd; memori bersama bisa terhitung lebih dari sekali.\n",
                         "\n  RSS summed per systemd unit; shared memory may be counted more than once.\n"), "gray"))
        return 0
    if kind == "port":
        r = why.why_port(value)
        if args.json:
            print(json.dumps(r, indent=2, default=str))
            return 0 if r["listening"] else 1
        print()
        if not r["listening"]:
            print(T(f"  Tidak ada yang listen di port {ui.paint(value, 'bold')}.", f"  Nothing is listening on port {ui.paint(value, 'bold')}."))
            return 1
        for sk in r["sockets"]:
            exp = (ui.paint(T("terbuka ke SEMUA interface", "open on ALL interfaces"), "yellow", "bold") if sk["public"]
                   else ui.paint(T("hanya lokal", "local only"), "green"))
            sock = f"{sk['proto']} {sk['address']}:{value}"
            print(f"  {ui.paint(sock, 'bold', 'cyan')}  {exp}")
            for pr in sk["processes"]:
                print(f"    → {T('proses', 'process'):9}{ui.paint(pr['name'], 'bold')} (pid {pr['pid']}, user {pr['user']}"
                      + (f", {pr['rss_mb']} MB" if pr["rss_mb"] is not None else "") + ")")
                if pr.get("exe"):
                    print(f"    → {'program':9}{pr['exe']}")
                if pr.get("unit"):
                    extra = []
                    if pr.get("enabled"):
                        extra.append(f"{pr['enabled']} {T('saat boot', 'at boot')}")
                    if pr.get("triggered_by"):
                        extra.append(f"{T('dipicu', 'triggered by')} {pr['triggered_by']}")
                    print(f"    → {T('layanan', 'service'):9}{pr['unit']}" + (f" ({', '.join(extra)})" if extra else ""))
                if pr.get("since"):
                    print(f"    → {T('aktif', 'active'):9}{T('sejak', 'since')} {pr['since']}")
                if pr.get("package"):
                    print(f"    → {T('paket', 'package'):9}{pr['package']}")
        fw = r["firewall"]
        if fw == "aktif":
            rule = r["firewall_rule"]
            if rule is None and r["need_root"]:
                print(f"  Firewall   {T('aktif', 'active')} "
                      + ui.paint(T("(aturan butuh root: sudo flux why :%d)", "(rules need root: sudo flux why :%d)") % value, "gray"))
            elif rule in ("allow", "limit"):
                print(f"  Firewall   {T('aktif', 'active')}, port {value} {ui.paint(T('DIIZINKAN', 'ALLOWED'), 'yellow', 'bold')} ({rule})")
            else:
                print(f"  Firewall   {T('aktif', 'active')}, port {value} {ui.paint(T('diblokir', 'blocked'), 'green')} "
                      + T("(tidak ada aturan allow)", "(no allow rule)"))
        else:
            warn = any(sk["public"] for sk in r["sockets"])
            fw_t = {"tidak aktif": T("tidak aktif", "inactive"), "tidak terpasang": T("tidak terpasang", "not installed")}.get(fw, fw)
            print(f"  Firewall   {ui.paint(fw_t, 'yellow' if warn else 'gray')}"
                  + (ui.paint(T("  → port ini terjangkau dari jaringan. sudo flux harden",
                                "  → this port is reachable from the network. sudo flux harden"), "yellow") if warn else ""))
        if r["need_root"] and not any(sk["processes"] for sk in r["sockets"]):
            print(ui.paint(T("  Proses milik pengguna lain tersembunyi. Jalankan: sudo flux why :%d",
                             "  Processes of other users are hidden. Run: sudo flux why :%d") % value, "gray"))
        print()
        return 0
    if kind == "pid":
        info = why.proc_info(value)
        if not info["cmdline"] and not info["exe"]:
            print(T(f"proses {value} tidak ditemukan", f"process {value} not found"), file=sys.stderr)
            return 1
        info["package"] = why.package_of(info["exe"])
        if args.json:
            print(json.dumps(info, indent=2))
            return 0
        for k in ("pid", "cmdline", "exe", "user", "rss_mb", "unit", "package"):
            if info.get(k) is not None:
                print(f"  {ui.paint(f'{k:9}', 'cyan')} {info[k]}")
        return 0
    u = why.why_service(value)
    if not u:
        print(T(f"Layanan '{value}' tidak ditemukan.", f"Service '{value}' not found.")
              + T(" Contoh:", " Examples:") + " flux why ssh | flux why :22 | flux why ram", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(u, indent=2))
        return 0
    active = u.get("ActiveState") == "active"
    print()
    print(f"  {ui.paint(u['Id'], 'bold', 'cyan')}  {u.get('Description', '')}")
    print(f"    → status   " + ui.paint(f"{u.get('ActiveState')} ({u.get('SubState')})", "green" if active else "yellow")
          + (f" {T('sejak', 'since')} {u['ActiveEnterTimestamp']}" if active and u.get("ActiveEnterTimestamp") else ""))
    print(f"    → boot     {u.get('UnitFileState') or '-'}"
          + (f", {T('diaktifkan oleh', 'enabled by')} {u['WantedBy']}" if u.get("WantedBy") else ""))
    if u.get("TriggeredBy"):
        print(f"    → {T('dipicu', 'trigger'):9}{u['TriggeredBy']} " + T("(jalan saat dibutuhkan)", "(starts on demand)"))
    print(f"    → config   {u.get('FragmentPath') or '-'}")
    if u.get("DropInPaths"):
        print(f"    → override {u['DropInPaths']}")
    if u.get("exec"):
        print(f"    → program  {u['exec']}" + (f" (user {u['User']})" if u.get("User") else ""))
    if u.get("package"):
        print(f"    → {T('paket', 'package'):9}{u['package']}")
    if u.get("memory_mb") is not None:
        print(f"    → RAM      {u['memory_mb']} MB")
    if u.get("ports"):
        print(f"    → port     {', '.join(u['ports'])}")
    if u.get("NRestarts", "0") not in ("0", ""):
        print(ui.paint(T(f"    → restart  {u['NRestarts']} kali (cek: journalctl -u {u['Id']})",
                         f"    → restart  {u['NRestarts']} times (check: journalctl -u {u['Id']})"), "yellow"))
    if u["essential"]:
        print(ui.paint(T("  Penting bagi sistem: jangan dimatikan.", "  Essential to the system: do not disable."), "gray"))
    elif u["hint"]:
        print(ui.paint(T("  Bisa dimatikan: ", "  Can be disabled: ") + f"{u['hint']}. sudo systemctl disable --now {u['Id']}", "gray"))
    print()
    return 0


def _fmt_time(ts):
    import datetime as dt
    return dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def cmd_history(args):
    from . import history
    try:
        if args.action == "snapshot":
            cid = history.snapshot(args.reason)
            if not args.quiet:
                print(f"snapshot {cid}" if cid else T("tidak ada perubahan sejak snapshot terakhir", "no changes since the last snapshot"))
            return 0
        if args.action == "diff":
            if not args.path:
                print(T("pemakaian: flux history diff <berkas di /etc>", "usage: flux history diff <file in /etc>"), file=sys.stderr)
                return 2
            out = history.diff(args.path)
            print(out if out.strip() else T("belum ada perubahan tercatat untuk berkas ini", "no recorded changes for this file yet"))
            return 0
        since = history.parse_since(args.since) if args.since else None
        events = history.timeline(since)[: args.limit]
    except history.HistoryError as e:
        print(f"flux history: {e}", file=sys.stderr)
        return 1
    if args.json:
        print(history.to_json(events))
        return 0
    if not history.initialized():
        print(ui.paint(T("Pencatatan /etc belum aktif. Mulai dengan: sudo flux history snapshot",
                         "/etc tracking is not active yet. Start with: sudo flux history snapshot"), "yellow"))
    elif not os.access(history.git_dir(), os.R_OK):
        print(ui.paint(T("Perubahan /etc hanya bisa dibaca root: sudo flux history",
                         "/etc changes are readable by root only: sudo flux history"), "gray"))
    if not events:
        print(T("Tidak ada perubahan tercatat", "No recorded changes") + (f" {T('sejak', 'since')} {args.since}." if args.since else "."))
        return 0
    icon = {"etc": ui.paint("◆ etc ", "magenta"), "apt": ui.paint("◆ apt ", "cyan"), "boot": ui.paint("◆ boot", "gray")}
    for e in events:
        line = f"  {ui.paint(_fmt_time(e['time']), 'gray')}  {icon[e['kind']]}  "
        if e["kind"] == "etc":
            files = e["files"]
            names = ", ".join(f["path"] for f in files[:3]) + (f" (+{len(files) - 3})" if len(files) > 3 else "")
            line += f"{ui.paint(e['id'], 'yellow')} {e['title']}" + (ui.paint(f"  {names}", "gray") if names else "")
        elif e["kind"] == "apt":
            ch = e["changes"]
            parts = [f"{k} {len(v)}" for k, v in ch.items() if v]
            pk = [p for v in ch.values() for p in v][:4]
            line += e["title"][:60] + ui.paint(f"  {', '.join(parts)}: {', '.join(pk)}" if parts else "", "gray") \
                + (ui.paint(f"  {T('oleh', 'by')} {e['by']}", "gray") if e.get("by") else "")
        else:
            line += e["title"]
        print(line)
    print(ui.paint(T("\n  Detail: flux history diff /etc/<berkas>   Kembalikan: sudo flux undo <id>",
                     "\n  Details: flux history diff /etc/<file>   Revert: sudo flux undo <id>"), "gray"))
    return 0


def cmd_undo(args):
    from . import history
    try:
        safety, files = history.undo(args.id, args.paths or None, dry_run=args.dry_run)
    except history.HistoryError as e:
        print(f"flux undo: {e}", file=sys.stderr)
        return 1
    label = {"A": T("hapus (berkas baru)", "remove (new file)"), "M": T("kembalikan", "revert"),
             "D": T("pulihkan (terhapus)", "restore (deleted)")}
    for st, rel in files:
        print(f"  {label.get(st[0], st):22} /etc/{rel}")
    if args.dry_run:
        print(ui.paint(T(f"\n  [dry-run] {len(files)} berkas akan dikembalikan. Jalankan tanpa --dry-run untuk menerapkan.",
                         f"\n  [dry-run] {len(files)} files would be reverted. Run without --dry-run to apply."), "gray"))
    else:
        print(ui.paint(T(f"\n  Selesai. Keadaan sebelum undo tersimpan sebagai {safety or 'snapshot terakhir'}"
                         " (bisa di-undo lagi). Restart layanan terkait bila perlu.",
                         f"\n  Done. The state before undo is saved as {safety or 'the last snapshot'}"
                         " (can be undone again). Restart related services if needed."), "green"))
    return 0


def cmd_harden(args):
    from . import harden
    try:
        if args.rollback:
            files = harden.rollback()
            print(ui.paint(T(f"Rollback selesai ({len(files)} berkas).", f"Rollback complete ({len(files)} files)."), "green"))
            return 0
        steps = harden.plan()
    except Exception as e:  # noqa: BLE001
        print(f"flux harden: {e}", file=sys.stderr)
        return 1
    if args.json and not args.apply:
        print(json.dumps([s.as_dict() for s in steps], indent=2))
        return 0
    if not steps:
        print(ui.paint(T("Tidak ada yang perlu diperketat. Cek: flux audit", "Nothing to harden. Check: flux audit"), "green"))
        return 0
    print(ui.paint("\n  FLUX HARDEN", "bold", "cyan") + ui.paint(T("  - rencana\n", "  - plan\n"), "gray"))
    for s in steps:
        mark = ui.paint(T("lewati  ", "skip    "), "gray") if s.skip_reason else ui.paint(T("terapkan", "apply   "), "green", "bold")
        print(f"  [{mark}] {ui.paint(s.title, 'bold')}  {ui.paint(s.detail, 'gray')}")
        if s.skip_reason:
            print(ui.paint(f"             {s.skip_reason}", "yellow"))
    if not args.apply:
        print(ui.paint(T("\n  Belum ada yang diubah. Terapkan: sudo flux harden --apply   (bisa: --rollback)\n",
                         "\n  Nothing changed yet. Apply: sudo flux harden --apply   (undo: --rollback)\n"), "gray"))
        return 0
    if os.geteuid() != 0:
        print(T("butuh root: sudo flux harden --apply", "requires root: sudo flux harden --apply"), file=sys.stderr)
        return 1
    if not args.yes:
        try:
            if not tui.confirm(T("\n  Terapkan langkah di atas?", "\n  Apply the steps above?"), False):
                print(T("Dibatalkan.", "Cancelled."))
                return 0
        except EOFError:
            print(T("\nDibatalkan (tidak ada input). Pakai --yes untuk skrip.", "\nCancelled (no input). Use --yes in scripts."))
            return 1
    print()
    try:
        state = harden.apply(steps)
    except Exception as e:  # noqa: BLE001
        print(f"flux harden: {e}", file=sys.stderr)
        return 1
    if state and state.get("failed"):
        return 1
    print(ui.paint(T("\n  Selesai. Cek: flux audit   Kembalikan: sudo flux harden --rollback\n",
                     "\n  Done. Check: flux audit   Revert: sudo flux harden --rollback\n"), "green"))
    return 0


def cmd_get(args):
    from . import get
    if args.list or not args.tool:
        for name, (_, desc) in get.TOOLS.items():
            v = get.installed_version(name)
            state = ui.paint(v, "green") if v else ui.paint(T("belum", "no"), "gray")
            print(f"  {ui.paint(f'{name:10}', 'bold')} {state:>8}  {ui.paint(desc, 'gray')}")
        print(ui.paint(T("\n  Pasang: sudo flux get <tool> [--version vX.Y.Z]   Hapus: sudo flux get --remove <tool>",
                         "\n  Install: sudo flux get <tool> [--version vX.Y.Z]   Remove: sudo flux get --remove <tool>"), "gray"))
        return 0
    try:
        if args.remove:
            ok = get.remove(args.tool)
            print(T(f"{args.tool} dihapus", f"{args.tool} removed") if ok
                  else T(f"{args.tool} tidak terpasang di {get.BIN_DIR}", f"{args.tool} is not installed in {get.BIN_DIR}"))
            return 0
        with ui.Spinner(T(f"mengunduh dan memverifikasi {args.tool} ...", f"downloading and verifying {args.tool} ...")):
            v = get.install(args.tool, args.version)
    except get.GetError as e:
        print(f"flux get: {e}", file=sys.stderr)
        return 1
    print(ui.paint(T(f"{args.tool} {v} terpasang di {get.BIN_DIR} (checksum terverifikasi)",
                     f"{args.tool} {v} installed in {get.BIN_DIR} (checksum verified)"), "green"))
    return 0


def cmd_mirror(args):
    from . import netx
    from concurrent.futures import ThreadPoolExecutor
    codename = netx.current_codename()
    with ui.Spinner(T(f"menguji {len(netx.MIRRORS_ID)} mirror ({codename}) ...", f"testing {len(netx.MIRRORS_ID)} mirrors ({codename}) ...")):
        with ThreadPoolExecutor(max_workers=8) as ex:
            results = list(ex.map(lambda m: netx.probe_mirror(m[0], codename), netx.MIRRORS_ID))
    names = dict(netx.MIRRORS_ID)
    ranked = netx.rank_mirrors(results)
    cur = netx.current_mirror()
    if args.json:
        print(json.dumps({"current": cur, "results": results, "best": ranked[0]["uri"] if ranked else None}, indent=2))
    else:
        print(ui.paint(T(f"\n  Mirror Ubuntu ({codename}) dari server ini\n", f"\n  Ubuntu mirrors ({codename}) from this server\n"), "bold", "cyan"))
        order = ranked + [r for r in results if not r["ok"]]
        for i, r in enumerate(order):
            star = ui.paint("★", "yellow") if ranked and r is ranked[0] else " "
            here = ui.paint(T(" (dipakai)", " (in use)"), "cyan") if cur and r["uri"].rstrip("/") == cur.rstrip("/") else ""
            if r["ok"]:
                print(f"  {star} {r['kbps']:6} KB/s {r['ms']:5} ms  {ui.paint(r['uri'], 'bold')}{here}"
                      + ui.paint(f"  {names.get(r['uri'], '')}", "gray"))
            else:
                print(f"    {ui.paint(T('gagal', 'failed'), 'red'):>16}        {r['uri']}" + ui.paint(f"  {r.get('error', '')}", "gray"))
    if not ranked:
        print(T("Tidak ada mirror yang bisa dipakai.", "No usable mirror found."), file=sys.stderr)
        return 1
    if not args.apply:
        if not args.json:
            print(ui.paint(T("\n  Pakai yang tercepat: sudo flux mirror --apply\n", "\n  Use the fastest: sudo flux mirror --apply\n"), "gray"))
        return 0
    if os.geteuid() != 0:
        print(T("butuh root: sudo flux mirror --apply", "requires root: sudo flux mirror --apply"), file=sys.stderr)
        return 1
    from . import history
    best = ranked[0]["uri"]
    try:
        history.snapshot("sebelum flux mirror")
    except history.HistoryError:
        pass
    path = "/etc/apt/sources.list.d/ubuntu.sources"
    with open(path, "w") as f:
        f.write(netx.ubuntu_sources(best, codename))
    try:
        cid = history.snapshot(f"flux mirror: {best}")
    except history.HistoryError:
        cid = None
    print(ui.paint(T(f"Mirror diganti ke {best}. Jalankan: sudo apt update", f"Mirror switched to {best}. Run: sudo apt update"), "green")
          + (ui.paint(T(f"  (kembalikan: sudo flux undo {cid})", f"  (revert: sudo flux undo {cid})"), "gray") if cid else ""))
    return 0


def cmd_net_dns(args):
    from . import netx
    servers = args.servers or (netx.system_resolvers() + [s for s, _ in netx.PUBLIC_RESOLVERS])
    seen, rows = set(), []
    labels = dict(netx.PUBLIC_RESOLVERS)
    for s in servers:
        if s in seen:
            continue
        seen.add(s)
        r = netx.dns_query(s, args.name, args.timeout)
        r["label"] = labels.get(s, T("sistem", "system"))
        rows.append(r)
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        print(ui.paint(T(f"\n  Resolusi {args.name}\n", f"\n  Resolving {args.name}\n"), "bold", "cyan"))
        for r in rows:
            st = ui.paint(" OK ", "bold", "green") if r["ok"] else ui.paint("FAIL", "bold", "red")
            ms = f"{r['ms']:7.1f} ms" if r.get("ms") is not None else " " * 10
            note = r.get("rcode") if r.get("rcode") and r.get("rcode") != "OK" else r.get("error", "")
            server = r["server"].ljust(16)
            print(f"  [{st}] {ms}  {ui.paint(server, 'bold')} "
                  f"{ui.paint(r['label'], 'gray')} {ui.paint(note or '', 'red')}")
        print()
    return 0 if any(r["ok"] for r in rows) else 1


def cmd_net_path(args):
    from . import netx
    with ui.Spinner(T(f"menelusuri jalur ke {args.host} ...", f"tracing path to {args.host} ...")):
        hops, raw, ok = netx.path_report(args.host, args.count)
    if hops is None:
        print(raw, file=sys.stdout if ok else sys.stderr)
        return 0 if ok else 1
    if args.json:
        print(json.dumps(hops, indent=2))
        return 0
    print(ui.paint(T(f"\n  Jalur ke {args.host}\n", f"\n  Path to {args.host}\n"), "bold", "cyan"))
    for h in hops:
        loss = h["loss"] or 0
        c = "green" if loss == 0 else "yellow" if loss < 20 else "red"
        print(f"  {str(h['hop']):>3}  {h['host']:40} {ui.paint(f'{loss:5.1f}% ' + T('hilang', 'loss'), c)}  "
              + T(f"rata2 {h['avg_ms']} ms  terburuk {h['worst_ms']} ms", f"avg {h['avg_ms']} ms  worst {h['worst_ms']} ms"))
    print()
    return 0


def cmd_net_bench(args):
    from . import netx
    try:
        if args.target.startswith(("http://", "https://")):
            with ui.Spinner(T(f"mengunduh dari {args.target} ...", f"downloading from {args.target} ...")):
                r = netx.bench_http(args.target, timeout=args.seconds * 3)
            out = {"mode": "http", **r}
        else:
            with ui.Spinner(f"iperf3 → {args.target} ({args.seconds} s) ..."):
                r = netx.bench_iperf(args.target, args.seconds, args.reverse)
            out = {"mode": "iperf3", **r}
    except Exception as e:  # noqa: BLE001
        print(f"flux net bench: {e}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(out, indent=2))
    elif out["mode"] == "http":
        print(f"  {T('Unduh', 'Download')}  {ui.paint(str(out['mbps']) + ' Mbit/s', 'bold', 'green')}  "
              f"({out['bytes'] // 1024} KB {T('dalam', 'in')} {out['seconds']} s)")
    else:
        print(f"  {T('Kirim', 'Send')}  {ui.paint(str(out['sent_mbps']) + ' Mbit/s', 'bold', 'green')}   "
              f"{T('Terima', 'Receive')} {ui.paint(str(out['received_mbps']) + ' Mbit/s', 'bold', 'green')}   retransmit {out['retransmits']}")
    return 0

def cmd_net_watch(args):
    from . import netwatch
    if args.interval <= 0:
        print(T("--interval harus lebih dari 0", "--interval must be greater than 0"), file=sys.stderr)
        return 2
    return netwatch.watch(args.interval, args.once)


def cmd_banner(args):
    from . import galaxy
    if args.pane:
        if not sys.stdout.isatty():
            print(ui.banner(__version__, VENDOR, SITE, DOWNLOAD))
            return 0
        return galaxy.play_pane(lambda cols: ui.banner_text(
            __version__, VENDOR, SITE, DOWNLOAD, big=cols >= 34 + 3 + ui.BIG_LOGO_WIDTH + 2))
    if not args.static and galaxy.can_animate() and ui.width_cols() >= 78:
        galaxy.play(ui.banner_text(__version__, VENDOR, SITE, DOWNLOAD), loop=args.loop,
                    hint=T("Ctrl-C untuk berhenti", "Ctrl-C to stop") if args.loop else None)
        return 0
    print(ui.banner(__version__, VENDOR, SITE, DOWNLOAD))
    return 0


def cmd_info(args):
    total, used, free = shutil.disk_usage("/")
    osr = os_release()
    info = {
        "os": osr.get("PRETTY_NAME") or f"{platform.system()} ({T('bukan Fluxa OS', 'not Fluxa OS')})",
        "flux": __version__,
        "kernel": platform.release(),
        "arch": platform.machine(),
        "hostname": platform.node(),
        "cpus": os.cpu_count(),
        "uptime": uptime_text(),
        "disk_free_gb": round(free / 1e9, 1),
    }
    if args.json:
        print(json.dumps(info, indent=2))
    else:
        for k, v in info.items():
            if v is not None:
                print(f"{ui.paint(f'{k:14}', 'cyan')} {ui.paint(v, 'bold')}")
    return 0


def cmd_doctor(args):
    status = tool_status()
    if args.json:
        print(json.dumps(status, indent=2))
    else:
        for s in status:
            name = ui.paint(f"{s['tool']:10}", "bold")
            if s["installed"]:
                tag = ui.badge(True)
            elif s["required"]:
                tag = ui.badge(False)
            else:
                tag = ui.paint(T("OPSI", "OPT "), "gray")
            ver = ui.paint(s["version"], "gray") if s["installed"] else ui.paint(
                T("opsional, di luar arsip Ubuntu", "optional, outside the Ubuntu archive") if not s["required"]
                else T("belum terpasang", "not installed"), "gray")
            print(f"[{tag}] {name} {ver}")
    missing = [s for s in status if not s["installed"] and s["required"]]
    optional = [s for s in status if not s["installed"] and not s["required"]]
    if not args.json:
        if missing:
            pkgs = " ".join(sorted({s["package"] for s in missing}))
            print(ui.paint(T("\nBelum terpasang: ", "\nNot installed: ") + ", ".join(s["tool"] for s in missing), "yellow"))
            print(T("Pasang dengan:  ", "Install with:  ") + f"sudo apt install {pkgs}")
        for s in optional:
            print(ui.paint(T(f"Opsional {s['tool']}: sudo flux get {s['tool']}  ({EXTERNAL_HINTS.get(s['tool'], '')})",
                             f"Optional {s['tool']}: sudo flux get {s['tool']}  ({EXTERNAL_HINTS.get(s['tool'], '')})"), "gray"))
    return 1 if missing and args.strict else 0


def cmd_update(args):
    steps = [["apt-get", "update"], ["apt-get", "-y", "upgrade"]]
    if args.dry_run:
        for step in steps:
            print("[dry-run]", " ".join(step))
        return 0
    if not shutil.which("apt-get"):
        print(T("apt-get tidak ditemukan: flux update hanya untuk Fluxa OS / Ubuntu.",
                "apt-get not found: flux update is for Fluxa OS / Ubuntu only."), file=sys.stderr)
        return 1
    if os.geteuid() != 0:
        print(T("flux update butuh root. Jalankan: sudo flux update", "flux update requires root. Run: sudo flux update"), file=sys.stderr)
        return 1
    for step in steps:
        print(ui.paint("$ " + " ".join(step), "cyan"))
        if subprocess.call(step) != 0:
            return 1
    return 0


def parse_ss(text):
    """Parse output `ss -H -tuln` menjadi list dict."""
    rows = []
    for line in text.splitlines():
        f = line.split()
        if len(f) < 5:
            continue
        addr, _, port = f[4].rpartition(":")
        rows.append({"proto": f[0], "state": f[1], "address": addr or "*", "port": port})
    return rows


def cmd_net_ports(args):
    if not shutil.which("ss"):
        print(T("perintah 'ss' tidak ditemukan (paket iproute2)", "'ss' not found (package iproute2)"), file=sys.stderr)
        return 1
    r = subprocess.run(["ss", "-H", "-tuln"], capture_output=True, text=True)
    if r.returncode != 0:
        print(T("ss gagal: ", "ss failed: ") + r.stderr.strip(), file=sys.stderr)
        return 1
    rows = parse_ss(r.stdout)
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        print(ui.paint(f"{'PROTO':6}{'STATE':10}{'ADDRESS':28}PORT", "bold", "cyan"))
        for r in rows:
            color = "yellow" if r["address"] in ("0.0.0.0", "*", "[::]") else "green"
            proto = ui.paint(f"{r['proto']:6}", "blue")
            addr = ui.paint(f"{r['address']:28}", color)
            print(f"{proto}{r['state']:10}{addr}{ui.paint(r['port'], 'bold')}")
    return 0


def parse_target(t, default_port=443):
    """'host', 'host:port', '[v6]:port' -> (host, port). ValueError bila port tidak valid."""
    if t.startswith("["):
        host, _, rest = t[1:].partition("]")
        port = rest.lstrip(":")
    elif t.count(":") == 1:
        host, _, port = t.partition(":")
    else:                       # nama host atau IPv6 tanpa port
        host, port = t, ""
    port = int(port) if port else default_port
    if not 0 < port < 65536:
        raise ValueError(port)
    return host, port


def check_target(host, port, timeout=3):
    """Cek DNS + koneksi TCP ke host:port. Return dict hasil."""
    res = {"host": host, "port": port, "dns": False, "tcp": False, "ms": None, "error": ""}
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as e:
        res["error"] = str(e) or e.__class__.__name__
        return res
    res["dns"] = True
    for family, stype, proto, _, addr in infos:      # coba semua alamat (IPv6 lalu IPv4, dst.)
        try:
            with socket.socket(family, stype, proto) as s:
                s.settimeout(timeout)
                t = time.monotonic()
                s.connect(addr)
                res["ms"] = round((time.monotonic() - t) * 1000, 1)
            res["tcp"], res["address"], res["error"] = True, addr[0], ""
            return res
        except OSError as e:
            res["error"] = str(e) or e.__class__.__name__
    return res


def cmd_net_check(args):
    labels = {}
    if args.id:
        from . import netx
        targets = [f"{h}:{p}" for h, p, _ in netx.TARGETS_ID] + list(args.targets)
        labels = {f"{h}:{p}": T(*d) for h, p, d in netx.TARGETS_ID}
    else:
        targets = args.targets or ["1.1.1.1:443", "8.8.8.8:53", "fluxa.co.id:443"]
    results = []
    for t in targets:
        try:
            host, port = parse_target(t)
        except ValueError:
            print(T(f"target tidak valid: {t} (format host[:port])", f"invalid target: {t} (format host[:port])"), file=sys.stderr)
            return 2
        with ui.Spinner(T(f"mengecek {t} ...", f"checking {t} ...")):
            r = check_target(host, port, args.timeout)
            if t in labels:
                r["label"] = labels[t]
            results.append(r)
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        width = max(len(f"{r['host']}:{r['port']}") for r in results) + 2
        for r in results:
            status = ui.paint(" OK ", "bold", "green") if r["tcp"] else ui.paint("FAIL", "bold", "red")
            ms = ui.paint(f"{r['ms']} ms", "green") if r["ms"] is not None else ui.paint(r["error"], "red")
            label = ui.paint(f"  {r['label']}", "gray") if r.get("label") else ""
            hp = f"{r['host']}:{r['port']}".ljust(width)
            print(f"[{status}] {ui.paint(hp, 'bold')}{ms}{label}")
    return 0 if all(r["tcp"] for r in results) else 1


def cmd_net_top(args):
    """Jalankan monitor interaktif yang tersedia."""
    tool, need_root = NET_TOP_TOOLS[args.mode]
    path = shutil.which(tool)
    if not path:
        print(T(f"{tool} belum terpasang. Pasang dengan: sudo apt install {tool}",
                f"{tool} is not installed. Install with: sudo apt install {tool}"), file=sys.stderr)
        return 1
    if need_root and os.geteuid() != 0:
        print(T(f"mode '{args.mode}' ({tool}) butuh root. Jalankan: sudo flux net top {args.mode}",
                f"mode '{args.mode}' ({tool}) requires root. Run: sudo flux net top {args.mode}"), file=sys.stderr)
        return 1
    if not sys.stdout.isatty():
        print(T("flux net top butuh terminal interaktif (TTY). Untuk skrip pakai: flux net watch --once",
                "flux net top needs an interactive terminal (TTY). In scripts use: flux net watch --once"), file=sys.stderr)
        return 1
    if not os.environ.get("TERM") or os.environ.get("TERM") == "dumb":
        os.environ["TERM"] = "xterm-256color"
    os.execvp(path, [tool])


def cmd_lang(args):
    from . import i18n
    if not args.value:
        cur, src = i18n.detect()
        where = {"FLUX_LANG": "FLUX_LANG", "user": i18n.user_file(), "system": i18n.SYSTEM_FILE,
                 "default": T("bawaan", "default")}.get(src, src)
        print(f"{i18n.LANGS[cur]} ({cur})  " + ui.paint(T(f"diatur oleh: {where}", f"set by: {where}"), "gray"))
        print(ui.paint(T("  Ganti: flux lang en | flux lang id   Seluruh sistem: sudo flux lang --system en",
                         "  Change: flux lang en | flux lang id   System-wide: sudo flux lang --system en"), "gray"))
        return 0
    if args.system and os.geteuid() != 0:
        print(T("butuh root: sudo flux lang --system ", "requires root: sudo flux lang --system ") + args.value, file=sys.stderr)
        return 1
    path = i18n.save(args.value, system=args.system)
    i18n.set_lang(args.value)
    print(ui.paint(T(f"Bahasa: {i18n.LANGS[args.value]} (disimpan di {path})",
                     f"Language: {i18n.LANGS[args.value]} (saved to {path})"), "green"))
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="flux", description=T("Fluxa OS “Nova” - OS CLI untuk server, DevOps, jaringan & programmer",
                                                           "Fluxa OS “Nova” - CLI OS for servers, DevOps, networking & programmers"))
    p.add_argument("-V", "--version", action="version", version=ui.version_label(__version__))
    sub = p.add_subparsers(dest="command", metavar=T("<perintah>", "<command>"))
    J = T("keluaran JSON", "JSON output")

    sub.add_parser("version", help=T("tampilkan versi Fluxa OS", "show the Fluxa OS version")).set_defaults(func=cmd_version)

    b = sub.add_parser("banner", help=T("tampilkan logo Fluxa OS (animasi)", "show the Fluxa OS logo (animated)"))
    b.add_argument("--static", action="store_true", help=T("tanpa animasi", "no animation"))
    b.add_argument("--loop", action="store_true", help=T("galaksi terus berputar sampai Ctrl-C", "keep the galaxy spinning until Ctrl-C"))
    b.add_argument("--pane", action="store_true", help=T("mode panel tanpa henti (mis. panel atas tmux)",
                                                         "endless panel mode (e.g. a tmux top pane)"))
    b.set_defaults(func=cmd_banner)

    i = sub.add_parser("info", help=T("ringkasan sistem", "system summary"))
    i.add_argument("--json", action="store_true", help=J)
    i.set_defaults(func=cmd_info)

    d = sub.add_parser("doctor", help=T("cek toolchain dev/devops", "check the dev/devops toolchain"))
    d.add_argument("--json", action="store_true", help=J)
    d.add_argument("--strict", action="store_true", help=T("exit 1 bila ada tool wajib yang hilang", "exit 1 if a required tool is missing"))
    d.set_defaults(func=cmd_doctor)

    n = sub.add_parser("net", help=T("monitoring & diagnostik jaringan", "network monitoring & diagnostics"))
    ns = n.add_subparsers(dest="net_command", metavar=T("<aksi>", "<action>"), required=True)
    p1 = ns.add_parser("ports", help=T("daftar port yang listen", "list listening ports"))
    p1.add_argument("--json", action="store_true", help=J)
    p1.set_defaults(func=cmd_net_ports)
    p2 = ns.add_parser("check", help=T("cek DNS & konektivitas TCP (host[:port] ...)", "check DNS & TCP connectivity (host[:port] ...)"))
    p2.add_argument("targets", nargs="*")
    p2.add_argument("--json", action="store_true", help=J)
    p2.add_argument("--timeout", type=float, default=3.0, help=T("batas waktu per target (detik)", "timeout per target (seconds)"))
    p2.add_argument("--id", action="store_true", help=T("tambahkan titik acuan jaringan Indonesia", "add Indonesian network reference points"))
    p2.set_defaults(func=cmd_net_check)
    p3 = ns.add_parser("top", help=T("monitor interaktif (process/connections/packets butuh root)",
                                     "interactive monitor (process/connections/packets need root)"))
    p3.add_argument("mode", choices=list(NET_TOP_TOOLS), nargs="?", default="bandwidth")
    p3.set_defaults(func=cmd_net_top)
    p4 = ns.add_parser("watch", help=T("dashboard jaringan live (Ctrl-C untuk keluar)", "live network dashboard (Ctrl-C to quit)"))
    p4.add_argument("--interval", type=float, default=1.0)
    p4.add_argument("--once", action="store_true", help=T("satu sampel lalu keluar", "one sample, then exit"))
    p4.set_defaults(func=cmd_net_watch)
    p5 = ns.add_parser("dns", help=T("bandingkan kecepatan resolver DNS (sistem + publik)", "compare DNS resolver speed (system + public)"))
    p5.add_argument("name", nargs="?", default="archive.ubuntu.com")
    p5.add_argument("--server", dest="servers", action="append", help=T("resolver tertentu (boleh berulang)", "specific resolver (repeatable)"))
    p5.add_argument("--timeout", type=float, default=2.0)
    p5.add_argument("--json", action="store_true", help=J)
    p5.set_defaults(func=cmd_net_dns)
    p6 = ns.add_parser("path", help=T("jalur ke host per hop: kehilangan paket & latensi (mtr)", "per-hop path to a host: packet loss & latency (mtr)"))
    p6.add_argument("host")
    p6.add_argument("--count", type=int, default=5)
    p6.add_argument("--json", action="store_true", help=J)
    p6.set_defaults(func=cmd_net_path)
    p7 = ns.add_parser("bench", help=T("uji throughput: server iperf3 atau URL http(s)", "throughput test: iperf3 server or http(s) URL"))
    p7.add_argument("target", help=T("host iperf3 atau URL", "iperf3 host or URL"))
    p7.add_argument("--seconds", type=int, default=5)
    p7.add_argument("--reverse", action="store_true", help=T("iperf3: ukur arah unduh", "iperf3: measure download direction"))
    p7.add_argument("--json", action="store_true", help=J)
    p7.set_defaults(func=cmd_net_bench)

    a = sub.add_parser("audit", help=T("skor keamanan server (0-100) + saran", "server security score (0-100) + advice"))
    a.add_argument("--json", action="store_true", help=J)
    a.add_argument("--min", type=int, default=0, help=T("exit 1 bila skor di bawah nilai ini", "exit 1 if the score is below this"))
    a.set_defaults(func=cmd_audit)

    pf = sub.add_parser("perf", help=T("ukur jejak sistem: RAM, layanan, boot", "measure footprint: RAM, services, boot"))
    pf.add_argument("--json", action="store_true", help=J)
    pf.add_argument("--check", action="store_true", help=T("exit 1 bila melebihi anggaran RAM/layanan (untuk CI)",
                                                          "exit 1 if over the RAM/services budget (for CI)"))
    pf.set_defaults(func=cmd_perf)

    st = sub.add_parser("status", help=T("kartu kesehatan server (sama dengan `flux` tanpa argumen)",
                                         "server health card (same as `flux` without arguments)"))
    st.add_argument("--json", action="store_true", help=J)
    st.add_argument("--save", action="store_true", help=T("simpan ke /run/flux/status.json (dipakai MOTD)", "save to /run/flux/status.json (used by MOTD)"))
    st.add_argument("--quiet", action="store_true")
    st.set_defaults(func=cmd_status)

    fe = sub.add_parser("fetch", help=T("ringkasan sistem ala neofetch dengan logo shuriken Fluxa",
                                        "neofetch-style system summary with the Fluxa shuriken logo"))
    fe.add_argument("--json", action="store_true", help=J)
    fe.add_argument("--anim", action="store_true", help=T("dengan animasi Nova galaxy (hanya di terminal interaktif)",
                                                          "with the Nova galaxy animation (interactive terminals only)"))
    fe.add_argument("--duration", type=float, default=2.4, help=T("lama animasi (detik)", "animation length (seconds)"))
    fe.add_argument("--pane", action="store_true", help=T("mode panel tanpa henti, detail diperbarui tiap 5 detik",
                                                         "endless panel mode, details refreshed every 5 seconds"))
    fe.add_argument("--until-key", action="store_true", help=T("animasi berjalan terus sampai tombol ditekan",
                                                               "keep animating until a key is pressed"))
    fe.set_defaults(func=cmd_fetch)

    wy = sub.add_parser("why", help=T("telusuri penyebab: flux why :5432 | ssh | ram | pid:1234",
                                      "trace the cause: flux why :5432 | ssh | ram | pid:1234"))
    wy.add_argument("target", help=T(":PORT atau PORT, nama layanan, ram, atau pid:N", ":PORT or PORT, service name, ram, or pid:N"))
    wy.add_argument("--top", type=int, default=10, help=T("jumlah baris untuk `why ram`", "number of rows for `why ram`"))
    wy.add_argument("--json", action="store_true", help=J)
    wy.set_defaults(func=cmd_why)

    hi = sub.add_parser("history", help=T("catatan perubahan mesin: /etc, paket, boot", "machine change log: /etc, packages, boots"))
    hi.add_argument("action", nargs="?", choices=["list", "diff", "snapshot"], default="list")
    hi.add_argument("path", nargs="?", help=T("berkas untuk `diff`", "file for `diff`"))
    hi.add_argument("--since", help=T("1d, 12h, kemarin, hari-ini, 2026-12-01", "1d, 12h, yesterday, today, 2026-12-01"))
    hi.add_argument("--limit", type=int, default=40)
    hi.add_argument("--reason", default="manual", help=T("keterangan snapshot", "snapshot note"))
    hi.add_argument("--quiet", action="store_true")
    hi.add_argument("--json", action="store_true", help=J)
    hi.set_defaults(func=cmd_history)

    ud = sub.add_parser("undo", help=T("kembalikan perubahan /etc dari `flux history` (butuh root)", "revert /etc changes from `flux history` (root)"))
    ud.add_argument("id")
    ud.add_argument("paths", nargs="*", help=T("hanya berkas ini", "only these files"))
    ud.add_argument("--dry-run", action="store_true")
    ud.set_defaults(func=cmd_undo)

    hd = sub.add_parser("harden", help=T("terapkan saran audit dengan aman (bisa rollback)", "safely apply audit advice (with rollback)"))
    hd.add_argument("--apply", action="store_true", help=T("terapkan (butuh root)", "apply (root)"))
    hd.add_argument("--yes", action="store_true", help=T("tanpa konfirmasi", "no confirmation"))
    hd.add_argument("--rollback", action="store_true", help=T("kembalikan penerapan terakhir", "revert the last apply"))
    hd.add_argument("--json", action="store_true", help=J)
    hd.set_defaults(func=cmd_harden)

    gt = sub.add_parser("get", help=T("pasang kubectl/helm/terraform dari sumber resmi (terverifikasi)",
                                      "install kubectl/helm/terraform from official sources (verified)"))
    gt.add_argument("tool", nargs="?")
    gt.add_argument("--version")
    gt.add_argument("--remove", action="store_true")
    gt.add_argument("--list", action="store_true")
    gt.set_defaults(func=cmd_get)

    mr = sub.add_parser("mirror", help=T("uji mirror APT Indonesia dan pakai yang tercepat", "test Indonesian APT mirrors and use the fastest"))
    mr.add_argument("--apply", action="store_true", help=T("tulis ke sources APT (butuh root)", "write APT sources (root)"))
    mr.add_argument("--json", action="store_true", help=J)
    mr.set_defaults(func=cmd_mirror)

    lg = sub.add_parser("lang", help=T("bahasa: Bahasa Indonesia (id) atau English (en)", "language: Bahasa Indonesia (id) or English (en)"))
    lg.add_argument("value", nargs="?", choices=["id", "en"])
    lg.add_argument("--system", action="store_true", help=T("untuk seluruh sistem (butuh root)", "system-wide (root)"))
    lg.set_defaults(func=cmd_lang)

    w = sub.add_parser("welcome", help=T("layar sambutan Fluxa OS", "Fluxa OS welcome screen"))
    w.add_argument("--live", action="store_true", help=T("tawarkan instalasi (sesi live)", "offer installation (live session)"))
    w.set_defaults(func=cmd_welcome)

    # Opsi installer (--dry-run, --force, ...) diteruskan apa adanya ke flux-install; lihat main().
    i2 = sub.add_parser("install", help=T("pasang Fluxa OS ke disk (dari sesi live), sama dengan flux-install",
                                          "install Fluxa OS to disk (from the live session), same as flux-install"),
                        add_help=False)
    i2.add_argument("rest", nargs=argparse.REMAINDER)
    i2.set_defaults(func=cmd_install)

    u = sub.add_parser("update", help=T("update sistem (apt)", "update the system (apt)"))
    u.add_argument("--dry-run", action="store_true", help=T("hanya tampilkan perintah", "only show the commands"))
    u.set_defaults(func=cmd_update)
    return p


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    # `flux install ...` meneruskan SEMUA argumen ke installer (argparse REMAINDER menolak opsi di depan).
    if argv and argv[0] == "install":
        from . import installer
        return installer.main(argv[1:])
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        # `flux` tanpa argumen = kartu kesehatan (ciri khas Fluxa OS). Bantuan: flux --help
        args = parser.parse_args(["status"])
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print()
        return 130
    except BrokenPipeError:            # mis. `flux doctor | head`
        try:
            sys.stdout = open(os.devnull, "w")
        except OSError:
            pass
        return 0
