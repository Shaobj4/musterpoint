import os, sys, json, time, threading, http.client, urllib.parse, re, socket

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from switchboard import phone as p, core

live = {}
core.live_sessions = lambda *a, **k: dict(live)
opened = []
assert p.FILE.startswith(H)


def opener(s):
    opened.append(s["id"])
    live[s["id"]] = {
        "status": "idle",
        "remote": True,
        "tmux": "",
        "name": "",
        "pid": 1,
        "kind": "interactive",
    }
    return True, "ok"


for bad in ("0.0.0.0", "192.168.1.5", "8.8.8.8", "::", "127.0.0.1"):
    try:
        p.serve(bad, 0, p.Site())
        raise SystemExit("listened on " + bad)
    except ValueError:
        pass
assert (
    p.allowed("100.100.1.2", False)
    and not p.allowed("100.128.0.1", False)
    and not p.allowed("127.0.0.1", False)
)
assert p.set_passcode("short")
assert (
    p.set_passcode("correct horse") == ""
    and oct(os.stat(p.FILE).st_mode & 0o777) == "0o600"
    and "correct" not in open(p.FILE).read()
)
site = p.Site(local=True, opener=opener)
srv = p.serve("127.0.0.1", 0, site)
threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_address[1]


def r(m, path, body=None, ck="", **h):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    hd = {"Host": srv.name, **h}
    if ck:
        hd["Cookie"] = "sb=" + ck
    if body is not None:
        body = urllib.parse.urlencode(body)
        hd["Content-Type"] = "application/x-www-form-urlencoded"
    c.request(m, path, body, hd)
    x = c.getresponse()
    return x.status, x.read().decode(), dict(x.getheaders())


assert r("GET", "/")[0] == 503, "off until switched on"
p.switch(True)
s = core.all_sessions()
t = s[0]["title"][:20]
st, b, h = r("GET", "/")
assert st == 200 and "Passcode" in b and t not in b and "default-src 'none'" in h["Content-Security-Policy"]
assert (
    r("GET", "/", Host="evil.example")[0] == 421
    and r("POST", "/in", {"code": "correct horse"}, Origin="http://evil.example")[0] == 403
)
for x in ("/etc/passwd", "/../x", "/static"):
    assert r("GET", x)[0] == 404
assert r("POST", "/open", {"id": s[0]["id"]})[0] == 403 and not opened
st, b, h = r("POST", "/in", {"code": "correct horse"})
ck = re.search(r"sb=([^;]+)", h["Set-Cookie"])[1]
assert st == 303 and "HttpOnly" in h["Set-Cookie"] and "SameSite=Strict" in h["Set-Cookie"]
st, b, _ = r("GET", "/", ck=ck)
assert t in b
f = re.search(r"name=f value='([^']+)'", b)[1]
closed = re.findall(r"name=id value='([^']+)'", b)
assert (
    r("POST", "/open", {"id": closed[0], "f": "wrong"}, ck=ck)[0] == 403 and not opened
), "needs its form code"
st, _, h = r("POST", "/open", {"id": closed[0], "f": f}, ck=ck)
assert st == 303 and opened == [closed[0]] and "Opening" in urllib.parse.unquote_plus(h["Location"])
r("POST", "/open", {"id": closed[0], "f": f}, ck=ck)
assert len(opened) == 1, "double tap opens once"
for bad in ("../../x", "'; rm -rf /", "00000000-0000-0000-0000-000000000000"):
    r("POST", "/open", {"id": bad, "f": f}, ck=ck)
assert len(opened) == 1
assert "in the Claude app" in r("GET", "/", ck=ck)[1] and r("GET", "/open?id=" + closed[1], ck=ck)[0] == 404
n = r("GET", "/?v=needs", ck=ck)[1]
assert "<li>" in n
assert "Nothing here" in r("GET", "/?q=zzzznope", ck=ck)[1]
st, b, _ = r(
    "GET",
    "/?q=" + urllib.parse.quote("<script>alert(1)</script>'\"") + "&m=" + urllib.parse.quote("<img src=x>"),
    ck=ck,
)
assert "<script>" not in b and "<img" not in b
x = dict(s[1])
site.cache = (time.time(), [dict(x, title="<b onclick=1>'\"")])
b = r("GET", "/", ck=ck)[1]
assert "<b onclick" not in b
site.cache = (0, None)
assert r("POST", "/in", {"code": "x" * 5000})[0] == 413
for i in range(6):
    for sid in closed[1:]:
        r("POST", "/open", {"id": sid, "f": f}, ck=ck)
assert len(opened) <= 5, "at most 5 a minute"
for i in range(5):
    assert r("POST", "/in", {"code": "wrong guess"})[0] == 403
assert (
    r("POST", "/in", {"code": "correct horse"})[0] == 403
    and "15 minutes" in r("POST", "/in", {"code": "correct horse"})[1]
), "locked"
assert t in r("GET", "/", ck=ck)[1]
p.set_passcode("a new passcode")
assert "Passcode" in r("GET", "/", ck=ck)[1], "new passcode signs phones out"
site.wrong = {}
ck = re.search(r"sb=([^;]+)", r("POST", "/in", {"code": "a new passcode"})[2]["Set-Cookie"])[1]
f = re.search(r"name=f value='([^']+)'", r("GET", "/", ck=ck)[1])[1]
r("POST", "/out", {"f": f}, ck=ck)
assert "Passcode" in r("GET", "/", ck=ck)[1]
ck = re.search(r"sb=([^;]+)", r("POST", "/in", {"code": "a new passcode"})[2]["Set-Cookie"])[1]
p.switch(False)
assert r("GET", "/", ck=ck)[0] == 503
q = [socket.create_connection(("127.0.0.1", port)) for _ in range(40)]
time.sleep(0.5)
[k.close() for k in q]
time.sleep(0.8)
p.switch(True)
assert r("GET", "/")[0] == 200, "survives idle connections"
srv.shutdown()
print("ALL PASSED")
