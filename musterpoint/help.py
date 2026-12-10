"""What each menu choice does, in a few plain sentences: shown when you hover over it.

Keys are the menu labels without their emoji, keyboard shortcut or "(why it can't be used)".
"""

import re

HELP = {
    # ---- right-click menu ----------------------------------------------------------------
    "Show as a chat here": "Follow this open session live inside Musterpoint, as a chat: its messages, what it is "
        "doing right now, and the files it made. You can reply from here too (Claude Code sessions).",
    "Show its terminal window": "Bring the terminal window this session is running in to the front, so you can "
        "type into it yourself.",
    "Show in the Claude app": "Open this session in the Claude app or on claude.ai, where you can follow and "
        "answer it from your phone. Its phone connection (Remote Control) must be on.",
    "Open": "Open the session again in a terminal, in its own folder, so it carries on where it stopped. "
        "Nothing is lost: it reads its whole conversation back in.",
    "Read conversation": "Read the whole conversation as a chat without opening the session. Tool steps are "
        "folded away; nothing is sent to the session.",
    "New session here": "Start a brand-new session in the same folder as this one, with the new-session window "
        "(tool, model, effort, permission mode).",
    "Rename": "Give the session your own name in the list. The session itself isn't changed.",
    "Add to favourites": "Star it: a star shows beside its title, and Favourites in the sidebar lists all your "
        "starred sessions.",
    "Remove from favourites": "Take the star off: it leaves the Favourites view in the sidebar.",
    "Let the local model choose": "Undo a group you picked by hand: the session goes back to the group its "
        "local-model summary chose (Coding, Writing, Research…). Without a summary yet, it waits until one is "
        "written.",
    "Move to Bin (delete)": "Move the session to Musterpoint's Bin. It disappears from the tool's own list, and "
        "you can restore it from the Bin for 30 days; after that it is deleted for good.",
    "Unarchive": "Bring an archived session back into the main list (and its files back, if they were moved).",
    "Archive (hide in Musterpoint)": "Hide the session in Musterpoint only. Its files stay where they are and "
        "the tool still lists it; find it again under Archived.",
    "Archive and move its files out of Claude's list": "Move the session's files to your archive folder (for "
        "example another drive), so Claude's own list gets shorter. Opening it later moves it back.",
    "Next message": "Ready-made next messages for this session (carry on with what's left, ask me one question "
        "at a time, where are we?, pause, or hand over when it is full), filled in from its summary. You can "
        "change the text before anything is sent; nothing goes without your OK.",
    "Send a message to the open ones": "Type one message and send it to several open sessions at once, each "
        "only when it is free and its input box is empty.",
    "Hand over and continue in a new session": "For a session that is getting full. It is asked to write "
        "everything down (or a fresh session writes it for it, if it is too full, or you pick a handover file "
        "you already have), then part 2 opens in the same folder with the same model, effort and permission "
        "mode, and reads it. The old session stays open and separate; only the handover request is added to "
        "it. The parts stay together as one family in the list.",
    "Pick up the next step it names": "If the session's last message names a next step (a claude command, or "
        "\"read this file\"), Musterpoint shows exactly what would start and waits for your Yes. Any other "
        "command is typed into a terminal for you to check, never run.",
    "Family tree": "See how this session is linked to its earlier and later parts (handovers and copies), and "
        "fix a link by hand.",
    "Show earlier parts in the list": "Unfold this family: its earlier parts show under its newest part.",
    "Fold earlier parts away": "Fold this family: only its newest part shows, with how many came before. "
        "Search still finds them all. The ▾/▸ beside its title does the same.",
    "Fork (open a copy to try another direction)": "Open a copy of the session that remembers everything so "
        "far, to try something different. The original stays as it is. A copy is just as full as the original.",
    "Safe to retire?": "Before you bin an old session: shows the files it changed, whether its git work is "
        "saved and pushed, and any question it left open.",
    "Export to Markdown": "Save the conversation as a Markdown text file you can keep, read or share.",
    "Copy resume command": "Copy the terminal command that opens this session again, to paste anywhere.",
    "Move to folder": "Tell Musterpoint the session's project now lives in another folder (after you moved or "
        "renamed it), so it opens in the right place.",
    # ---- the ☰ menu ----------------------------------------------------------------------
    "Bin": "Sessions you binned. Restore any of them for 30 days, or empty the Bin.",
    "Reopen what was open before": "Open again the Claude Code sessions that were open before your last restart "
        "or Pause.",
    "Summarise and sort all": "Your local model writes a short summary of each session that needs one (what it "
        "is about, what is done, what is left, what waits on you) and sorts them into groups. Archived and very "
        "short sessions are skipped. Runs on your own computer.",
    "Pause all": "Close your open Claude Code sessions cleanly (you choose whether to wait for busy ones to "
        "finish). Reopen them all later with one click.",
    "Pause and reboot": "Close your open Claude Code sessions cleanly, restart the computer, and reopen them "
        "after you log in (or leave them closed).",
    "Find family links": "Look through your Claude Code sessions for earlier and later parts of the same work "
        "(handovers, copies) and suggest links for you to confirm in Needs you. Very short sessions are skipped.",
    "Appearance": "Themes, layout, text size, how families look in the list.",
    "Voice": "Speak instead of typing, in any message box. It runs offline on your computer (whisper.cpp).",
    "Phone page": "A private page for your phone, over your own Tailscale network with a passcode: see your "
        "sessions, which need you, and open them. Off until you switch it on.",
    "Settings": "Alerts, the background helper, summaries, the handover check and other switches.",
    # ---- the Hand over window ------------------------------------------------------------
    "Do it all for me": "The session is asked to write a full handover, with every request, decision, file "
        "and test result (a closed session is reopened to be asked). When it has finished, part 2 opens. If "
        "the session is busy, Musterpoint waits until it is free. Use this when the session still has room.",
    "Have a fresh session write it from the saved conversation": "For a session too full to write (90% or "
        "more, or it says \"Prompt is too long\"). Musterpoint saves its conversation as text, a fresh "
        "session reads it and writes the handover, then part 2 opens. The full session isn't touched.",
    "Use a handover file I already have": "The session has already written a handover (or you have one): pick "
        "the file and part 2 opens straight away, told to read it and the old conversation.",
    "Have a fresh session check the handover first": "Before part 2 opens, a fresh session compares the "
        "handover with the whole conversation and adds anything missing. Safer, and uses some of your allowance.",
    "Part 2 runs on": "Choose a different model or effort for part 2, for example Opus instead of Fable to "
        "use less of your allowance. The fresh sessions that write or check the handover use it too. Leave "
        "it on \"the same\" to carry on exactly as before.",
    "UltraCode": "Part 2 starts in UltraCode: Claude can run many agents at once to be thorough. It uses "
        "much more of your allowance, so keep it for big, important work.",
    "Show part 2 in the Claude app (Remote Control)": "Part 2 opens with Remote Control on, so you can follow "
        "and answer it on your phone or in the Claude app as well as here.",
}

# the same choices as buttons under the list and beside a session
HELP.update({
    "Show": "Bring this open session to the front: its chat here, or its terminal window, so you can see it "
        "and type into it.",
    "Hand over": HELP["Hand over and continue in a new session"],
    "Read": HELP["Read conversation"],
    "Move": HELP["Move to folder"],
    "Phone on": "Switch on this session's phone connection (Remote Control), so you can follow and answer it "
        "in the Claude app. It is typed into the session when it is free.",
    "Phone off": "Switch off this session's phone connection (Remote Control), so it no longer shows in "
        "the Claude app.",
})

_EMOJI = re.compile(r"^[^\w(]+")


def key(label):
    """A menu label as HELP knows it: no emoji in front, no shortcut or reason after."""
    k = _EMOJI.sub("", label or "").split("   ")[0].strip()
    return k[:-1].rstrip() if k.endswith("…") else k


def tip(label):
    """The longer explanation for a menu label, or ""."""
    return HELP.get(key(label), "")
