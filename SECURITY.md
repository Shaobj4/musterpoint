# Security

Musterpoint runs on your own machine and sends no telemetry. By itself it talks only to
the local model server you configure (default `http://127.0.0.1:8080`) and, once and only after you
say yes, downloads the small search model from Hugging Face, checked against its published SHA-256
fingerprint before it is kept. The search model runs on your computer: what you search for never
leaves it. Messages, answers, checks and handovers you send go to your Claude sessions, and so to
Anthropic.

**The phone page** is off until you set a passcode and switch it on. It listens only on your
Tailscale address, refuses other networks, checks the address it was asked for, stores the
passcode only as a salted scrypt hash, and locks sign-in for 15 minutes after five wrong
tries from one address, or 25 from all addresses together. It can list sessions and open them; it can't type into, delete or move anything.
Anyone with both access to your Tailscale network and the passcode can open your sessions.

**Picking up a next step** uses text that a session wrote, which may have come from a web page or a
file. So it shows you the whole command or text, starts exactly that, and waits for your Yes. It
starts only new Claude sessions, and never one that turns off permission checks. Any other command
is typed into a terminal without pressing Enter.

If you find a security problem (for example, a way for conversation content to run
code in the reader), please open a GitHub issue **without exploit details** and ask
for a private contact, or use GitHub's private vulnerability reporting on this
repository.
