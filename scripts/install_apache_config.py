"""
FindTrack AI - install the Apache configuration into XAMPP safely.

1. Verifies XAMPP exists (default C:\\xampp, override with --xampp PATH).
2. Ensures mod_proxy / mod_proxy_http are enabled in httpd.conf (adds them
   if commented out; backs up httpd.conf first).
3. Writes conf/extra/httpd-findtrack.conf from the project apache/ folder.
4. Adds the Include line to httpd.conf (only if not present).
5. Runs httpd.exe -t to validate the configuration and reports the result.

Nothing is silently ignored: every failure prints what to do manually.
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT_CONF = ROOT / "apache" / "httpd-findtrack.conf"


def patch_httpd_conf(httpd_conf: Path) -> list:
    actions = []
    backup = httpd_conf.with_suffix(".conf.findtrack-backup")
    if not backup.exists():
        shutil.copy2(httpd_conf, backup)
        actions.append(f"Backed up {httpd_conf.name} -> {backup.name}")

    text = httpd_conf.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    out = []
    needed_modules = {
        "proxy_module": "LoadModule proxy_module modules/mod_proxy.so",
        "proxy_http_module": "LoadModule proxy_http_module modules/mod_proxy_http.so",
        "headers_module": "LoadModule headers_module modules/mod_headers.so",
    }
    enabled = set()
    for line in lines:
        stripped = line.strip()
        match = re.match(r"(#?)\s*LoadModule\s+(\w+)_module\s+modules/(mod_\w+)\.so", stripped)
        if match:
            comment, name = match.group(1), match.group(2)
            if not comment:
                enabled.add(name)
    for name, load_line in needed_modules.items():
        if name not in enabled:
            out.append(load_line)
            actions.append(f"Enabled module {name} in httpd.conf")

    include_line = "Include conf/extra/httpd-findtrack.conf"
    has_include = any(
        l.strip() == include_line for l in lines
    )
    if not has_include:
        out.append(include_line)
        actions.append("Added Include conf/extra/httpd-findtrack.conf")

    if out:
        out.append("")
        out.append("# --- FindTrack AI additions (scripts/install_apache_config.py) ---")
        text_new = "\n".join(lines) + "\n\n" + "\n".join(out) + "\n"
        httpd_conf.write_text(text_new, encoding="utf-8")
    else:
        actions.append("httpd.conf already correct - no changes needed")
    return actions


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--xampp", default=r"C:\xampp", help="XAMPP installation folder")
    args = parser.parse_args()

    xampp = Path(args.xamlp)
    apache_dir = xampp / "apache"
    httpd_exe = apache_dir / "bin" / "httpd.exe"
    httpd_conf = apache_dir / "conf" / "httpd.conf"
    extra_dir = apache_dir / "conf" / "extra"

    if not httpd_exe.exists() or not httpd_conf.exists():
        print(f"APACHE_NOT_FOUND: expected {httpd_exe}")
        print("Install XAMPP (https://www.apachefriends.org) first, or pass the folder:")
        print("  python install_apache_config.py --xampp D:\\xampp")
        return 1
    if not PROJECT_CONF.exists():
        print(f"ERROR: project apache config missing: {PROJECT_CONF}", file=sys.stderr)
        return 1

    extra_dir.mkdir(parents=True, exist_ok=True)
    dest = extra_dir / "httpd-findtrack.conf"
    shutil.copy2(PROJECT_CONF, dest)
    print(f"WROTE {dest}")

    actions = patch_httpd_conf(httpd_conf)
    for action in actions:
        print(f"PATCHED {action}")

    # validate
    try:
        proc = subprocess.run(
            [str(httpd_exe), "-t"], capture_output=True, text=True, timeout=60,
            creationflags=0x08000000 if sys.platform == "win32" else 0,
        )
        output = (proc.stdout + proc.stderr).strip()
        if proc.returncode == 0 and "Syntax OK" in output:
            print("APACHE_CONFIG_OK: httpd -t reports Syntax OK")
            return 0
        # if the vhost fails, restore a copy of the backup and tell the user
        print("APACHE_CONFIG_ERROR:", output)
        print("Fix manually or restore the backup:", httpd_conf.with_suffix(".conf.findtrack-backup"))
        return 1
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"APACHE_TEST_FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
