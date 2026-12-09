"""The phone page: a small private web companion (off unless you switch it on).

It shows the session list and what needs you, and can open a session. It cannot type
into, delete, move or close anything. It listens on one private address only (your
Tailscale address), refuses everyone else, and asks for a passcode.
"""

import fcntl
import hashlib
import hmac
import html
import http.server
import ipaddress
import json
import os
import secrets
import signal
import subprocess
import threading
import time
import urllib.parse

from . import core
from .config import CFG

FILE = os.path.join(core.STATE, "phone.json")
TAILNET = [ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48")]
TRIES, LOCK_SECS, STAY, MAX_BODY = 5, 15 * 60, 12 * 3600, 4096
TRIES_ALL = 25                   # wrong guesses from every address together
CSS = """*{box-sizing:border-box}body{font:17px system-ui,sans-serif;margin:0;background:#14161c;
color:#e8e8ee}main{max-width:720px;margin:auto;padding:14px}a{color:#b99cff}nav{display:flex;gap:16px;
margin:8px 0 14px}.c{background:#1f222b;border-radius:12px;padding:12px 14px;margin:10px 0}
.t{font-weight:600;overflow-wrap:anywhere}.d{opacity:.7;font-size:15px;overflow-wrap:anywhere}
button,input{font:inherit;padding:12px 16px;border-radius:10px;border:0}button{background:#7c5cff;
color:#fff;min-height:46px}input{background:#2a2e39;color:#fff;width:100%;margin:6px 0}
.on{color:#56d364}.w{color:#e3b341}li{margin:6px 0}"""


def settings():
    try:
        with open(FILE) as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d):
    core._private_dir(core.STATE)
    core.atomic_write(FILE, json.dumps(d), 0o600)


def _hash(code, salt):
    return hashlib.scrypt(code.encode(), salt=salt, n=2 ** 15, r=8, p=1, maxmem=80_000_000).hex()


def set_passcode(code):
    """Returns a problem, or "" when saved. Saving signs every phone out."""
    if len(code) < 8:
        return "use at least 8 characters"
    if len(code) > 200:
        return "use at most 200 characters"
    salt = secrets.token_bytes(16)
    _save(dict(settings(), salt=salt.hex(), hash=_hash(code, salt)))
    return ""


def switch(on):
    _save(dict(settings(), on=bool(on)))


def private_address():
    """This computer's Tailscale address, or ""."""
    try:
        out = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True,
                             timeout=8).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out[0] if out and allowed(out[0], False) else ""


def allowed(ip, local):
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    return any(a in n for n in TAILNET if a.version == n.version) or (local and a.is_loopback)


class Site:
    """What the pages need, kept apart from the web server."""

    def __init__(self, local=False, opener=None):
        self.local, self.opener = local, opener or core.open_session
        self.lock, self.opening = threading.Lock(), threading.Lock()
        self.signed, self.wrong = {}, {}              # wrong: {address: times of wrong guesses}
        self.cache, self.opens = (0, None), []

    def sign_in(self, code, who=""):
        """(token or "", message). Each address has its own tries, and all of them together
        have a larger number, so guessing from many addresses is limited too."""
        with self.lock:                               # one guess at a time
            now = time.time()
            self.wrong = {k: v for k, v in ((k, [t for t in v if now - t < LOCK_SECS])
                                            for k, v in self.wrong.items()) if v}
            if len(self.wrong.get(who, [])) >= TRIES or \
                    sum(map(len, self.wrong.values())) >= TRIES_ALL:
                return "", "Too many wrong tries. Wait 15 minutes."
            s = settings()
            good = bool(s.get("hash")) and hmac.compare_digest(
                _hash(code, bytes.fromhex(s["salt"])), s["hash"])
            if not good:
                self.wrong.setdefault(who, []).append(now)
                return "", "That passcode isn't right."
            self.wrong.pop(who, None)
            t = secrets.token_urlsafe(32)
            self.signed = dict(sorted(((k, v) for k, v in self.signed.items() if v["end"] > now),
                                      key=lambda kv: kv[1]["end"])[-9:])
            self.signed[t] = {"end": now + STAY, "form": secrets.token_urlsafe(24),
                              "hash": s["hash"]}
            return t, ""

    def who(self, token):
        v = self.signed.get(token or "")
        s = settings()
        return v if v and v["end"] > time.time() and s.get("on") and v["hash"] == s.get("hash") \
            else None

    def data(self):
        with self.lock:
            if time.time() - self.cache[0] > 10:
                self.cache = (time.time(), core.all_sessions())
            return self.cache[1]

    def open(self, sid):
        s = next((x for x in self.data() if x["id"] == sid), None)
        if not s or not core.SESSION_ID.match(sid):
            return "That session wasn't found."
        with self.opening:
            now = time.time()
            self.opens = [t for t in self.opens if now - t < 60]
            if len(self.opens) >= 5:
                return "That's 5 in a minute. Wait a little."
            if sid in core.live_sessions():
                return "It is already open."
            self.opens.append(now)
            try:
                ok, msg = self.opener(s)
            except Exception as e:
                ok, msg = False, str(e)[:120]
            self.cache = (0, None)
            time.sleep(1.5)                           # so a double tap sees it open
        return ("Opening: " if ok else "Couldn't open: ") + s["title"][:60] + (
            ". Look in the Claude app in a few seconds." if ok else " (" + msg + ")")


def page(body):
    return ("<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport "
            f"content='width=device-width,initial-scale=1'><title>Musterpoint</title><style>{CSS}"
            f"</style><main>{body}</main></html>")


E = lambda t: html.escape(str(t), quote=True)


def sign_in_page(msg=""):
    return page(f"<h2>Musterpoint</h2><p class=w>{E(msg)}</p><form method=post action=/in>"
                "<input type=password name=code placeholder=Passcode autocomplete=current-password "
                "autofocus><button>Sign in</button></form>")


def list_page(site, me, view, q, msg):
    st, live = core.load_state(), core.live_sessions()
    out = ["<h2>Musterpoint</h2><nav><a href='/'>Sessions</a><a href='/?v=needs'>Needs you</a>"
           f"<form method=post action=/out><input type=hidden name=f value='{E(me['form'])}'>"
           "<button>Sign out</button></form></nav>"]
    if msg:
        out.append(f"<div class='c w'>{E(msg)}</div>")
    if view != "needs":
        out.append(f"<form><input name=q value='{E(q)}' placeholder='Find a session'></form>")
    rows = [s for s in site.data() if not s["archived"] and (not core.is_small(s) or s["id"] in live)]
    rows.sort(key=lambda s: (s["id"] not in live, -s["mtime"]))
    n = 0
    for s in rows:
        rec, _ = core.cached_summary(s)
        about = (rec or {}).get("summary", {}).get("about", "")
        wait = core.waiting_items(s, st)
        lv = live.get(s["id"])
        asking = lv and lv["status"] == "waiting"
        if view == "needs" and not (wait or asking):
            continue
        if q and q.lower() not in (s["title"] + " " + about).lower():
            continue
        n += 1
        if n > 60:
            out.append("<p class=d>Only the first 60 are shown. Use Find.</p>")
            break
        state = ("<span class=w>asking you now</span>" if asking else
                 "<span class=on>open" + (", in the Claude app" if lv["remote"] else "")
                 + "</span>") if lv else E(core.ago(s["mtime"]))
        out.append(f"<div class=c><div class=t>{E(s['title'][:90])}</div><div class=d>{state}</div>")
        if view == "needs":
            out.append("<ul>" + "".join(f"<li>{E(x[:300])}</li>" for x in wait) + "</ul>")
        elif about:
            out.append(f"<div class=d>{E(about[:200])}</div>")
        if not lv:
            out.append(f"<form method=post action=/open><input type=hidden name=f value='{E(me['form'])}'>"
                       f"<input type=hidden name=id value='{E(s['id'])}'><button>Open</button></form>")
        out.append("</div>")
    return page("".join(out) + ("" if n else "<p class=d>Nothing here.</p>"))


class Handler(http.server.BaseHTTPRequestHandler):
    server_version, sys_version, timeout = "Musterpoint", "", 15
    protocol_version = "HTTP/1.0"

    def log_message(self, *_a):
        pass

    def send(self, code, body="", extra=()):
        b = body.encode("utf-8", "replace")
        self.send_response(code)
        for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(b))),
                     ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                     ("Referrer-Policy", "same-origin"), ("X-Frame-Options", "DENY"),
                     ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                      "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"), *extra):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def gate(self):
        """Right network, right name, switched on?"""
        if not allowed(self.client_address[0], self.server.site.local):
            self.send(403, "Not allowed")
        elif self.headers.get("Host", "") != self.server.name:
            self.send(421, "Wrong address")           # stops other web pages borrowing your phone
        elif not settings().get("on") or not settings().get("hash"):
            self.send(503, "The phone page is off.")
        else:
            return True
        return False

    def token(self):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "sb":
                return v
        return ""

    def go(self, msg="", cookie=None):
        extra = [("Location", "/?" + urllib.parse.urlencode({"m": msg}) if msg else "/")]
        if cookie is not None:
            extra.append(("Set-Cookie", f"sb={cookie}; HttpOnly; SameSite=Strict; Path=/; "
                          f"Max-Age={STAY if cookie else 0}"))
        self.send(303, "", extra)

    def do_GET(self):
        if not self.gate():
            return
        u = urllib.parse.urlsplit(self.path)
        if u.path != "/":
            return self.send(404, "Not found")
        me = self.server.site.who(self.token())
        if not me:
            return self.send(200, sign_in_page())
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        self.send(200, list_page(self.server.site, me, q.get("v", ""), q.get("q", "")[:100],
                                 q.get("m", "")[:200]))

    def do_POST(self):
        if not self.gate():
            return
        site = self.server.site
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            n = -1
        if not 0 <= n <= MAX_BODY:
            return self.send(413, "Too big")
        if self.headers.get("Origin", "http://" + self.server.name) != "http://" + self.server.name:
            return self.send(403, "Not allowed")
        f = {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8", "replace")).items()}
        path = self.path
        if path == "/in":
            t, msg = site.sign_in(f.get("code", "")[:200], self.client_address[0])
            return self.go(cookie=t) if t else self.send(403, sign_in_page(msg))
        me = site.who(self.token())
        if not me or not hmac.compare_digest(f.get("f", "").encode(), me["form"].encode()):
            return self.send(403, sign_in_page("Please sign in again."))
        if path == "/open":
            return self.go(site.open(f.get("id", "")))
        if path == "/out":
            site.signed.pop(self.token(), None)
            return self.go(cookie="")
        self.send(404, "Not found")


class Server(http.server.ThreadingHTTPServer):
    daemon_threads, allow_reuse_address = True, True
    slots = threading.BoundedSemaphore(12)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            return self.shutdown_request(request)
        super().process_request(request, address)

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def handle_error(self, *_a):
        pass


def serve(address, port, site):
    if not allowed(address, site.local):
        raise ValueError("the phone page only listens on a private Tailscale address")
    srv = Server((address, port), Handler)
    srv.site, srv.name = site, f"{address}:{srv.server_address[1]}"
    return srv


PIDFILE = os.path.join(core.STATE, "phone.pid")
AUTOSTART = os.path.join(core.HOME, ".config", "autostart", "musterpoint-phone.desktop")


def start_at_login(on):
    """Start the page at each login, or stop doing so."""
    if not on:
        try:
            os.unlink(AUTOSTART)
        except OSError:
            pass
        return
    os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
    core.atomic_write(AUTOSTART, "[Desktop Entry]\nType=Application\nName=Musterpoint phone page\n"
                      f'Exec="{core.SELF}" --phone-page\nIcon=musterpoint\nTerminal=false\n'
                      "NoDisplay=true\nX-GNOME-Autostart-enabled=true\n")


def launch():
    """Start the page in the background (it stops by itself when switched off)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TMUX", "CLAUDE"))}
    subprocess.Popen([core.SELF, "--phone-page"], env=env, start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


def stop():
    """Stop the running page (by its recorded process number). Returns a message."""
    try:
        with open(PIDFILE) as fh:
            pid = int(fh.read())
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            cmd = fh.read()
        if b"--phone-page" not in cmd or (b"musterpoint" not in cmd and b"switchboard" not in cmd):
            return "the phone page isn't running"
        os.kill(pid, signal.SIGTERM)
        return f"stopped the phone page (process {pid})"
    except (OSError, ValueError):
        return "the phone page isn't running"


def main():
    """Keep the page running while it's switched on (musterpoint --phone-page)."""
    core._private_dir(core.STATE)
    lock = open(os.path.join(core.STATE, "phone.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("The phone page is already running.")
        return
    core.atomic_write(PIDFILE, str(os.getpid()), 0o600)
    if not settings().get("hash") or not settings().get("on"):
        print("The phone page is off. Switch it on in Musterpoint's menu.")
        return
    srv = None
    while settings().get("on"):
        a = private_address()
        if srv is None and a:
            try:
                srv = serve(a, int(CFG.get("phone_port") or 8788), Site())
            except (OSError, ValueError) as e:
                print("couldn't start:", e, flush=True)
            else:
                print(f"phone page: http://{srv.name}/", flush=True)
                threading.Thread(target=srv.serve_forever, daemon=True).start()
        time.sleep(5)
    if srv:
        srv.shutdown()
