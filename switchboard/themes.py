"""Colour themes for Switchboard, from the most popular editor and terminal themes.

"System" (the default) follows your desktop theme. Every other theme repaints
Switchboard's own windows only; the rest of your desktop is untouched. Colours are
each theme's official palette.

Each theme: kind (dark/light), bg (main background), bg2 (sidebar, header, cards),
fg (text), dim (secondary text), accent (selection, main button), border,
green (open / done), purple (on your phone), amber (needs you), red (delete).
"""

THEMES = {
    "GitHub Dark":       dict(kind="dark",  bg="#0d1117", bg2="#161b22", fg="#e6edf3", dim="#8b949e", accent="#2f81f7", border="#30363d", green="#3fb950", purple="#a371f7", amber="#d29922", red="#f85149"),
    "GitHub Light":      dict(kind="light", bg="#ffffff", bg2="#f6f8fa", fg="#1f2328", dim="#656d76", accent="#0969da", border="#d0d7de", green="#1a7f37", purple="#8250df", amber="#9a6700", red="#cf222e"),
    "One Dark":          dict(kind="dark",  bg="#282c34", bg2="#21252b", fg="#abb2bf", dim="#7f848e", accent="#61afef", border="#3e4451", green="#98c379", purple="#c678dd", amber="#e5c07b", red="#e06c75"),
    "Dracula":           dict(kind="dark",  bg="#282a36", bg2="#21222c", fg="#f8f8f2", dim="#6272a4", accent="#bd93f9", border="#44475a", green="#50fa7b", purple="#ff79c6", amber="#f1fa8c", red="#ff5555"),
    "Catppuccin Mocha":  dict(kind="dark",  bg="#1e1e2e", bg2="#181825", fg="#cdd6f4", dim="#9399b2", accent="#cba6f7", border="#313244", green="#a6e3a1", purple="#f5c2e7", amber="#f9e2af", red="#f38ba8"),
    "Catppuccin Latte":  dict(kind="light", bg="#eff1f5", bg2="#e6e9ef", fg="#4c4f69", dim="#7c7f93", accent="#8839ef", border="#ccd0da", green="#40a02b", purple="#ea76cb", amber="#df8e1d", red="#d20f39"),
    "Tokyo Night":       dict(kind="dark",  bg="#1a1b26", bg2="#16161e", fg="#c0caf5", dim="#565f89", accent="#7aa2f7", border="#292e42", green="#9ece6a", purple="#bb9af7", amber="#e0af68", red="#f7768e"),
    "Nord":              dict(kind="dark",  bg="#2e3440", bg2="#3b4252", fg="#eceff4", dim="#a3abbd", accent="#88c0d0", border="#434c5e", green="#a3be8c", purple="#b48ead", amber="#ebcb8b", red="#bf616a"),
    "Gruvbox Dark":      dict(kind="dark",  bg="#282828", bg2="#1d2021", fg="#ebdbb2", dim="#a89984", accent="#d79921", border="#3c3836", green="#b8bb26", purple="#d3869b", amber="#fabd2f", red="#fb4934"),
    "Gruvbox Light":     dict(kind="light", bg="#fbf1c7", bg2="#f2e5bc", fg="#3c3836", dim="#7c6f64", accent="#076678", border="#d5c4a1", green="#79740e", purple="#8f3f71", amber="#b57614", red="#9d0006"),
    "Solarized Dark":    dict(kind="dark",  bg="#002b36", bg2="#073642", fg="#93a1a1", dim="#657b83", accent="#268bd2", border="#0a4a59", green="#859900", purple="#6c71c4", amber="#b58900", red="#dc322f"),
    "Solarized Light":   dict(kind="light", bg="#fdf6e3", bg2="#eee8d5", fg="#586e75", dim="#93a1a1", accent="#268bd2", border="#e0d8c0", green="#859900", purple="#6c71c4", amber="#b58900", red="#dc322f"),
    "Monokai":           dict(kind="dark",  bg="#272822", bg2="#1e1f1c", fg="#f8f8f2", dim="#75715e", accent="#66d9ef", border="#3e3d32", green="#a6e22e", purple="#ae81ff", amber="#e6db74", red="#f92672"),
    "Rosé Pine":         dict(kind="dark",  bg="#191724", bg2="#1f1d2e", fg="#e0def4", dim="#908caa", accent="#c4a7e7", border="#26233a", green="#9ccfd8", purple="#c4a7e7", amber="#f6c177", red="#eb6f92"),
    "Rosé Pine Dawn":    dict(kind="light", bg="#faf4ed", bg2="#fffaf3", fg="#575279", dim="#797593", accent="#907aa9", border="#dfdad9", green="#56949f", purple="#907aa9", amber="#ea9d34", red="#b4637a"),
    "Everforest":        dict(kind="dark",  bg="#2d353b", bg2="#232a2e", fg="#d3c6aa", dim="#859289", accent="#a7c080", border="#3d484d", green="#a7c080", purple="#d699b6", amber="#dbbc7f", red="#e67e80"),
    "Kanagawa":          dict(kind="dark",  bg="#1f1f28", bg2="#16161d", fg="#dcd7ba", dim="#727169", accent="#7e9cd8", border="#2a2a37", green="#98bb6c", purple="#957fb8", amber="#e6c384", red="#e82424"),
    "Night Owl":         dict(kind="dark",  bg="#011627", bg2="#01111d", fg="#d6deeb", dim="#637777", accent="#82aaff", border="#1d3b53", green="#addb67", purple="#c792ea", amber="#ffcb8b", red="#ef5350"),
    "Ayu Light":         dict(kind="light", bg="#fcfcfc", bg2="#f3f4f5", fg="#5c6166", dim="#8a9199", accent="#ff9940", border="#e7e8e9", green="#86b300", purple="#a37acc", amber="#f2ae49", red="#e65050"),
    "Synthwave '84":     dict(kind="dark",  bg="#262335", bg2="#241b2f", fg="#ffffff", dim="#848bbd", accent="#ff7edb", border="#34294f", green="#72f1b8", purple="#ff7edb", amber="#fede5d", red="#fe4450"),
    "High Contrast":     dict(kind="dark",  bg="#000000", bg2="#0a0a0a", fg="#ffffff", dim="#d0d0d0", accent="#ffd700", border="#ffffff", green="#00ff7f", purple="#ff66ff", amber="#ffd700", red="#ff4040"),
}

SYSTEM = "System (follow my desktop)"


def _lum(hexcol):
    h = hexcol.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.299 * r + 0.587 * g + 0.114 * b


def on_accent(t):
    """Text colour that reads on the accent colour."""
    return t["bg"] if _lum(t["accent"]) > 0.55 else "#ffffff"


def theme_css(t):
    """GTK CSS that repaints Switchboard's windows in theme t."""
    c = dict(t, sel=on_accent(t))
    return """
@define-color theme_bg_color {bg};
@define-color theme_fg_color {fg};
@define-color theme_base_color {bg};
@define-color theme_text_color {fg};
@define-color theme_selected_bg_color {accent};
@define-color theme_selected_fg_color {sel};
window, window.background, dialog, .background, messagedialog .dialog-action-box {{
    background-color: {bg}; color: {fg}; }}
headerbar, .titlebar {{ background: {bg2}; color: {fg}; border-color: {border};
    box-shadow: none; background-image: none; }}
headerbar .title {{ color: {fg}; }}
headerbar .subtitle {{ color: {dim}; }}
label {{ color: inherit; }}
button {{ background: {bg2}; background-image: none; color: {fg}; border-color: {border};
    box-shadow: none; text-shadow: none; -gtk-icon-shadow: none; }}
button:hover {{ background: {border}; }}
button:disabled {{ color: {dim}; }}
button.suggested-action {{ background: {accent}; color: {sel}; border-color: {accent}; }}
button.destructive-action {{ background: {red}; color: #ffffff; border-color: {red}; }}
headerbar button {{ background: transparent; border-color: transparent; }}
headerbar button:hover {{ background: {border}; }}
headerbar button.suggested-action {{ background: {accent}; color: {sel}; }}
treeview.view, textview, textview text, list, scrolledwindow viewport, iconview {{
    background-color: {bg}; color: {fg}; }}
treeview.view:selected, treeview.view:selected:focus, list row:selected {{
    background-color: {accent}; color: {sel}; }}
treeview.view header button {{ background: {bg2}; color: {dim}; border-color: {border}; }}
entry, spinbutton {{ background: {bg2}; color: {fg}; border-color: {border}; box-shadow: none; }}
entry selection {{ background: {accent}; color: {sel}; }}
paned > separator {{ background: {border}; }}
popover, popover.background, menu, .menu, .context-menu {{ background-color: {bg2};
    color: {fg}; border-color: {border}; }}
menuitem:hover, modelbutton:hover {{ background-color: {accent}; color: {sel}; }}
infobar, infobar.info, infobar revealer > box {{ background-color: {accent}; color: {sel};
    border: none; }}
infobar button {{ background: transparent; color: {sel}; border-color: {sel}; }}
checkbutton check, radiobutton radio {{ background: {bg2}; border-color: {dim}; }}
checkbutton check:checked {{ background: {accent}; color: {sel}; }}
scrollbar {{ background: transparent; }}
scrollbar slider {{ background: {border}; }}
tooltip, tooltip.background {{ background: {bg2}; color: {fg}; }}
.sb-side {{ background-color: {bg2}; }}
.sb-nav row:selected {{ background-color: {accent}; color: {sel}; }}
""".format(**c)
