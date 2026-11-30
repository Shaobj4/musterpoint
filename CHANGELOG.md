# Changelog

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
