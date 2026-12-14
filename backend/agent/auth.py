"""Refresh the daily Kite access token with one command.

    python -m agent.auth refresh      # log in and store today's token
    python -m agent.auth refresh --force   # replace a token that still works
    python -m agent.auth check        # is the stored token still good

A Kite access token is valid for one trading day. Everything around that can be
automated; the login in the middle cannot, and should not be. Automating it
would mean keeping your Zerodha password and second factor in a file on this
machine, which hands your brokerage account to anything that can read it, and
Zerodha's terms do not allow it either. So the browser does the login, and this
does the rest: builds the URL, catches the redirect, exchanges the request
token and writes the result. A running recorder and desk notice the new file
for themselves, so nothing has to be restarted.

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
from datetime import date, datetime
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
    from credentials import credential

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


def _stored_token():
    """Today's token as the file has it now, ignoring anything cached."""
    import credentials

    credentials.forget()          # The .env may have changed under this process.
    return credentials.credential(TOKEN_KEY, "KITE_ACCESS_TOKEN")


def _token_works(token=None):
    """Does the stored token open a session? Returns (ok, user_id). Never prints.

    Quiet on purpose: refresh() uses this to decide whether there is anything
    to do, and a failure there is the normal case rather than news.
    """
    key, _ = _credentials()
    token = token or _stored_token()
    if not key or not token:
        return False, None
    try:
        from kiteconnect import KiteConnect
        client = KiteConnect(api_key=key)
        client.set_access_token(token)
        return True, client.profile().get("user_id", "unknown")
    except Exception:
        return False, None


def _await_stored_token(previous, timeout=WAIT_SECONDS):
    """Watch .env for a working token that someone else wrote.

    Kite redirects to port 5001 whoever started the login, so when the desk is
    running it is the desk that receives the request token and stores it --
    /api/kite-callback does the exchange and calls write_token. This process
    never sees the redirect at all and used to sit asking for a paste that was
    no longer needed, with no way to tell that the login had already worked.

    So when the port is busy, watch the file instead of giving up on it.
    """
    waited = 0.0
    while waited < timeout:
        threading.Event().wait(1.0)
        waited += 1.0
        current = _stored_token()
        if current and current != previous:
            ok, user = _token_works(current)
            if ok:
                return user
    return None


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


def refresh(open_browser=True, force=False):
    from kiteconnect import KiteConnect

    key, secret = _credentials()
    if not key or not secret:
        print(f"ZERODHA_API_KEY and ZERODHA_API_SECRET must both be in {ENV_FILE}.")
        print("The secret is needed to exchange the request token; it is not the access token.")
        return False

    # Ask whether there is anything to do before sending anyone to a login
    # page. The token lasts a trading day, so a second run on the same day has
    # nothing to get, and this used to open the browser and wait regardless --
    # which reads as though the first one had failed.
    previous = _stored_token()
    if not force:
        working, user = _token_works(previous)
        if working:
            print(f"The stored token already works, logged in as {user}.")
            print("Nothing to do. Use  ./fo auth refresh --force  to replace it anyway.")
            return True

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
              f"(it may be in use, most likely by the desk itself).")
        print("Watching the token file, in case the desk takes the redirect...")
        user = _await_stored_token(previous)
        if user:
            print(f"\nThe desk caught the redirect and stored the token. "
                  f"Logged in as {user}.")
            return True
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
    print("A running recorder and desk will pick it up by themselves.")
    return True


def restart_recorder():
    """Bounce the daemon. No longer needed after a refresh, and not called there.

    This used to run on every refresh, because the recorder read .env once at
    import and would otherwise keep using the expired token. That stopped being
    true: credential() re-reads the file whenever its mtime moves, and
    _kite_client() is rebuilt on every pass, so a running recorder picks up a
    new token within a minute on its own.

    Restarting it anyway is not free. It costs the chain snapshot in flight and
    drops the wake assertion for a moment, and a refresh during market hours is
    exactly when that data is least replaceable -- open interest, the book and
    the implied vol have no history endpoint behind them. Kept because it is
    worth having to hand when a recorder really is wedged.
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
              "Run: ./fo schedule install")


SECRET_KEYS = (TOKEN_KEY, "KITE_ACCESS_TOKEN", "ZERODHA_API_KEY", "KITE_API_KEY",
               "ZERODHA_API_SECRET", "KITE_API_SECRET")


def _shadowed_by_shell():
    """Names where the shell disagrees with .env, which the file now wins.

    Worth reporting even though it no longer breaks anything. credential()
    prefers the file, so the shell value is ignored, but anyone who exported a
    token on purpose should know it is not the one being used. Compares for
    equality only; no value is read out or printed.
    """
    try:
        from dotenv import dotenv_values
        in_file = dotenv_values(ENV_FILE)
    except Exception:
        return []
    shadowed = []
    for name in SECRET_KEYS:
        stored = (in_file.get(name) or "").strip()
        live = (os.getenv(name) or "").strip()
        if stored and live and stored != live:
            shadowed.append(name)
    return shadowed


def _explain_rejection(key, token):
    """Why Kite might be saying that, from facts that are local to this machine.

    Kite answers "Incorrect `api_key` or `access_token`" for an expired token,
    for a token issued to a different app, and for a request token pasted where
    an access token belongs. One message, three causes, so the message alone
    cannot tell anyone what to do. Nothing here prints a secret; it reports
    verdicts about them.
    """
    print()
    explained = False
    try:
        written = datetime.fromtimestamp(ENV_FILE.stat().st_mtime)
        print(f"  {ENV_FILE} last written {written:%Y-%m-%d %H:%M}")
        if written.date() < date.today():
            explained = True
            print("    That is before today. A Kite token lasts one trading day, so")
            print("    this one cannot work now however correct it looks. If you")
            print("    refreshed on another machine, the token is in that machine's")
            print("    .env and has not reached this one.")
    except OSError:
        print(f"  {ENV_FILE} could not be read.")

    shadowed = _shadowed_by_shell()
    if shadowed:
        print(f"  Your shell also sets, with a different value: {', '.join(shadowed)}")
        print("    The .env file wins, so this is not the cause, but the exported")
        print("    value is not the one in use. Clear it to avoid confusion:")
        for name in shadowed:
            print(f"      unset {name}")

    for label, value in (("api key", key), ("access token", token)):
        if not value.isalnum():
            explained = True
            print(f"  The stored {label} is not plain letters and digits.")
            print("    Usually a stray quote, space or newline in .env.")

    # Only when nothing above accounted for it. Listing every possible cause
    # under one that has already been identified is how a diagnostic stops
    # being read.
    if not explained:
        print("  If the file is today's and the shell is not overriding it, the")
        print("  remaining cause is a mismatch: the token was issued to a different")
        print("  app than ZERODHA_API_KEY names, or a request token was pasted in")
        print("  place of an access token. Both are fixed the same way:")
        print("      ./fo auth refresh")


def check():
    """Whether the stored token still works. Exit code 0 if it does."""
    from credentials import credential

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
        _explain_rejection(key, token)
        return False


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "check"
    if command == "refresh":
        sys.exit(0 if refresh(force="--force" in sys.argv) else 1)
    elif command == "check":
        sys.exit(0 if check() else 1)
    else:
        print(__doc__)
        sys.exit(1)
