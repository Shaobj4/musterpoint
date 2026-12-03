# Security

Switchboard runs on your own machine and sends no telemetry. By itself it talks only to
the local model server you configure (default `http://127.0.0.1:8080`). Messages, answers,
checks and handovers you send go to your Claude sessions, and so to Anthropic.

**The phone page** is off until you set a passcode and switch it on. It listens only on your
Tailscale address, refuses other networks, checks the address it was asked for, stores the
passcode only as a salted scrypt hash, and locks sign-in for 15 minutes after five wrong
tries. It can list sessions and open them; it can't type into, delete or move anything.
Anyone with both access to your Tailscale network and the passcode can open your sessions.

If you find a security problem (for example, a way for conversation content to run
code in the reader), please open a GitHub issue **without exploit details** and ask
for a private contact, or use GitHub's private vulnerability reporting on this
repository.
