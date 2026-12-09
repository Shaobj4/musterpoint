"""Updating an install made under the old name (Switchboard) keeps everything, whichever way it
was installed (found by review, 9 Dec): the one-line get.sh, a data folder that is a link to
another drive, a reopen waiting after a restart, a launcher path that is a link to a folder."""
import os, subprocess, sys

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
CODE = os.environ["SB_CODE"]


def home(name):
    t = os.path.join(H, name)
    for d in (".local/share/switchboard/bin", ".local/state/switchboard", ".config/switchboard",
              ".config/autostart", ".local/bin"):
        os.makedirs(os.path.join(t, d), exist_ok=True)
    open(os.path.join(t, ".local/share/switchboard/bin/s.jsonl"), "w").write("binned")
    open(os.path.join(t, ".local/state/switchboard/state.json"), "w").write('{"names": {"a": "b"}}')
    return t


def install(t):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("XDG_", "TMUX"))}
    env.update(HOME=t, PATH=os.path.join(t, ".local/bin") + ":" + env["PATH"])
    r = subprocess.run(["bash", os.path.join(CODE, "install.sh"), "--no-helper"], env=env,
                       capture_output=True, text=True, timeout=120)
    subprocess.run([os.path.join(t, ".local/bin/musterpoint"), "--stop-phone-page"], env=env,
                   capture_output=True, timeout=20)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def kept(t):
    share = os.path.join(t, ".local/share")
    assert open(os.path.join(share, "musterpoint/bin/s.jsonl")).read() == "binned"
    assert open(os.path.join(share, "switchboard/bin/s.jsonl")).read() == "binned", "old path works"
    assert open(os.path.join(t, ".local/state/musterpoint/state.json")).read() == '{"names": {"a": "b"}}'
    assert os.path.islink(os.path.join(t, ".local/state/switchboard"))


# 1. the one-line get.sh of 0.10.0 had already made the new folder, holding only its download
t = home("viaget")
os.makedirs(os.path.join(t, ".local/share/musterpoint/source"))
open(os.path.join(t, ".local/share/musterpoint/source/x"), "w").write("download")
open(os.path.join(t, ".config/autostart/switchboard-reopen.desktop"), "w").write(
    "[Desktop Entry]\nExec=/x/.local/bin/switchboard --reopen\nName=Switchboard reopen\n")
os.symlink(os.path.join(t, "somedir"), os.path.join(t, ".local/bin/musterpoint"))
os.makedirs(os.path.join(t, "somedir"))
out = install(t)
kept(t)
assert open(os.path.join(t, ".local/share/musterpoint/source/x")).read() == "download"
auto = os.path.join(t, ".config/autostart")
assert not os.path.exists(os.path.join(auto, "switchboard-reopen.desktop"))
assert "musterpoint --reopen" in open(os.path.join(auto, "musterpoint-reopen.desktop")).read()
launcher = os.path.join(t, ".local/bin/musterpoint")
assert os.path.realpath(launcher).endswith("/app/bin/musterpoint") and os.listdir(os.path.join(t, "somedir")) == []
assert "Moved your settings" in out

# 2. the old data folder was itself a link to another drive
t = home("vialink")
share = os.path.join(t, ".local/share")
os.rename(os.path.join(share, "switchboard"), os.path.join(t, "otherdrive"))
os.symlink(os.path.join(t, "otherdrive"), os.path.join(share, "switchboard"))
install(t)
kept(t)
assert os.path.realpath(os.path.join(share, "musterpoint")) == os.path.join(t, "otherdrive"), "still on that drive"

# 3. a second update changes nothing
before = sorted(os.listdir(share))
out = install(t)
assert "Moved" not in out and sorted(os.listdir(share)) == before
print("ALL PASSED")
