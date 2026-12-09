import os, sys, json

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from musterpoint import core, search

gh = "ghp_" + "Ab3" * 12
tl = core._tool_line("Bash", {"command": "echo " + "y" * 135 + " " + gh})
assert "ghp_" not in tl, tl
s = core.all_sessions()[0]
open(s["path"], "a").write(
    "\n".join(
        json.dumps(x)
        for x in [
            {"type": "user", "message": {"content": "x" * 685 + " " + gh}},
            {
                "type": "assistant",
                "timestamp": "2026-12-02T10:00:00Z",
                "message": {
                    "id": "m1",
                    "content": [
                        {
                            "type": "tool_use",
                            "name": "Bash",
                            "input": {"command": "echo " + "y" * 135 + " " + gh},
                        }
                    ],
                },
            },
        ]
    )
    + "\n"
)
assert "ghp_" not in core.digest(s["path"])
search.update(core.all_sessions())
assert b"ghp_" not in open(search.DB, "rb").read()
assert (
    core._tool_line("Bash", None) == "Bash"
    and core._tool_line("Read", {"file_path": "/a/b"}) == "Read — /a/b"
)
assert core._tool_line("X", {"command": " \n "}) == "X"
print("ALL PASSED")
