#!/usr/bin/env python3
"""Run Switchboard's tests. Each gets its own made-up home folder, deleted afterwards; your own
sessions, settings and tmux are never touched. Windows open on the screen it is run on: use
xvfb-run to keep them out of the way.

    python3 tests/run.py                all of them
    python3 tests/run.py security chat  only these
    python3 tests/run.py --keep DIR     keep the folders, output and pictures in DIR
"""

import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.dirname(HERE)
DROP = ("TMUX", "XDG_STATE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "CODEX_HOME")
SECONDS = 150


def prepare(name, home):
    """A made-up home, and what the voice test needs in it."""
    os.makedirs(home)
    quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run([sys.executable, os.path.join(CODE, "tools", "make-demo.py"), home], check=True,
                   env=dict(os.environ, SB_TESTS="1"), **quiet)
    env = {k: v for k, v in os.environ.items() if k not in DROP and not k.startswith("CLAUDE")}
    env.update(HOME=home, SB_TEST_HOME=home, SB_CODE=CODE, TMPDIR=home, WEBKIT_DISABLE_COMPOSITING_MODE="1")
    fake = os.path.join(home, "testbin")             # so that tests also run without Claude Code
    os.makedirs(fake)
    with open(os.path.join(fake, "claude"), "w") as fh:
        fh.write("#!/bin/sh\nsleep 1\n")
    os.chmod(os.path.join(fake, "claude"), 0o755)
    env["PATH"] = env["PATH"] + ":" + fake
    if name == "handover_typing":
        env["TMPDIR"] = "/tmp"
    if name == "voice":
        fb = os.path.join(home, "fakebin")
        wb = os.path.join(home, "whisper.cpp", "build", "bin")
        md = os.path.join(home, "models")
        for d in (fb, wb, md):
            os.makedirs(d)
        shutil.copy(os.path.join(HERE, "pw-record"), fb)
        shutil.copy(os.path.join(HERE, "whisper-cli"), wb)
        for n, size in (("ggml-a.bin", 26214400), ("ggml-b.bin", 31457280), ("ggml-tiny-broken.bin", 1024)):
            with open(os.path.join(md, n), "wb") as fh:
                fh.truncate(size)
        with wave.open(os.path.join(home, "speech.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(b"".join(struct.pack("<h", int(16000 * math.sin(n / 12))) for n in range(48000)))
        env["PATH"] = fb + ":" + env["PATH"]
    return env


def run(name, top):
    home = os.path.join(top, name)
    env = prepare(name, home)
    out = os.path.join(top, name + ".log")
    t = time.time()
    try:
        with open(out, "w") as fh:                   # a file: programs left behind can't hold us up
            code = subprocess.run([sys.executable, "-u", "-B", os.path.join(HERE, name + ".py")],
                                  cwd=CODE, env=env, stdin=subprocess.DEVNULL, stdout=fh,
                                  stderr=subprocess.STDOUT, timeout=SECONDS).returncode
    except subprocess.TimeoutExpired:
        code = "too slow"
    subprocess.run([sys.executable, os.path.join(CODE, "tools", "make-demo.py"), "--stop"], env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(out, errors="replace") as fh:
        text = fh.read()
    ok = code == 0 and "PASSED" in text
    print(f"{'pass' if ok else 'FAIL'}  {name}  ({time.time() - t:.0f} s)", flush=True)
    if not ok:
        print(f"      ended with: {code}\n      " + "\n      ".join(
            l[:300] for l in text.splitlines()[-14:]), flush=True)
    return ok


def main():
    args = sys.argv[1:]
    keep = ""
    if args[:1] == ["--keep"]:
        keep = os.path.abspath(args[1])
        os.makedirs(keep, exist_ok=True)
        args = args[2:]
    names = args or sorted(f[:-3] for f in os.listdir(HERE) if f.endswith(".py") and f != "run.py")
    top = tempfile.mkdtemp(prefix="switchboard-tests-", dir=keep or None)
    bad = []
    for n in names:
        if not run(n, top):
            bad.append(n)
            if not run(n, os.path.join(top, "again")):       # once more: timing can be tight
                continue
            print(f"      {n} passed the second time", flush=True)
            bad.remove(n)
    if not keep:
        shutil.rmtree(top, ignore_errors=True)
    print(f"{len(names) - len(bad)} of {len(names)} passed" + (": not " + ", ".join(bad) if bad else ""))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
