"""Refresh the daily Kite access token with one command.

    python -m agent.auth refresh      # log in, store the new token, restart the recorder
    python -m agent.auth check        # is the stored token still good

A Kite access token is valid for one trading day. Everything around that can be
automated; the login in the middle cannot, and should not be. Automating it
would mean keeping your Zerodha password and second factor in a file on this
machine, which hands your brokerage account to anything that can read it, and
Zerodha's terms do not allow it either. So the browser does the login, and this
does the rest: builds the URL, catches the redirect, exchanges the request
token, writes the result and restarts the recorder.

The token is never printed or logged. It goes from the exchange straight into
.env, which is written with owner-only permissions.
"""

import http.server
import os
import socket
import sys
import threading
import urllib.parse
import webbrowser
from pathlib import Path

from . import ENV_FILE

REDIRECT_PORT = int(os.getenv("KITE_REDIRECT_PORT") or 5001)
REDIRECT_PATH = os.getenv("KITE_REDIRECT_PATH") or "/api/kite-callback"
TOKEN_KEY = "ZERODHA_ACCESS_TOKEN"
WAIT_SECONDS = 180

PAGE = b"""<html><body style="font-family:-apple-system;padding:60px;text-align:center">
<h2>Token captured</h2><p>You can close this tab and go back to the terminal.</p>
</body></html>"""


def _credentials():
    """Key and secret, with placeholder values treated as absent."""
    from data_fetcher import credential

    return (credential("ZERODHA_API_KEY", "KITE_API_KEY"),
            credential("ZERODHA_API_SECRET", "KITE_API_SECRET"))


def write_token(token, env_file=None):
    """Replace the access token in .env, leaving every other line alone.

    Written to a temporary file and renamed, so an interruption cannot leave a
    half-written .env that locks you out of your own credentials.
    """
    env_file = Path(env_file or ENV_FILE)
    lines = env_file.read_text().splitlines() if env_file.exists() else []

    replaced = False
    for index, line in enumerate(lines):
        if line.strip().startswith(f"{TOKEN_KEY}="):
            lines[index] = f"{TOKEN_KEY}={token}"
            replaced = True
            break
    if not replaced:
        lines.append(f"{TOKEN_KEY}={token}")

    temporary = env_file.with_suffix(".env.tmp")
    temporary.write_text("\n".join(lines) + "\n")
    os.chmod(temporary, 0o600)        # Credentials: readable by you and nobody else.
    temporary.replace(env_file)
    os.environ[TOKEN_KEY] = token
    return env_file


def _catch_redirect(port, path, timeout=WAIT_SECONDS):
    """Serve exactly long enough to catch one redirect, then stop.

    Returns the request token, or None if the port is taken or nothing arrives.
    """
    caught = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            token = urllib.parse.parse_qs(parsed.query).get("request_token", [None])[0]
            if token:
                caught["token"] = token
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(PAGE if token else b"<html><body>No request_token here.</body></html>")

        def log_message(self, *arguments):
            pass          # The default handler logs the full URL, token included.

    try:
        server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        return None       # Port busy, most likely the Flask app. Caller falls back.

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    waited = 0.0
    while waited < timeout and "token" not in caught:
        threading.Event().wait(0.5)
        waited += 0.5
    server.shutdown()
    server.server_close()
    return caught.get("token")


def _request_token_by_hand():
    """Fallback when the redirect cannot be caught: paste the URL you landed on."""
    print("\nPaste the URL your browser ended up at (or just the request_token):")
    try:
        raw = input("> ").strip()
    except (EOFError, KeyboardInterrupt):
        return None
    if not raw:
        return None
    if "request_token" in raw:
        query = urllib.parse.urlparse(raw).query
        return urllib.parse.parse_qs(query).get("request_token", [None])[0]
    return raw


def refresh(open_browser=True):
    from kiteconnect import KiteConnect

    key, secret = _credentials()
    if not key or not secret:
        print(f"ZERODHA_API_KEY and ZERODHA_API_SECRET must both be in {ENV_FILE}.")
        print("The secret is needed to exchange the request token; it is not the access token.")
        return False

    client = KiteConnect(api_key=key)
    url = client.login_url()
    print(f"Opening the Kite login. Redirect expected at "
          f"http://127.0.0.1:{REDIRECT_PORT}{REDIRECT_PATH}")
    print(f"If the browser does not open, go to:\n  {url}\n")
    if open_browser:
        webbrowser.open(url)

    print(f"Waiting up to {WAIT_SECONDS}s for the redirect...")
    request_token = _catch_redirect(REDIRECT_PORT, REDIRECT_PATH)
    if not request_token:
        print(f"Nothing caught on port {REDIRECT_PORT} "
              f"(it may be in use, or the redirect goes elsewhere).")
        request_token = _request_token_by_hand()
    if not request_token:
        print("No request token, so nothing was changed.")
        return False

    try:
        session = client.generate_session(request_token, api_secret=secret)
    except Exception as error:
        print(f"Exchange failed: {error}")
        print("A request token is single-use and expires within minutes. Try again.")
        return False

    write_token(session["access_token"])
    print(f"Stored a new access token in {ENV_FILE} (not shown here).")
    print(f"Logged in as {session.get('user_id', 'unknown')}.")
    restart_recorder()
    return True


def restart_recorder():
    """Bounce the daemon so it picks up the new token.

    It reads .env once at import, so a long-running recorder keeps using the
    expired token until it restarts. Automating the refresh without this would
    leave the one thing it is for still broken.
    """
    import subprocess
    label = "com.fotrade.recorder"
    result = subprocess.run(
        ["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{label}"],
        capture_output=True, text=True)
    if result.returncode == 0:
        print("Recorder restarted with the new token.")
    else:
        print("Recorder not restarted (it may not be installed). "
              "Run: python -m agent.schedule install")


def check():
    """Whether the stored token still works. Exit code 0 if it does."""
    from data_fetcher import credential

    key, _ = _credentials()
    token = credential(TOKEN_KEY, "KITE_ACCESS_TOKEN")
    if not key or not token:
        print("No credentials stored.")
        return False
    try:
        from kiteconnect import KiteConnect
        client = KiteConnect(api_key=key)
        client.set_access_token(token)
        profile = client.profile()
        print(f"Token is good, logged in as {profile.get('user_id', 'unknown')}.")
        return True
    except Exception as error:
        print(f"Token is not usable: {error}")
        return False


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "check"
    if command == "refresh":
        sys.exit(0 if refresh() else 1)
    elif command == "check":
        sys.exit(0 if check() else 1)
    else:
        print(__doc__)
        sys.exit(1)
