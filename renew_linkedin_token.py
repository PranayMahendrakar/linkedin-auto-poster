"""
Renew the LinkedIn access token and save it to the GitHub Actions secret.

1. Opens LinkedIn sign-in in a browser window of its own.
2. Catches the redirect on http://localhost:8080/callback.
3. Exchanges the code for an access token (once).
4. Checks the token against LinkedIn's /v2/userinfo.
5. Saves it to the LINKEDIN_ACCESS_TOKEN secret with the GitHub CLI.

The token is never printed or written to disk.

Usage:
    python renew_linkedin_token.py             # renew and save to GitHub
    python renew_linkedin_token.py --no-save   # renew and test only
    python renew_linkedin_token.py --install   # Windows: check daily, renew by itself
    python renew_linkedin_token.py --remind    # what that daily check runs

The client secret is asked for once (hidden). After a renewal that worked it
is kept in Windows Credential Manager, so later renewals only need a click on
LinkedIn. The LINKEDIN_CLIENT_SECRET environment variable overrides it.

--remind does nothing until the token is within REMIND_DAYS of expiring. Then
it renews by itself, in a window nobody sees. That works because sign-ins
happen in a browser profile of its own (BROWSER_PROFILE), which stays signed in
to LinkedIn. Only if that fails does it show a Yes/No popup; Yes opens LinkedIn
to sign in. No means it tries again the next day.
(LinkedIn gives refresh tokens, which need no browser, only to approved
marketing partners.)
Needs Python 3.8+ (standard library only) and `gh` signed in.
"""

import argparse
import getpass
import html
import json
import os
import secrets
import subprocess
import sys
import time
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen


# ============ CONFIGURATION ============
CLIENT_ID = "86ud75byr8690x"
REDIRECT_URI = "http://localhost:8080/callback"   # must match the app's Auth settings
SCOPES = "openid profile email w_member_social"
REPO = "PranayMahendrakar/linkedin-auto-poster"
SECRET_NAME = "LINKEDIN_ACCESS_TOKEN"

AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
USERINFO_URL = "https://api.linkedin.com/v2/userinfo"
SIGN_IN_TIMEOUT = 300  # seconds to wait for you to approve in the browser
QUIET_TIMEOUT = 60     # the same, when LinkedIn should not need to ask

TOKEN_DAYS = 60        # how long LinkedIn tokens last
REMIND_DAYS = 7        # start renewing this many days before expiry
# A browser profile used for nothing else, so it stays signed in to LinkedIn
# whatever happens in the everyday browser. Outside the repo: it holds cookies.
BROWSER_PROFILE = os.path.join(os.path.expanduser("~"), ".linkedin-auto-poster", "browser")
TASK_NAME = "LinkedIn token renewal"
CRED_TARGET = "linkedin-auto-poster/client-secret"

popups = False         # True under --remind, which has no console to print to
quiet = False          # True while renewing without asking, so failures stay silent


def fail(message):
    print(f"\nERROR: {message}")
    if popups and not quiet:
        popup(f"The LinkedIn token was not renewed:\n\n{message}\n\nI'll ask again tomorrow.", error=True)
    sys.exit(1)


# ============ WINDOWS: POPUP AND SAVED SECRET ============
def popup(message, ask=False, error=False):
    """Show a message box on top of other windows. With ask=True, True means Yes."""
    import ctypes
    flags = 0x4 | 0x20 if ask else (0x10 if error else 0x40)   # Yes/No + "?" | "x" | "i"
    flags |= 0x10000 | 0x40000                                 # foreground, topmost
    return ctypes.windll.user32.MessageBoxW(None, message, "LinkedIn Auto-Poster", flags) == 6


def _credential_api():
    import ctypes
    from ctypes import wintypes

    class Credential(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_char)), ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
        ]

    api = ctypes.WinDLL("advapi32", use_last_error=True)
    api.CredWriteW.argtypes = [ctypes.POINTER(Credential), wintypes.DWORD]
    api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                              ctypes.POINTER(ctypes.POINTER(Credential))]
    api.CredFree.argtypes = [ctypes.c_void_p]
    return ctypes, api, Credential


def load_client_secret():
    """The secret kept in Windows Credential Manager, or "" if there is none."""
    if os.name != "nt":
        return ""
    ctypes, api, Credential = _credential_api()
    found = ctypes.POINTER(Credential)()
    if not api.CredReadW(CRED_TARGET, 1, 0, ctypes.byref(found)):
        return ""
    try:
        cred = found.contents
        return ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize).decode("utf-8")
    finally:
        api.CredFree(found)


def store_client_secret(value):
    if os.name != "nt":
        return False
    ctypes, api, Credential = _credential_api()
    data = value.encode("utf-8")
    blob = ctypes.create_string_buffer(data, len(data))
    cred = Credential(Type=1, TargetName=CRED_TARGET, UserName=CLIENT_ID,
                      CredentialBlobSize=len(data), Persist=2,   # this PC, this Windows user
                      CredentialBlob=ctypes.cast(blob, ctypes.POINTER(ctypes.c_char)))
    return bool(api.CredWriteW(ctypes.byref(cred), 0))


# ============ STEP 1-2: SIGN IN ============
class CallbackServer(HTTPServer):
    allow_reuse_address = False  # on Windows, True would let two programs share the port


def find_browser():
    for base in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        for exe in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
            path = os.path.join(os.environ.get(base, ""), exe)
            if os.path.isfile(path):
                return path
    return None


def open_browser(url):
    """Open the sign-in in the renewal's own browser profile. Returns its process, if any."""
    exe = find_browser() if os.name == "nt" else None
    if not exe:
        webbrowser.open(url)
        return None
    # Out of sight when nobody needs to do anything.
    place = ["--window-position=-32000,-32000"] if quiet else ["--window-position=200,80", "--window-size=900,850"]
    return subprocess.Popen([exe, f"--user-data-dir={BROWSER_PROFILE}", "--no-first-run",
                             "--no-default-browser-check", *place, f"--app={url}"])


def close_browser(process):
    """Close it the normal way, so it saves its cookies."""
    if process is None or process.poll() is not None:
        return
    subprocess.run(["taskkill", "/PID", str(process.pid)], capture_output=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.terminate()


def get_auth_code(state):
    redirect = urlparse(REDIRECT_URI)
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            if url.path != redirect.path:
                self.send_response(404)
                self.end_headers()
                return
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            if query.get("state") != state:
                result["error"] = "the sign-in response didn't match this run (state mismatch)"
            elif "error" in query:
                result["error"] = f"{query['error']}: {query.get('error_description', '')}"
            elif "code" in query:
                result["code"] = query["code"]
            else:
                result["error"] = "LinkedIn redirected back without a code"

            if "code" in result:
                body = ("<h2>Signed in.</h2><p>LinkedIn posting is renewed. You can close this tab.</p>"
                        "<script>window.close()</script>")
            else:
                body = f"<h2>Sign-in failed</h2><p>{html.escape(result['error'])}</p>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

        def log_message(self, *args):
            pass

    try:
        server = CallbackServer(("127.0.0.1", redirect.port), Handler)
    except OSError:
        fail(f"port {redirect.port} is already in use. Close whatever is using it and try again.")
    server.timeout = 1

    auth_url = AUTH_URL + "?" + urlencode({
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "state": state,
        "scope": SCOPES,
    })
    print("Opening LinkedIn sign-in...")
    if not quiet:
        print("Sign in with 'Keep me logged in' ticked, so the next renewals need no clicks.")
        print(f"If no window opens, paste this into your browser:\n{auth_url}\n")
    browser = open_browser(auth_url)

    timeout = QUIET_TIMEOUT if quiet else SIGN_IN_TIMEOUT
    deadline = time.monotonic() + timeout
    try:
        while not result and time.monotonic() < deadline:
            server.handle_request()
        time.sleep(1)      # let the "Signed in" page load before closing
    finally:
        server.server_close()
        close_browser(browser)

    if not result:
        fail(f"no sign-in received within {timeout} seconds.")
    if "error" in result:
        fail(f"LinkedIn sign-in failed: {result['error']}")
    return result["code"]


# ============ STEP 3-4: TOKEN ============
def fetch_json(request):
    try:
        with urlopen(request, timeout=30) as response:
            return response.status, json.load(response)
    except HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, {}
    except URLError as e:
        fail(f"couldn't reach {request.full_url}: {e.reason}")


def exchange_code(code, client_secret):
    data = urlencode({
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": REDIRECT_URI,
        "client_id": CLIENT_ID,
        "client_secret": client_secret,
    }).encode()
    request = Request(TOKEN_URL, data=data,
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
    status, body = fetch_json(request)
    if status != 200 or "access_token" not in body:
        detail = body.get("error_description") or body.get("error") or f"HTTP {status}"
        fail(f"LinkedIn didn't issue a token: {detail}\n"
             "If the app's client secret changed, run this script with --new-secret.")
    return body


def check_token(token):
    request = Request(USERINFO_URL, headers={"Authorization": f"Bearer {token}"})
    status, body = fetch_json(request)
    if status != 200:
        fail(f"LinkedIn rejected the new token (HTTP {status}). Not saving it.")
    return body


# ============ STEP 5: GITHUB ============
def gh(*args, input_text=None):
    try:
        return subprocess.run(["gh", *args], input=input_text, text=True,
                              capture_output=True, check=True,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
    except FileNotFoundError:
        fail("GitHub CLI (gh) not found. Install it from https://cli.github.com and run `gh auth login`.")
    except subprocess.CalledProcessError as e:
        fail(f"`gh {args[0]} {args[1]}` failed: {e.stderr.strip()}")


def save_secret(token):
    # Value goes in on stdin so it never shows up in the process list.
    gh("secret", "set", SECRET_NAME, "-R", REPO, input_text=token)
    return gh("api", f"repos/{REPO}/actions/secrets/{SECRET_NAME}", "--jq", ".updated_at")


def days_left(now=None):
    """Whole days until the token saved in GitHub expires (negative once it has)."""
    updated = gh("api", f"repos/{REPO}/actions/secrets/{SECRET_NAME}", "--jq", ".updated_at")
    saved = datetime.strptime(updated, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return (saved + timedelta(days=TOKEN_DAYS) - (now or datetime.now(timezone.utc))).days


# ============ DAILY REMINDER (WINDOWS) ============
def install_reminder():
    """Register a daily Scheduled Task that runs this script with --remind."""
    if os.name != "nt":
        fail("--install is for Windows.")
    python = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")   # no console window
    script = os.path.abspath(__file__)
    command = f"""
$ErrorActionPreference = 'Stop'
$action = New-ScheduledTaskAction -Execute '{python}' -Argument '"{script}" --remind' -WorkingDirectory '{os.path.dirname(script)}'
$trigger = New-ScheduledTaskTrigger -Daily -At '10:00'
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 20)
Register-ScheduledTask -TaskName '{TASK_NAME}' -Action $action -Trigger $trigger -Settings $settings -Description 'Asks to renew the LinkedIn token for linkedin-auto-poster before it expires.' -Force | Out-Null
"""
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                          capture_output=True, text=True)
    if done.returncode:
        fail(f"couldn't create the scheduled task: {done.stderr.strip()}")
    print(f'Installed "{TASK_NAME}": checks daily at 10:00 and asks from {REMIND_DAYS} days before expiry.')


def renew_quietly():
    """Renew with nobody clicking anything. True if it worked.

    While the old token is still valid and the browser profile is signed in to
    LinkedIn, LinkedIn skips its approval page and sends the browser straight
    back here.
    """
    global quiet
    quiet = True
    try:
        renew()
        return True
    except (SystemExit, Exception) as e:
        print(f"Quiet renewal didn't work ({type(e).__name__}); asking instead.")
        return False
    finally:
        quiet = False


def remind():
    left = days_left()
    if left > REMIND_DAYS:
        return
    if left >= 0 and renew_quietly():
        return
    when = f"expires in {left} day(s)" if left >= 0 else "has expired, so nothing is being posted"
    if popup(f"Your LinkedIn token {when}.\n\nRenew it now? A LinkedIn window will "
             "open; sign in, and click Allow if it asks.", ask=True):
        name, expires = renew()
        popup(f"Done. LinkedIn posting is good until {expires:%d %B %Y}.\nSigned in as {name}.")


# ============ MAIN ============
def renew(save=True, ask_secret=False):
    typed = False
    client_secret = ""
    if not ask_secret:
        client_secret = os.environ.get("LINKEDIN_CLIENT_SECRET", "").strip() or load_client_secret()
    if not client_secret:
        if popups:
            fail(f"the client secret isn't saved on this PC yet. Run this once:\npython {os.path.abspath(__file__)}")
        client_secret = getpass.getpass("LinkedIn app client secret (typing is hidden): ").strip()
        typed = True
    if not client_secret:
        fail("no client secret given.")

    code = get_auth_code(secrets.token_urlsafe(24))
    print("[1/3] Sign-in approved. Exchanging code for a token...")

    token_info = exchange_code(code, client_secret)
    token = token_info["access_token"].strip()
    expires = datetime.now() + timedelta(seconds=int(token_info.get("expires_in", 0)))

    user = check_token(token)
    name = user.get("name", user.get("sub", "unknown"))
    print(f"[2/3] Token works. Signed in as {name}.")
    print(f"      Scopes: {token_info.get('scope', '?')}")
    print(f"      Expires: {expires:%Y-%m-%d} (renew a few days before)")
    if typed and store_client_secret(client_secret):
        print("      Client secret kept in Windows Credential Manager; you won't be asked again.")

    if not save:
        print("[3/3] --no-save given. GitHub secret NOT updated.")
        return name, expires

    updated_at = save_secret(token)
    print(f"[3/3] Saved to {SECRET_NAME} in {REPO} (updated {updated_at}).")
    print("\nDone. The next workflow run will use the new token.")
    return name, expires


def main():
    global popups
    parser = argparse.ArgumentParser(description="Renew the LinkedIn token for the auto-poster.")
    parser.add_argument("--no-save", action="store_true",
                        help="get and test a token, but don't update the GitHub secret")
    parser.add_argument("--new-secret", action="store_true",
                        help="ask for the client secret again instead of using the saved one")
    parser.add_argument("--install", action="store_true",
                        help="Windows: check daily and ask to renew before the token expires")
    parser.add_argument("--remind", action="store_true",
                        help="ask with a popup, only if the token is about to expire")
    args = parser.parse_args()

    if args.install:
        install_reminder()
        return
    if args.remind:
        popups = True
        remind()
        return

    print("=" * 55)
    print("LinkedIn token renewal")
    print("=" * 55)
    renew(save=not args.no_save, ask_secret=args.new_secret)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        fail("cancelled.")
    except Exception as e:
        if not popups:
            raise
        fail(f"{type(e).__name__}: {e}")   # no console under --remind, so say it
