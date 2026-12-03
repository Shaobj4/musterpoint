import os, sys, json, glob, time, traceback, tempfile, wave

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
tempfile.tempdir = H + "/tmp"
os.makedirs(H + "/tmp", exist_ok=True)
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
import shutil

assert shutil.which("pw-record").startswith(H), "fake recorder only"
from gi.repository import GLib
import switchboard.gui as g
from switchboard import voice, voicesetup as v, mic, config
from gi.repository import Gtk

assert config.CONFIG_FILE.startswith(H)
g.live_sessions = lambda *a, **k: {}
wavs = lambda: glob.glob(H + "/tmp/switchboard-voice-*.wav")
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
said = []
w.say = lambda t: said.append(t)


def go():
    assert not voice.available()
    w.show_voice()
    d = w._voice
    d.set_accept_focus(False)
    assert (
        d.program.get_active_id().startswith(H) and os.path.basename(d.model.get_active_id()) == "ggml-a.bin"
    ), "smallest real model first"
    before = json.load(open(config.CONFIG_FILE))
    assert not before.get("whisper_bin"), "nothing saved just by looking"
    d.test.emit("clicked")
    assert d.test.get_label() == "⏹ Stop" and "Recording" in d.result.get_text()
    GLib.timeout_add(1500, stop)


def stop():
    w._voice.test.emit("clicked")
    assert not w._voice.test.get_sensitive()
    w.t = time.time()
    GLib.timeout_add(300, wait)


def wait():
    d = w._voice
    if d.busy:
        assert time.time() - w.t < 25, "slow"
        return True
    print(d.result.get_text().replace("\n", " | "))
    assert "hello from the test" in d.result.get_text() and not wavs()
    c = json.load(open(config.CONFIG_FILE))
    assert (
        c["whisper_bin"]
        and c["user_name"] == "Sam"
        and c["todo_file"]
        and c["whisper_device"] == "cpu"
        and voice.available()
    )
    d.gpu.set_active(True)
    assert json.load(open(config.CONFIG_FILE))["whisper_device"] == "gpu"
    d.gpu.set_active(False)
    q = H + "/q.wav"
    x = wave.open(q, "wb")
    x.setnchannels(1)
    x.setsampwidth(2)
    x.setframerate(16000)
    x.writeframes(b"\0\0" * 16000)
    x.close()
    assert (
        voice._loudness(q) == 0.0
        and voice._loudness(H + "/speech.wav") > 0.2
        and voice._loudness(H + "/todo.md") is None
    )
    d.done(False, "no speech was heard", 1, 0.0)
    assert "almost silent" in d.result.get_text()
    d.test.emit("clicked")
    time.sleep(0.6)
    assert wavs()
    d.destroy()
    time.sleep(0.6)
    assert not wavs(), "closing stops the microphone"
    e = Gtk.Entry()
    w.b = mic.button(e, w.say)
    w.e = e
    w.b.emit("clicked")
    GLib.timeout_add(1200, cut)


def cut():
    import signal

    GLib.timeout_add(6000, end)
    for p in glob.glob("/proc/[0-9]*/cmdline"):
        try:
            c = open(p, "rb").read()
        except OSError:
            continue
        if H.encode() + b"/fakebin/pw-record" in c and b"python3" in c.split(b"\0")[0]:
            os.kill(int(p.split("/")[2]), signal.SIGINT)


def end():
    assert (
        any("stopped by itself" in x for x in said) and w.b.get_label() == "🎤" and "hello" in w.e.get_text()
    ), (said, w.b.get_label(), w.e.get_text())
    voice._recorder = lambda p: None
    d = v.VoiceSetup(w)
    d.set_accept_focus(False)
    assert "No recorder" in d.result.get_text() and not d.test.get_sensitive()
    d.destroy()
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(70, lambda: os._exit(3))
Gtk.main()
