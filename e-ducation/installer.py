#!/usr/bin/env python3
"""Cross-platform installer for e-Ducation (Linux, macOS, Windows, Android/Termux). Standard library only.

    python installer.py                  ask a few questions, install, offer to start
    python installer.py --yes --admin-email me@x.com --admin-name "My Name" --admin-password '...'
Options: --mode sandbox|manual|gateway  --port N  --public  --service  --no-start  --no-pip (use packages already installed)
"""
import argparse
import getpass
import os
import platform
import secrets
import shutil
import subprocess
import sys
import textwrap

ROOT = os.path.dirname(os.path.abspath(__file__))
WIN = os.name == "nt"
TERMUX = "com.termux" in os.environ.get("PREFIX", "") or os.path.isdir("/data/data/com.termux")
MAC = platform.system() == "Darwin"
VENV = os.path.join(ROOT, ".venv")
PY = os.path.join(VENV, "Scripts" if WIN else "bin", "python.exe" if WIN else "python")


def say(msg=""):
    print(msg, flush=True)


def ask(question, default="", secret=False, yes=False):
    if yes:
        return default
    prompt = f"{question}" + (f" [{default}]" if default else "") + ": "
    try:
        value = (getpass.getpass(prompt) if secret else input(prompt)).strip()
    except EOFError:
        return default
    return value or default


def run(cmd, **kw):
    return subprocess.run(cmd, cwd=ROOT, **kw)


def check_python():
    if sys.version_info < (3, 9):
        sys.exit("Python 3.9 or newer is needed. Install it, then run this again.")


def make_venv(no_pip):
    if not os.path.exists(PY):
        say("Creating a private Python environment (.venv) ...")
        args = [sys.executable, "-m", "venv", VENV] + (["--system-site-packages"] if no_pip else [])
        if run(args).returncode:
            sys.exit("Could not create the environment. On Debian or Ubuntu run: sudo apt install python3-venv")
    if no_pip:
        say("Skipping package installation (--no-pip). The packages must already be installed.")
        return
    say("Installing packages (needs internet, about a minute) ...")
    run([PY, "-m", "pip", "install", "--quiet", "--upgrade", "pip"])
    if run([PY, "-m", "pip", "install", "--quiet", "-r", "requirements.txt"]).returncode:
        sys.exit("Package installation failed. Check your internet connection and run this again.")


def write_env(opts, yes):
    path = os.path.join(ROOT, ".env")
    if os.path.exists(path):
        say("Keeping your existing settings (.env).")
        return
    mode = opts.mode or ask("How will people pay? sandbox (test, nothing is charged), manual (confirm payments by hand) or gateway", "sandbox", yes=yes)
    if mode not in ("sandbox", "manual", "gateway"):
        sys.exit("Choose sandbox, manual or gateway.")
    host = "0.0.0.0" if opts.public else "127.0.0.1"
    lines = ["# Written by installer.py. Edit freely; see README.md for every setting.",
             f"PAYMENTS_MODE={mode}", f"HOST={host}", f"PORT={opts.port}", "COOKIE_SECURE=0", "STAFF_2FA=1",
             "TIMEZONE=Africa/Maputo", "DEFAULT_COUNTRY_CODE=258", f"TURN_SECRET={secrets.token_hex(24)}",
             "# Real HTTPS in front (Caddy) -> set COOKIE_SECURE=1 and PUBLIC_URL=https://your.domain",
             "# GATEWAY_URL=\n# GATEWAY_KEY=\n# GATEWAY_WEBHOOK_SECRET=\n# MPESA_BASE_URL=\n# MPESA_API_KEY=\n# MPESA_PUBLIC_KEY=\n# MPESA_SERVICE_PROVIDER_CODE=\n# SCHOOL_TIERS=Small:100:150000,Medium:300:350000\n# BACKUP_HOURS=24\n# SMTP_HOST=\n# SMS_WEBHOOK_URL="]
    if mode == "sandbox":
        lines.append("# Sandbox confirms every payment instantly. Never use it on a public server.")
    open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    say(f"Settings saved to .env (mode: {mode}).")


def create_admin(opts, yes):
    email = opts.admin_email or ask("Email for the first Board account (staff console)", "", yes=yes)
    if not email:
        say("Skipped the Board account. Create one later: python manage.py create-staff EMAIL NAME board")
        return
    name = opts.admin_name or ask("Your name", "Board", yes=yes)
    password = opts.admin_password or os.getenv("EDU_ADMIN_PASSWORD") or ""
    while len(password) < 10:
        if yes:
            sys.exit("--admin-password with at least 10 characters is required with --yes.")
        password = ask("Password (at least 10 characters)", secret=True)
        if len(password) >= 10 and password != ask("Repeat password", secret=True):
            say("They did not match."); password = ""
    env = {**os.environ, "EDU_ADMIN_PASSWORD": password}
    r = run([PY, "manage.py", "create-staff", email, name, "board"], env=env)
    if r.returncode:
        say("The Board account was not created (it may already exist).")


def write_launchers():
    if WIN:
        open(os.path.join(ROOT, "start.bat"), "w").write('@echo off\r\ncd /d "%~dp0"\r\n".venv\\Scripts\\python.exe" serve.py\r\npause\r\n')
    else:
        path = os.path.join(ROOT, "start.sh")
        extra = "command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock\n" if TERMUX else ""
        open(path, "w").write(f'#!/bin/sh\ncd "$(dirname "$0")"\n{extra}exec .venv/bin/python serve.py\n')
        os.chmod(path, 0o755)


def install_service():
    """Start automatically: systemd (Linux), launchd (macOS), Task Scheduler (Windows), Termux:Boot (Android)."""
    if WIN:
        cmd = f'"{os.path.join(ROOT, "start.bat")}"'
        r = run(["schtasks", "/create", "/f", "/sc", "onlogon", "/tn", "e-Ducation", "/tr", cmd])
        say("Will start when you sign in to Windows." if r.returncode == 0 else "Could not create the scheduled task. Run this as administrator or start with start.bat.")
    elif TERMUX:
        boot = os.path.expanduser("~/.termux/boot")
        os.makedirs(boot, exist_ok=True)
        path = os.path.join(boot, "e-ducation.sh")
        open(path, "w").write(f"#!/data/data/com.termux/files/usr/bin/sh\ntermux-wake-lock\ncd '{ROOT}' && nohup ./start.sh >> data/server.log 2>&1 &\n")
        os.chmod(path, 0o755)
        say("Installed a Termux:Boot script. Install the Termux:Boot app from F-Droid and open it once so Android allows it.")
    elif MAC:
        plist = os.path.expanduser("~/Library/LaunchAgents/org.e-ducation.plist")
        os.makedirs(os.path.dirname(plist), exist_ok=True)
        open(plist, "w").write(
            '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            f'<plist version="1.0"><dict><key>Label</key><string>org.e-ducation</string><key>WorkingDirectory</key><string>{ROOT}</string>'
            f'<key>ProgramArguments</key><array><string>{PY}</string><string>serve.py</string></array>'
            '<key>RunAtLoad</key><true/><key>KeepAlive</key><true/></dict></plist>\n')
        run(["launchctl", "load", plist])
        say("Will start at login and restart if it stops.")
    else:
        user = os.environ.get("SUDO_USER") or getpass.getuser()
        unit = textwrap.dedent(f"""\
            [Unit]
            Description=e-Ducation
            After=network-online.target

            [Service]
            User={user}
            WorkingDirectory={ROOT}
            ExecStart={PY} serve.py
            Restart=always
            RestartSec=3

            [Install]
            WantedBy=multi-user.target
            """)
        if os.geteuid() == 0:
            open("/etc/systemd/system/e-ducation.service", "w").write(unit)
            run(["systemctl", "daemon-reload"]); run(["systemctl", "enable", "--now", "e-ducation"])
            say("Installed as a system service: it starts on boot. Logs: journalctl -u e-ducation -f")
        else:
            d = os.path.expanduser("~/.config/systemd/user")
            os.makedirs(d, exist_ok=True)
            open(os.path.join(d, "e-ducation.service"), "w").write(unit.replace("User=" + user + "\n", "").replace("multi-user.target", "default.target"))
            run(["systemctl", "--user", "daemon-reload"]); run(["systemctl", "--user", "enable", "--now", "e-ducation"])
            say("Installed as a user service. To keep it running after you log out: sudo loginctl enable-linger " + user)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--yes", action="store_true", help="never ask; use the options and defaults")
    ap.add_argument("--mode"); ap.add_argument("--port", type=int, default=8080); ap.add_argument("--public", action="store_true", help="listen on the network, not only this device")
    ap.add_argument("--admin-email"); ap.add_argument("--admin-name"); ap.add_argument("--admin-password")
    ap.add_argument("--service", action="store_true", help="start automatically at boot or login")
    ap.add_argument("--no-start", action="store_true"); ap.add_argument("--no-pip", action="store_true")
    opts = ap.parse_args()
    check_python()
    say(f"e-Ducation installer ({'Android (Termux)' if TERMUX else platform.system()})\n")
    make_venv(opts.no_pip)
    write_env(opts, opts.yes)
    run([PY, "-c", "from app import create_app; create_app({'RUN_JOBS': False})"])   # creates the database
    create_admin(opts, opts.yes)
    write_launchers()
    if opts.service or (not opts.yes and ask("Start automatically at boot or login? (y/n)", "n").lower().startswith("y")):
        install_service()
    say("\nInstalled.\n  Start:  " + ("start.bat" if WIN else "./start.sh") + f"\n  Open:   http://localhost:{opts.port}   (staff console: /staff)\n"
        "  Note:   cameras and microphones work on localhost or over HTTPS. For other devices on your network, put Caddy in front (see README, Deploy).")
    if not opts.no_start and not opts.service and (opts.yes or ask("Start the server now? (y/n)", "y").lower().startswith("y")):
        os.execv(PY, [PY, "serve.py"]) if not WIN else sys.exit(run([PY, "serve.py"]).returncode)


if __name__ == "__main__":
    main()
