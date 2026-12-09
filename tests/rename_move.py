"""0.10.0: Switchboard became Musterpoint. Old folders move to the new name once, nothing is lost,
the old names stay as links, and nothing happens when both already exist."""
import os, subprocess, sys

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
T = os.path.join(H, "renamehome")
cfg, st, sh = (os.path.join(T, ".config"), os.path.join(T, ".local", "state"), os.path.join(T, ".local", "share"))
for d, name, text in ((cfg, "config.json", '{"user_name": "Sam"}'), (st, "state.json", '{"names": {}}'),
                      (os.path.join(sh, "switchboard", "bin"), "x.jsonl", "kept")):
    p = d if d.endswith("bin") else os.path.join(d, "switchboard")
    os.makedirs(p, exist_ok=True)
    open(os.path.join(p, name), "w").write(text)
env = {k: v for k, v in os.environ.items() if k not in ("XDG_CONFIG_HOME",)}
env["HOME"] = T
run = lambda: subprocess.run([sys.executable, "-c", "import musterpoint.config"], cwd=os.environ["SB_CODE"],
                             env=env, check=True)
run()
for parent in (cfg, st, sh):
    old, new = os.path.join(parent, "switchboard"), os.path.join(parent, "musterpoint")
    assert os.path.isdir(new) and not os.path.islink(new), new
    assert os.path.islink(old) and os.path.realpath(old) == os.path.realpath(new), old
assert open(os.path.join(cfg, "musterpoint", "config.json")).read() == '{"user_name": "Sam"}'
assert open(os.path.join(sh, "switchboard", "bin", "x.jsonl")).read() == "kept", "old paths still work"
run()                                                 # a second start changes nothing
assert os.path.islink(os.path.join(st, "switchboard"))
# both there already (someone made a new folder by hand): neither is touched
os.remove(os.path.join(st, "switchboard"))
os.makedirs(os.path.join(st, "switchboard"))
open(os.path.join(st, "switchboard", "own.txt"), "w").write("mine")
run()
assert os.path.isdir(os.path.join(st, "switchboard")) and not os.path.islink(os.path.join(st, "switchboard"))
assert open(os.path.join(st, "switchboard", "own.txt")).read() == "mine"
print("ALL PASSED")
