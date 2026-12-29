"""Local HTTPS development server for Android browser-camera testing.

Serves the FindTrack AI Flask app over HTTPS with an ad-hoc self-signed
certificate so phones on the same Wi-Fi can grant camera permission.

Usage (inside the activated venv):
    pip install pyopenssl          # enables Werkzeug's adhoc SSL context
    python scripts/run_https_dev.py
Then open https://<THIS-PC-IP>:5000/monitoring/mobile on the phone and accept
the certificate warning. Development use only - do not expose to the internet.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app  # noqa: E402


def get_local_ip():
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    try:
        import OpenSSL  # noqa: F401 - Werkzeug needs pyopenssl for "adhoc"
    except ImportError:
        print("[!] pyopenssl is required for the ad-hoc HTTPS certificate:")
        print("    pip install pyopenssl")
        return 1
    ip = get_local_ip()
    os.environ["FINDTRACK_HTTPS"] = "1"     # Secure session cookies
    print("=" * 60)
    print("FindTrack AI HTTPS development server")
    print(f"  Open on the phone:  https://{ip}:5000/monitoring/mobile")
    print("  The self-signed certificate raises a browser warning;")
    print("  choose 'Advanced -> Proceed' on the phone. Dev use only!")
    print("=" * 60)
    app.run(host="0.0.0.0", port=5000, threaded=True, ssl_context="adhoc")
    return 0


if __name__ == "__main__":
    sys.exit(main())
