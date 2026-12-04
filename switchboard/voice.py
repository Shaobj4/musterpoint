"""Speak instead of type, offline, with whisper.cpp (optional: config "whisper_bin" and
"whisper_model"). Recordings stay on this computer and are deleted once read."""

import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time

from .config import CFG

LIMIT = 180                       # longest recording, seconds
NOISE = ("[BLANK_AUDIO]", "(silence)", "[silence]", "[ Silence ]", "[Music]")


def _recorder(path):
    if shutil.which("pw-record"):
        return ["pw-record", "--rate", "16000", "--channels", "1", "--format", "s16", path]
    if shutil.which("arecord"):
        return ["arecord", "-q", "-f", "S16_LE", "-r", "16000", "-c", "1", path]
    return None


def paths():
    return (os.path.expanduser(CFG.get("whisper_bin") or ""),
            os.path.expanduser(CFG.get("whisper_model") or ""))


def available():
    b, m = paths()
    return bool(b and m and os.access(b, os.X_OK) and os.path.isfile(m) and _recorder("x"))


def _guarded(cmd, limit=LIMIT + 5):
    """Stop cmd by itself at the limit, and if Switchboard dies."""
    if shutil.which("timeout"):
        cmd = ["timeout", "-s", "INT", "-k", "5", str(limit)] + cmd
        if shutil.which("setpriv"):
            cmd = ["setpriv", "--pdeathsig", "TERM"] + cmd
    return cmd


def _sweep():
    """Delete recordings a crash left behind."""
    d = tempfile.gettempdir()
    for n in os.listdir(d):
        p = os.path.join(d, n)
        try:
            if n.startswith("switchboard-voice-") and n.endswith(".wav") \
                    and os.stat(p).st_uid == os.getuid() and time.time() - os.stat(p).st_mtime > 900:
                os.unlink(p)
        except OSError:
            pass


class Recording:
    """start(), then stop() for the text or cancel()."""

    def __init__(self):
        _sweep()
        self.loudness = None                          # 0 (silence) to 1, known after stop()
        fd, self.path = tempfile.mkstemp(prefix="switchboard-voice-", suffix=".wav")   # 0600
        os.close(fd)
        try:
            self.proc = subprocess.Popen(_guarded(_recorder(self.path)), stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                         start_new_session=True)     # so the recorder itself can be stopped
        except OSError:
            self._delete()
            raise
        self.timer = threading.Timer(LIMIT, self._end)
        self.timer.daemon = True
        self.timer.start()

    def _end(self):
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGINT)      # both recorders finish the file on this
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)  # the recorder too, not only its guard
                except OSError:
                    self.proc.kill()
                self.proc.wait()

    def _delete(self):
        try:
            os.unlink(self.path)
        except OSError:
            pass

    def cancel(self):
        self.timer.cancel()
        self._end()
        self._delete()

    def stop(self):
        """Returns (ok, text or problem). Takes a few seconds: call it off the main thread."""
        self.timer.cancel()
        self._end()
        try:
            if os.path.getsize(self.path) < 8000:
                return False, "nothing was recorded (is the microphone on?)"
            self.loudness = _loudness(self.path)
            return transcribe(self.path)
        except Exception as e:                        # the button must always come back
            return False, str(e)
        finally:
            self._delete()


def _loudness(path):
    """The loudest moment of a 16-bit recording, 0 to 1, or None."""
    import array
    import wave
    try:
        with wave.open(path) as w:
            if w.getsampwidth() != 2:
                return None
            a = array.array("h", w.readframes(w.getframerate() * LIMIT))
        return max(max(a), -min(a)) / 32768 if a else 0.0
    except (OSError, EOFError, ValueError, wave.Error):
        return None


def transcribe(path):
    b, m = paths()
    cmd = ["nice", "-n", "5", b, "-m", m, "-f", path, "-nt", "-np",
           "-t", str(max(2, (os.cpu_count() or 4) // 2))]
    env = dict(os.environ)
    if str(CFG.get("whisper_device", "cpu")).lower() != "gpu":
        cmd.append("-ng")
        env["CUDA_VISIBLE_DEVICES"] = ""
    try:
        r = subprocess.run(_guarded(cmd, 600), capture_output=True, text=True, errors="replace",
                           timeout=620, env=env)
    except subprocess.TimeoutExpired:
        return False, "turning speech into text took too long"
    text = r.stdout
    for n in NOISE:
        text = text.replace(n, " ")
    text = " ".join(text.split())
    if r.returncode:
        return False, "whisper stopped with an error"
    return (True, text) if text else (False, "no speech was heard")
