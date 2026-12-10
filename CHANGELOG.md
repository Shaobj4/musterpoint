# Changelog

## 0.15.0: schedule, Focus mode and a livelier Machine page

- **Schedule**: your alarms on the Machine page, through the alarm tool you name in the settings
  (`alarm_tool`): each with its time, days and sound, an on/off switch and Delete; add one with a time,
  the days (none = once) and music or beep; the next alarm, and **Stop the alarm** while one rings.
- **Focus mode** (was Game mode): free the computer for whatever you are about to do yourself, a game,
  video editing or a big export. It pauses the busy jobs your sessions and services started and never
  your own programs.
- **A temperature gauge**, amber from 70°C and red from 90°C, with the graphics card and drives beside it.
- **Busy now, at a glance**: each row has its program's own icon (or the session's tool) and small meters
  for its share of the processor, memory and graphics memory, lined up row under row.
- **Usage page**: each plan window is a round meter. When a new window has begun since the last reading
  (say Codex's new week), its meter says "new" with the next reset, instead of a stale number or a guess.
- Red-teamed by Kimi (through OpenCode); fixed from it: no guessed Codex 0% (use elsewhere can't be seen
  here); the schedule refreshes on its own, so Stop appears while an alarm rings; odd entries from the
  alarm tool are skipped; a sensor coming or going redraws the page; the README says Focus mode.

## 0.14.0: the Machine page, at a glance and in control

- **Round gauges** for the processor (load, temperature, speed, power), graphics (load, temperature,
  power), memory (with swap), graphics memory and the fans (speed against their real top speed, Auto
  or Max), each with a line of the last 10 minutes underneath and green, amber or red by level. A line
  of facts below: drive temperatures, mains or battery, the processor's top speed.
- **Controls**: the power mode (Power saver, Balanced, Performance) in one click; fans Auto or Max,
  through the fan command you name in the settings (`fan_command`, with `{mode}`); and sleep: **Sleep
  now**, **When my sessions finish** (once every session has been quiet for 10 minutes), **Screens off**
  and **Cancel**, with a wake choice when a sleep tool is set up (`sleep_tool`); otherwise the system's
  own suspend, and this window watches your sessions itself.
- Reviewed by Kimi (through OpenCode); fixed from it: the window's own sleep watcher counts work in every
  tool (any open session still writing), not only Claude's, and looks again just before sleeping; power
  and fan changes go one at a time; the first reading never holds up the window; each fan keeps its own
  controller's mode and top speed; processor power only from an AMD processor's built-in graphics;
  every battery shown, and "on battery" only when known; power modes are offered only when the power
  service answers.

## 0.13.0: answer Claude's permission questions

- **Allow or deny a permission question from Musterpoint.** When a session asks "Do you want to proceed?",
  the chat view and Needs you show the whole step (from Claude itself: with Settings > Answer permission
  questions here, Claude hands each step it asks about to a small Musterpoint hook, which decides nothing),
  with **Allow once**, **Deny** and **Terminal**. Allow is offered only for a one-line shell command, only when
  exactly one step was handed over for this very question, the command on the screen is character for character
  that step, Claude's question is at the bottom of the screen, its first choice is a plain "Yes", and the
  conversation is open in one place only; Musterpoint looks once more just before pressing "1". Edits and
  other steps show every detail and can be denied here or answered in their window. Deny presses Esc.
  An answered step is forgotten; switching the hook off forgets them all. Three security reviews (Kimi)
  before release; every finding fixed or the case refused.
- **Live Claude limits** (Settings): adds a small status line to Claude Code that hands Musterpoint your
  weekly and 5-hour use after every reply and shows them at the bottom of each session. Claude's settings
  are backed up first, and someone else's status line is never replaced.
- **A new icon**: sessions coming in from every side to one muster point (the old one was still
  Switchboard's).
- **The Machine and Usage pages use the whole width**: the session details panel steps aside there, the
  tiles wrap onto more lines, and the window can be made narrow again.
- Uninstalling takes Musterpoint's status line and hook out of Claude's settings (others stay).
- **The chat view never just stops**: if reading the newest messages fails it says so, and after a few
  tries reads the whole conversation again.
- **Typing boxes look like typing boxes**: a border and their own shade in every theme. The chosen round
  button is filled in the theme's colour, like the tick boxes.

## 0.12.0: plans, limits and billing

- **The Usage page shows each tool's limits**, read from the tool's own files on your computer, never with
  your password: Codex's weekly (and 5-hour) use, reset time and credits from its session files; Claude's
  limit hits from your conversations ("hit the Fable limit … reset …") and its plan; OpenCode's 5-hour,
  weekly and monthly allowance with reset times (asked of OpenCode's own local server), and tokens and
  list-price cost per model for the last 7 days. Each number says how old it is.
- **Billing-day countdowns**: type the day each plan renews once ("Billing day…"); OpenCode Go's comes from
  its monthly reset. A link opens each plan's billing page.
- Ready for live Claude numbers: if Musterpoint's status line script writes them, the weekly and 5-hour
  use show too.
- Reviewed by Kimi (through OpenCode); all 12 findings fixed: every token counts (cached and reasoning too);
  "recorded cost", not "list price"; readings that have reset since are said, not shown; new OpenCode
  replies are seen at once; one Refresh at a time; one odd file never blanks the other cards; Claude's
  setting is "extra usage", not credits; a billing day that can't be saved is said; "Renews today".

## 0.11.2

- The Machine page never shows everything as idle when two readings come close together (one less than a
  second after the last is reused). Found by the tests on GitHub; a new check proves it.

## 0.11.1

- The Machine page shows how busy each program is from the moment it opens (the first reading used to show
  0% until the next refresh; found by the tests on GitHub).

## 0.11.0: the Machine page

- **See what is using your computer, and which session started it.** A slim line in the top bar shows the
  processor, graphics card and temperature (it turns red when the machine is hot); click it, or Machine
  in the sidebar, for the whole picture: processor, graphics card and its memory, memory, temperature,
  and every busy program grouped by what started it. A session's own programs show under the session;
  background jobs a session started (for example with systemd-run) are matched to it by name in its
  conversation, or by folder; the rest are your programs, your services and the desktop.
- **Pause and Resume** any job: it freezes where it is and carries on from the same point.
- **Game mode**: one switch pauses every busy job your sessions or services started, and keeps your games,
  launchers, browser and the desktop running; turn it off to resume exactly those. (A paused job keeps its
  memory, including graphics memory.)
- "Show everything, with details" lists every program with its command and process number.
- **UltraCode for part 2**: a tick box beside "Part 2 runs on" in the Hand over window.
- Reviewed by Kimi (through OpenCode); all 13 findings fixed and tested: the session program itself and
  games a session started are never paused (known by process number, whatever their name); readings
  and actions run in the background, so a slow graphics driver can't freeze the window; a button always
  acts on the newest reading; a pause that can't be noted is undone, and a resume that fails keeps its
  note; a process number given to a new program is never signalled; the whole desktop is protected on
  GNOME, Cinnamon, KDE, Xfce and MATE; a job counts as a session's only when that session's own
  systemd-run command started it; every graphics card is counted.

## 0.10.2

- **Choose the model and effort for part 2 of a handover.** The Hand over window has "Part 2 runs on
  [model] with effort [level]", set to the same as before unless you change it. Step a project down
  from Fable to Opus, say, to use less of your allowance. The fresh sessions that write or check the
  handover use the chosen model too.

## 0.10.1

- **Every menu choice explains itself.** Hover over any item in the right-click menu, the ☰ menu, the
  buttons under the list or the Hand over window, and a box says in a few plain sentences what it does
  and when to use it. A test makes sure new choices get an explanation too.
- **Hover boxes are easy to read in every theme**: one solid box in the theme's text colour with its
  background colour as the writing (at least 5.4:1 contrast in all 51 themes).
- **Safer update from Switchboard** (found by a Kimi review through OpenCode): the one-line install no
  longer leaves your data behind under the old name; a data folder that is a link to another drive
  moves as a link; a move that fails is said, and undone if the link can't be left; a reopen waiting
  after a restart is kept; launcher paths are always replaced cleanly. A new test runs the real
  installer for each case.
- The explanations say exactly what each choice does (what Next message fills in, which sessions Pause
  and Reopen cover, what Hand over keeps), and the Open/Show and Hand over buttons keep theirs.

## 0.10.0: Switchboard is now Musterpoint

There are dozens of projects called Switchboard on GitHub, so this one now has a name of its own. A
muster point is where everyone gathers to be counted: all your AI coding sessions in one place, the
ones waiting for you called out first.

- **New name everywhere**: the window, menus, alerts, phone page, command (`musterpoint`) and the
  GitHub address (github.com/Shaobj4/musterpoint; the old address forwards there).
- **Updating keeps everything.** Your settings and data folders move to the new name once
  (`~/.config/musterpoint`, `~/.local/state/musterpoint`, `~/.local/share/musterpoint`), and each old
  folder is left as a link to the new one, so nothing that remembers an old path breaks. If you had the
  `switchboard` command, it keeps working, so keyboard shortcuts carry on as before.
- Archived sessions on other drives are read exactly as before.

## 0.9.11

- **A fallback when a session answers "Prompt is too long".** A session that is completely full can't
  take even the handover request. Switchboard now notices that answer and, by itself, has a fresh session
  write the handover from the saved conversation; part 2 then opens as usual. No more waiting for a
  handover that can never come.

## 0.9.10

- **A session too full to write its own handover can still be handed over.** The Hand over window has a
  third way, "Have a fresh session write it from the saved conversation", picked for you when the
  session is 90% full or more. Switchboard saves the conversation as text (privately), a fresh session
  writes the handover from it, and part 2 opens as usual. The full session isn't touched.
- **An old handover request left unsent in a session's box** is now cleared and asked again in one
  click ("Clear it and ask again"): sending the old one could have named a different file, and the
  handover would have waited for ever.
- Reviewed by DeepSeek (through OpenCode). Fixed from it: part 2 opens as soon as the fresh session's
  handover is finished, even if the full session is showing a question; "Start it again" if that fresh
  session has gone; it never follows file paths found in the conversation; Claude sessions only; and it
  starts in your home folder when the session's folder is on a drive that isn't plugged in.

## 0.9.9

Reviewed by Big Pickle and DeepSeek (through OpenCode); every real finding fixed and tested.

- **Hand over no longer gets stuck on a long request.** Claude Code now shows only the last lines of a
  long message, under a line such as "↑ 3 more", and its prompt sign scrolls out of sight. Switchboard
  took that box for empty, so it never pressed Enter and then waited for ever. It now reads that box,
  and sends long messages as one paste. Tested on a real Claude screen, and shown to fail with the old code.
- **The handover strip says what it is waiting for**: that the session is working (and for how long it
  has waited), or asking you something, with **Ask now** and **Stop**. If its request is sitting unsent
  in the session's box, it says so, with **Send it now** and **Clear it**.
- **Show part 2 in the Claude app**: a tick box in the Hand over window (on by default) opens part 2
  with Remote Control.
- **Lists in the chat view and Files panel show as they do in Claude Code**: a list, heading or table
  straight after a line of text no longer runs into one sentence, and lists nested by two spaces nest.
- **Families stay together whatever you sort by** (status, name, folder, size or time), placed by their
  newest part, or by status their most urgent part. A **▾/▸** beside the newest part folds its earlier
  parts away or shows them; each family remembers. Also in the right-click menu.
- **Also fixed after review**: a long box is never taken for empty (so nothing is typed after a draft),
  the list sorts again once it has filled, Send it now and Clear it wait if the window is scrolled up,
  lists nested three deep and code inside a list show properly, and folded earlier parts still show in
  Archived.

## 0.9.8

Reviewed by GPT, Gemini, DeepSeek and Big Pickle (through OpenCode); every finding fixed and tested.

- **The search model closes as soon as a search is done** (it starts again in a third of a second).
- **Safer typing**: if a session closes while a message is going in, Enter is never pressed (it could
  have reached a plain command line), and the text is taken back out.
- **Families**: the latest part leads even if you reopened an earlier one to read it; parts of a binned
  session stay together; the list follows at once when a session grows.
- **Describe it**: results show from any page; only the matched words are highlighted; unticking
  "Search model" searches again with words.
- **Pause**: the window's X button is the same as Cancel, and stopping half-way reopens the sessions
  already closed; each session is looked at again just before it is closed.
- **Summaries**: a new or updated summary updates its group, the counts and the list straight away.
- **Moving a session**: a refused or failed move leaves its folder record as it was.
- **Search model**: one start at a time from the window and the helper, never left running after a
  failed start, numbers from a different model are never mixed in, and a damaged index is rebuilt.
- **Nothing forgotten by mistake**: if a folder can't be read, search keeps what it knows about it.
- **Sturdier**: odd entries in Switchboard's own state file or reopen note, a damaged search index on the
  Usage page, and summary words matched only as whole words.
- **No guessing what to reopen**: without a list saved before a restart, nothing is offered.
- **README**: highlights, project status, families, Describe it and Pause all pictures, and the search
  model's one download noted in Privacy and Security.

## 0.9.7

- Search by meaning says so, and uses the word search, when Python's numpy isn't installed (found by
  the tests on GitHub). The README lists what it needs.

## 0.9.6

- **Search by meaning**: "Describe it" now uses a small search model (nomic-embed-text, 146 MB, downloaded
  when you first use it and checked against its published fingerprint). It finds conversations that
  mean the same as your description even when they use different words. It runs on the processor only,
  starts when you search and stops after 10 idle minutes. Every session is read once,
  in the background, a little at a time and at low priority; a search reads only the newest
  sessions. Results blend meaning with your own words, so a telling word in a small part of a long
  session still counts. Untick "Search model" to use the word search instead.

## 0.9.5

- **Search by describing it**: press "Describe it" beside the search box, write what you remember in
  your own words ("the one where we fixed the sound in a PlayStation game"), and press Enter. Your
  local model widens it into the words such a conversation would contain, other spellings included,
  and the sessions that match the most telling of them come first. Without a local model, your own
  important words are used.
- **Summaries are kept**: selecting a session no longer makes its summary again. When it has moved on
  since, an "Update summary" button appears; nothing else asks the model. New sessions are still
  summarised once. Settings has "Update old summaries by themselves" if you want the old behaviour.

## 0.9.4

- **Pause all** (menu): closes every open Claude session cleanly and leaves the computer on. A bar at
  the top offers to reopen them whenever you like.
- **Pause and reboot** now asks what should happen: pause only, restart and reopen them after you
  log in, or restart and leave them closed.
- With many sessions open, the list in that window scrolls instead of growing off the screen.

## 0.9.3

- **Reader and chat**: newer versions of Claude Code also save a copy of each request they send. Those
  copies were shown as if Claude had written them: notes like "system-reminder" and "/remote-control",
  your own messages labelled "Claude", and replies shown twice. Only the real messages show now, and
  search reads them once (the search index is rebuilt once to drop the copies).
- **You and Claude look different**: your messages take a soft shade of the theme's own colour, with a
  coloured edge and name; Claude's are a quiet grey.
- **Details panel**: when you make it narrower, it wraps (buttons move to a second line) instead of
  being cut off, and it can't be made narrower than what still fits.

## 0.9.2

- **Families in the list**: a session's earlier parts (part 1 before a handover, the original of a
  copy) sit just under its newest part, smaller and faded. Appearance has the choices: Grouped,
  Grouped with earlier parts hidden, or Off, and how earlier parts look (smaller, faded, italic).
- **Family tree window**: asks in plain words whether this is a later part of another session, with a
  search box and a list instead of a long drop-down (which opened with a big empty space).
- Tests now run on GitHub for every change.

## 0.9.1

Reviewed by four AI models from different companies (Kimi, GPT and Gemini through OpenCode, and
Codex), each sealed off with a read-only copy.

- **The guide and pictures** now show every tool Switchboard works with, not only Claude Code, with
  a table of what works with each. The demo has made-up Codex, Qwen Code and Aider chats too.
- **A copy to another drive** is never removed if the session wrote to it while it was being copied.
- **One opener at a time**: two windows, or a window and the phone, can't open the same session twice.
- **Moving to another folder** is recorded first, so a crash can't lose where it belongs, and a move
  between two folders that Claude files under the same name still counts.
- **Two windows** can't undo each other's settings, presets or list of what to reopen.
- **Part 2 of a handover** isn't forgotten if Switchboard stops while opening it.
- **Voice**: words you spoke go to the chat you spoke in, even if you switch chats meanwhile.
- **Messages to a session** say clearly that quoted items are not instructions.
- **Other tools**: OpenCode in folders with # or ? in their names, OpenCode ids with dashes, one busy
  Crush project no longer stops the others, Aider chats are found in any folder a tool has worked in
  and show as open, and their times are right.
- **Smaller**: links show where they really go; the New session window stays open if starting fails;
  saving a chat doesn't freeze the window or empty an older file; the activity log keeps your place;
  one Phone or Voice window at a time; Esc closes search first; quitting during a move asks first.
- Deleting every session also clears their searchable text. Damaged entries in Switchboard's own
  files are ignored instead of stopping the list.

## 0.9.0

- **Easier install**: one line to paste. The installer finds the right Python, notes where Claude
  Code is, names the packages for Debian, Ubuntu, Mint, Fedora or Arch, and refuses sudo.
- **Safer moves**: a copy is on the drive before the original goes; a record lost in a power cut is
  rebuilt; one change at a time in the Bin or archive; an archive on an unplugged drive is not
  quietly made somewhere else; who is open is checked again just before each move.
- **Nothing odd hides everything**: one strange file, a full disk, a damaged search index, settings
  or state file, or an unusual answer from the local model no longer empties the list.
- **Search** runs in the background, counts every match, and skips text it can't store.
- **Window**: a session can't be opened twice by a double press; the list keeps its place; a restart
  that doesn't happen offers to reopen everything; Bin actions don't freeze it; typing in a chat
  goes to the reply; a file preview is refreshed when the file changes.
- **Clear words** for an empty list, hidden short sessions, a mistake in the settings, no desktop,
  no Claude Code, no local model, and Wayland.
- **Alerts** also work with older versions of notify-send.
- **More secrets hidden**: escaped JSON, bare tokens, Basic sign-ins, curl -u, long values.
- **Colours**: selected text and red text can be read in all 51 themes.
- New settings: `claude_bin`, `remote_control`. `tools/demo.sh` tries Switchboard safely. The tests
  are in `tests/`.
- The to-do file is never written over while you are editing it, and two sessions can ask for the
  same thing.
- Old names of long sessions are kept, and summaries of other tools' chats are refreshed.

## 0.8.1

**Security: please update from 0.8.0.**

- **Pick up the next step** could be tricked, by quote marks inside a word or by a session name
  that looks like an option, into offering a session with permission checks off and no warning.
  It now checks every word, shows the whole command, and starts exactly what it showed. Long
  steps are left out rather than cut short, and invisible letters are removed.
- A session name beginning with "-" can no longer be read as an option when a session is opened.
- **Phone page**: signing in from a real browser was refused. It works now.
- Typing into a session: Enter is pressed only when the text is in the input box itself and the
  session is still free; slow screens are waited for; text ending in ";" arrives whole.
- Pause and reboot, and Phone on/off, check that the terminal belongs to the session.
- Long answers are no longer cut at 600 letters.
- Files panel: one click previews, two open. Disabled main buttons look disabled in every theme.
- Opening a session: says so when Claude Code isn't found or the terminal closes at once; knows
  Ptyxis, Ghostty, Foot and GNOME Console; works when Switchboard was started inside tmux.
- A first start no longer offers to reopen sessions it never saw.

## 0.8.0

- **Goose, Qwen Code, Crush and Aider** join Claude, Codex and OpenCode in the list, search and
  reader. Their chats are only read. (Aider can only reopen a folder's newest chat.)
- **Live activity line**: what an open session is doing, for how long, and in which folder.
- **Files panel** in the chat: what a session made, with a preview, and Open with.
- **Pick up the next step**: when a session's last message says "Read this handover" or gives a
  `claude` command, one button starts it after your Yes. Any other command is only typed into a
  new terminal; it runs when you press Enter there.
- **Handovers you can see**: a strip at the top shows each one. A busy session is asked when it is
  free, and a failure offers Try again.
- Messages keep their line breaks, spaces and tabs.
- Greyed-out menu items are dim in every theme.
- Fixed: messages beginning with "<" were hidden (the search index is rebuilt once); an odd line in
  a file could stop the whole list loading; big moves froze the window; one device's wrong phone
  passcodes locked out the others; "Safe to retire?" checked only the first 200 files; new words
  weren't searchable without the helper; a handover could be lost if opening part 2 failed.

## 0.7.2

- **Hand over** is one window: "Do it all for me" (the session writes the handover, it is
  checked, part 2 opens) or a handover file you already have, with a note for part 2.
- The Size column shows the model too (not in Compact). The tool badge shows only under All.
- Tools that aren't installed are greyed out. "Tiny test sessions" is now "Very short sessions".
- Fixed: a folder move across drives that fails while cleaning up is put back whole; Settings
  kept in the Sidebar layout; a slow step's result appears in the chat when it arrives.

## 0.7.1

- Chat view and reader: steps in a row share one fold (Hidden, Folded or Shown in full), and
  any message can be minimised to one line, one at a time or all together.
- A coloured badge shows which tool each session belongs to.
- Sorting by Status: needs you, working, open, closed, then missing folders.
- The family scan runs with the summaries; what it finds waits in Needs you.

## 0.7.0

- **Codex and OpenCode** beside Claude: one list, a switch, search, reading, summaries, opening
  and starting. Their chats are only read; what works only with Claude refuses them.
- **Chat view**: an open session as a live, readable chat with a reply box. **Show in the Claude
  app** for phone-connected sessions.
- **Family tree**: part 2s and forks are linked as they happen; older links are suggested and
  you say yes or no.
- **Handovers**: more headings, a fresh session can check each one against the whole
  conversation, and part 2 can start from a handover file you already have.
- **Three layouts** (Appearance), a tidier menu, and a Bin icon that shows full or empty.
- **30 more themes** (51 in all), including paper-like ones; faint colours are made readable.
- "Spacious" is now "Detailed": a third line says what is waiting on you, or left to do.
- A folder move that fails half-way puts everything back.

## 0.6.1

- Needs you: "Answered and being checked" is at the top; a line says where each item went and
  what happens next; the envelope is now "Add to my to-do list", and an item is only hidden
  once it has really been saved there.
- Greyed-out menu options say why.
- The details panel is no longer cut off in a narrow window.

## 0.6.0

- **Phone page** (menu; off by default): a private page on your Tailscale network, with a
  passcode, that lists your sessions and what needs you, and opens them. It can't type into,
  delete or move anything.
- Only one message at a time is typed into a session.
- The list keeps the size, time and title of growing sessions up to date by itself.
- Usage totals no longer drop when a session is binned.

## 0.5.1

- **Second opinion** on an "I did it" check: a fresh session looks for proof without being
  told the first result. If it says not done, the item goes back on your list.
- **Voice set-up** (menu): finds the speech program and model, tests the microphone, and
  says if the recording is almost silent.
- The microphone button says so when a recording ends by itself.
- **Safer Bin and archive**: moves are copied whole, then swapped in, and everything is put
  back if one fails. A restore that stops part-way (a full disk, a crash) can be run again,
  and is never cleared away by the 30-day limit.
- Opening an archived session refreshes the list; Show opens a background session's own window.

## 0.5.0

- **Answers and proof** (Needs you): type an answer and it goes to the session that asked.
  "I did it" asks the session to look for proof: confirmed (with what it saw), not done
  (the item comes back) or can't be checked. Sent only when a session is open and free.
- **Answers inbox**: every open item in your to-do file, grouped by what it asks of you,
  with its default one click away. Answered items can be checked by a new Claude session.
- **Context meter**: how full each open session is (amber from 80%, red from 95%).
- **Hand over and continue**: a session writes a complete handover file, then part 2
  opens with the same folder, model, effort and permission mode.
- **Next message**: suggestions based on the session; you edit and send them. **Send one
  message to several** open sessions; busy ones are skipped and listed.
- **Voice input** (optional, offline whisper.cpp): a microphone by the message boxes.
- **Secrets hidden**: things shaped like keys and passwords are kept out of the search
  index and of what the summary model reads.
- **Crash banner** when several sessions close at the same moment, and **Safe to retire?**
  (right-click): facts about an old session before you bin it.

## 0.4.3

- **Archive and move its files** (right-click): moves a session's files out of Claude's
  folder into an archive folder (`archive_dir`, can be another drive), so it leaves
  Claude's own /resume list; it stays readable and searchable under Archived, and
  opening or Unarchive moves it back. "Archive (hide in Switchboard)" still just hides.
- Right-click menu: Move to Bin (delete) now sits above the archive options
- Fix: sidebar counts match the list (tiny sessions hidden from the list are no longer
  counted, so "Not sorted yet" shows what you'll actually see)
- Fix: sessions summarised before topic groups existed are now re-sorted (by
  "Summarise and sort every session" and by the background helper)

## 0.4.2

Fixes from a third Codex code review:
- Pause & reboot (and Phone on/off) treat a session that is running a command as
  working, so it waits instead of interrupting it
- Switching the local model to normal memory now also applies to the background
  helper (the setting is re-read whenever the model starts)
- The background helper keeps the "what's open" record up to date, so reopening
  after a reboot is right even if the window was closed
- The installer checks for python3-gi-cairo (needed for charts and theme swatches)
- Git worktrees, submodules and subfolders are recognised in the New session wizard

## 0.4.1

- The New button now carries the theme's accent colour (Open is a plain button)

## 0.4.0

- **Appearance window** (☰ → Appearance): every theme in a scrolling list with a colour
  strip, applied as you click (replaces the drop-down, which could scroll into empty
  space)
- **Layout density**: Compact (one line per session), Comfortable, Spacious
- **Size**: 70–150% for Switchboard only; Ctrl+= / Ctrl+− / Ctrl+0
- **Choose columns**: right-click a column heading; column widths are remembered
- **New session here** on right-click: the wizard opens on that session's folder
- **Run the local model in normal memory** (☰ menu or `own_server_device: "cpu"`):
  Switchboard's own model copy then uses no graphics memory at all
- Fix: Switchboard's own model server is found by what it is (program, model, port),
  so it is always stopped after 10 idle minutes, even if its PID file went missing

## 0.3.0

- **New session wizard** (New button or Ctrl+N), in four steps:
  - Where: recent project folders, or choose/create one; optional session name
  - How: model (your default, Opus, Sonnet, Haiku, Fable or any name), effort (low to
    max), permissions in plain words (ask, plan first, accept edits, auto, don't ask,
    bypass with a warning), Remote Control, ultracode
  - Extras: first message, extra folders, git worktree, Claude in Chrome, agent,
    extra instructions
  - Review: a plain summary and the exact command; copy it or save as a preset
  It remembers your last choices. Every value is checked and shell-quoted, and the
  first message is passed after `--` so it is never read as an option.

## 0.2.2

Fixes from a second Codex code review:
- Reopening a session whose old window is still open no longer fails (fresh tmux
  names), which also makes "cancel the reboot" reopen sessions reliably
- Only one copy of the optional local model server is ever started
- The background summariser keeps running if a session is moved or binned mid-way
- The daily digest and the reopen record are saved via unique temporary files
- A conversation that is both moved and shortened is fully re-indexed
- Automatic summaries wait until a session has been quiet, during backfill too
- Usage is counted on your local calendar day (Claude's timestamps are UTC); the
  search index rebuilds itself once to apply this

## 0.2.1

Fixes from an independent Codex code review:
- After Phone on/off, the status refresh no longer runs continuously (it ran on every
  idle moment and added another loop with each toggle)
- Opening straight to Today/Usage (or reopening on them) shows the page, not a blank
- The window and the background helper can't clash when saving files (unique
  temporary files; a lock around settings changes)
- Token totals survive moving a session to the Bin and back
- Conversations rewritten shorter are re-indexed for search
- The morning digest is written in the background, so alerts keep working meanwhile
- Pause & reboot records exactly the sessions it closes; cancelling the reboot
  reopens them
- Search and usage stay fresh on every refresh, even without the background helper

## 0.2.0

- 21 built-in themes (GitHub Light/Dark, One Dark, Dracula, Catppuccin Mocha/Latte,
  Tokyo Night, Nord, Gruvbox Dark/Light, Solarized Dark/Light, Monokai, Rosé Pine and
  Dawn, Everforest, Kanagawa, Night Owl, Ayu Light, Synthwave '84, High Contrast), or
  follow the desktop theme; the reader follows the theme too
- Readable status colours on light desktop themes
- A proper app icon (window, taskbar, menu, notifications), with PNG sizes for docks
- Security: tmux format characters in folder names are escaped (a crafted folder name
  could otherwise run a command); reader blocks all scripts and non-web links;
  Switchboard's data folders are private (0700); stricter process checks; Bin records
  are validated; notification text is escaped
- Fixes: no crash on machines without an NVIDIA card; balanced search highlighting;
  "needs you" alerts now say when Claude is asking a question

## 0.1.0 — first public release

- One window for every Claude Code session: status, search, sort, groups, favourites,
  rename, archive
- Background helper: alerts when a session needs you or finishes; keeps summaries and
  the search index fresh; writes a daily digest
- Local-model summaries (any OpenAI-compatible server): about / done / still to do /
  waiting on you / status / topic group
- Needs you page, Today digest, Usage page
- Reader with Markdown export; fork; move to folder; Bin with 30-day restore
- One-click resume with Remote Control; Phone on/off for running sessions
- Pause & reboot, with automatic reopen after login
