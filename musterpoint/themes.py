"""Colour themes for Musterpoint, from the most popular editor and terminal themes.

"System" (the default) follows your desktop theme. Every other theme repaints
Musterpoint's own windows only; the rest of your desktop is untouched. Colours are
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
    "GitHub Dark Dimmed": dict(kind="dark", bg="#22272e", bg2="#2d333b", fg="#adbac7", dim="#768390", accent="#539bf5", border="#444c56", green="#57ab5a", purple="#b083f0", amber="#c69026", red="#f47067"),
    "One Light": dict(kind="light", bg="#fafafa", bg2="#f0f0f1", fg="#383a42", dim="#6b6d77", accent="#4078f2", border="#d4d4d6", green="#3d7f3c", purple="#a626a4", amber="#986801", red="#ca3b2e"),
    "Catppuccin Frappé": dict(kind="dark", bg="#303446", bg2="#292c3c", fg="#c6d0f5", dim="#a5adce", accent="#8caaee", border="#51576d", green="#a6d189", purple="#ca9ee6", amber="#e5c890", red="#e78284"),
    "Catppuccin Macchiato": dict(kind="dark", bg="#24273a", bg2="#1e2030", fg="#cad3f5", dim="#a5adcb", accent="#8aadf4", border="#494d64", green="#a6da95", purple="#c6a0f6", amber="#eed49f", red="#ed8796"),
    "Tokyo Night Storm": dict(kind="dark", bg="#24283b", bg2="#1f2335", fg="#c0caf5", dim="#8c95be", accent="#7aa2f7", border="#414868", green="#9ece6a", purple="#bb9af7", amber="#e0af68", red="#f7768e"),
    "Tokyo Night Day": dict(kind="light", bg="#e1e2e7", bg2="#d0d5e3", fg="#3760bf", dim="#6172b0", accent="#2e7de9", border="#a8aecb", green="#587539", purple="#9854f1", amber="#8c6c3e", red="#c64343"),
    "Rosé Pine Moon": dict(kind="dark", bg="#232136", bg2="#2a273f", fg="#e0def4", dim="#908caa", accent="#c4a7e7", border="#44415a", green="#9ccfd8", purple="#c4a7e7", amber="#f6c177", red="#eb6f92"),
    "Ayu Dark": dict(kind="dark", bg="#0b0e14", bg2="#131721", fg="#bfbdb6", dim="#7d8590", accent="#e6b450", border="#2d3640", green="#7fd962", purple="#d2a6ff", amber="#ffb454", red="#f07178"),
    "Ayu Mirage": dict(kind="dark", bg="#1f2430", bg2="#242936", fg="#cccac2", dim="#8a919e", accent="#ffcc66", border="#3d4455", green="#87d96c", purple="#dfbfff", amber="#ffad66", red="#f28779"),
    "Everforest Light": dict(kind="light", bg="#fdf6e3", bg2="#f4f0d9", fg="#4d5960", dim="#708089", accent="#5f8a00", border="#d8d3ba", green="#5f7f00", purple="#b0518d", amber="#a87400", red="#d0413e"),
    "Shades of Purple": dict(kind="dark", bg="#2d2b55", bg2="#1e1e3f", fg="#ffffff", dim="#a599e9", accent="#fad000", border="#4d4b8a", green="#3ad900", purple="#b362ff", amber="#ff9d00", red="#ff628c"),
    "Moonlight": dict(kind="dark", bg="#222436", bg2="#1e2030", fg="#c8d3f5", dim="#828bb8", accent="#82aaff", border="#3b4261", green="#c3e88d", purple="#c099ff", amber="#ffc777", red="#ff757f"),
    "Palenight": dict(kind="dark", bg="#292d3e", bg2="#222635", fg="#d0d5ea", dim="#8a91b8", accent="#82aaff", border="#444a66", green="#c3e88d", purple="#c792ea", amber="#ffcb6b", red="#f07178"),
    "Cobalt2": dict(kind="dark", bg="#193549", bg2="#15232d", fg="#ffffff", dim="#8fb3cc", accent="#ffc600", border="#2f5674", green="#3ad900", purple="#fb94ff", amber="#ff9d00", red="#ff628c"),
    "Poimandres": dict(kind="dark", bg="#1b1e28", bg2="#171922", fg="#e4f0fb", dim="#8a92b2", accent="#add7ff", border="#303340", green="#5de4c7", purple="#a390ff", amber="#fffac2", red="#d0679d"),
    "Vesper": dict(kind="dark", bg="#101010", bg2="#1a1a1a", fg="#ffffff", dim="#a0a0a0", accent="#ffc799", border="#343434", green="#99ffe4", purple="#c9a0ff", amber="#ffc799", red="#ff8080"),
    "Flexoki Dark": dict(kind="dark", bg="#100f0f", bg2="#1c1b1a", fg="#cecdc3", dim="#878580", accent="#4385be", border="#403e3c", green="#879a39", purple="#8b7ec8", amber="#d0a215", red="#d14d41"),
    "Flexoki Light": dict(kind="light", bg="#fffcf0", bg2="#f2f0e5", fg="#100f0f", dim="#6f6e69", accent="#205ea6", border="#cecdc3", green="#66800b", purple="#5e409d", amber="#8e6b01", red="#af3029"),
    "Material Ocean": dict(kind="dark", bg="#0f111a", bg2="#161925", fg="#b8bfd8", dim="#7a83a8", accent="#84ffff", border="#30364d", green="#c3e88d", purple="#c792ea", amber="#ffcb6b", red="#f07178"),
    "Monokai Pro": dict(kind="dark", bg="#2d2a2e", bg2="#221f22", fg="#fcfcfa", dim="#a6a2a7", accent="#ffd866", border="#4a464c", green="#a9dc76", purple="#ab9df2", amber="#fc9867", red="#ff6188"),
    "Nightfox": dict(kind="dark", bg="#192330", bg2="#131a24", fg="#cdcecf", dim="#8693a8", accent="#719cd6", border="#39506d", green="#81b29a", purple="#9d79d6", amber="#dbc074", red="#c94f6d"),
    "Horizon": dict(kind="dark", bg="#1c1e26", bg2="#232530", fg="#d5d8da", dim="#8d93a5", accent="#e95678", border="#3b3f52", green="#29d398", purple="#b877db", amber="#fab795", red="#e95678"),
    "Oxocarbon": dict(kind="dark", bg="#161616", bg2="#262626", fg="#f2f4f8", dim="#9aa0a8", accent="#78a9ff", border="#444444", green="#42be65", purple="#be95ff", amber="#ffe97b", red="#ee5396"),
    "Panda": dict(kind="dark", bg="#292a2b", bg2="#242526", fg="#e6e6e6", dim="#a3a6a8", accent="#19f9d8", border="#474a4c", green="#19f9d8", purple="#b084eb", amber="#ffb86c", red="#ff4b82"),
    "Newspaper": dict(kind="light", bg="#e3dac6", bg2="#d8cdb5", fg="#262320", dim="#655d50", accent="#8a3324", border="#bfb297", green="#3f6a2c", purple="#6a4583", amber="#8a5a00", red="#a02c20"),
    "Parchment": dict(kind="light", bg="#d8c8a4", bg2="#ccba92", fg="#2e2415", dim="#665639", accent="#7a4a12", border="#b09c72", green="#43641f", purple="#694070", amber="#825000", red="#972c1c"),
    "Sepia": dict(kind="light", bg="#cbb795", bg2="#bfa983", fg="#2a1f12", dim="#594a33", accent="#6f3f14", border="#a08a64", green="#36561c", purple="#5c3a6b", amber="#744600", red="#8a2418"),
    "Kraft Paper": dict(kind="light", bg="#bea684", bg2="#b29873", fg="#231a10", dim="#4d3f2c", accent="#5b2f12", border="#927a57", green="#2c4b18", purple="#4f3160", amber="#633b00", red="#7a1d14"),
    "Evening Linen": dict(kind="light", bg="#cdc5b8", bg2="#c0b7a8", fg="#25262a", dim="#565550", accent="#2f5f78", border="#a39a8a", green="#2f5f34", purple="#5d4580", amber="#7a5200", red="#97302a"),
    "Stone": dict(kind="light", bg="#b9b6ae", bg2="#adaaa1", fg="#1f2022", dim="#4a4a47", accent="#2c4f6e", border="#8f8c84", green="#28502d", purple="#4f3c70", amber="#654400", red="#7d2420"),
}

SYSTEM = "System (follow my desktop)"


def _lum(h):
    v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]


def contrast(a, b):
    x, y = sorted((_lum(a), _lum(b)))
    return (y + 0.05) / (x + 0.05)


def on_accent(t):
    """The text colour that is easiest to read on the accent colour."""
    return max((t["bg"], t["fg"], "#ffffff", "#111111"), key=lambda c: contrast(c, t["accent"]))


def _readable(t):
    """Nudge faint colours (towards black on light themes, white on dark) until they can
    be read on both backgrounds. Most themes are untouched."""
    end = 0 if t["kind"] == "light" else 255
    for k, need in (("fg", 4.5), ("dim", 3.2), ("green", 2.8), ("amber", 2.8), ("purple", 2.8),
                    ("red", 2.8), ("accent", 2.2)):
        for _ in range(60):
            if min(contrast(t[k], t["bg"]), contrast(t[k], t["bg2"])) >= need:
                break
            c = [int(t[k][n:n + 2], 16) for n in (1, 3, 5)]
            t[k] = "#" + "".join(f"{round(x + (end - x) * 0.06):02x}" for x in c)


for _t in THEMES.values():
    _readable(_t)


def theme_css(t):
    """GTK CSS that repaints Musterpoint's windows in theme t."""
    c = dict(t, sel=on_accent(t), onred=max(("#ffffff", "#111111"), key=lambda x: contrast(x, t["red"])))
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
button.destructive-action {{ background: {red}; color: {onred}; border-color: {red}; }}
button.suggested-action:disabled, button.destructive-action:disabled {{ background: {bg2};
    color: {dim}; border-color: {border}; }}
headerbar button {{ background: transparent; border-color: transparent; }}
headerbar button:hover {{ background: {border}; }}
headerbar button.suggested-action {{ background: {accent}; color: {sel}; }}
headerbar button.suggested-action:disabled {{ background: {bg2}; color: {dim}; }}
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
tooltip, tooltip.background, tooltip.background.csd {{ background: {fg}; color: {bg};
    border: 1px solid {border}; border-radius: 6px; box-shadow: none; text-shadow: none; opacity: 1; }}
tooltip decoration {{ background: transparent; box-shadow: none; }}
.sb-load.sb-hot, .sb-load.sb-hot label {{ color: {red}; }}
.sb-perm {{ border: 2px solid {amber}; border-radius: 8px; padding: 8px; background-color: {bg2}; }}
.sb-textbox {{ border: 1px solid {border}; border-radius: 6px; background-color: {bg2}; }}
.sb-textbox textview, .sb-textbox textview text, textview.sb-textbox, textview.sb-textbox text {{
    background-color: {bg2}; color: {fg}; }}
tooltip *, tooltip label {{ color: {bg}; background: transparent; text-shadow: none; opacity: 1; }}
menuitem, modelbutton {{ color: {fg}; text-shadow: none; }}
menuitem:hover, modelbutton:hover {{ background-color: {accent}; color: {sel}; }}
menuitem:disabled, menuitem:disabled label, menuitem:disabled:hover, menuitem accelerator,
modelbutton:disabled, modelbutton:disabled label {{ color: {dim}; text-shadow: none;
    background-color: transparent; opacity: 1; }}
menu separator {{ background-color: {border}; }}
infobar, infobar.info, infobar revealer > box {{ background-color: {accent}; color: {sel};
    border: none; }}
infobar button {{ background: transparent; color: {sel}; border-color: {sel}; }}
checkbutton check, radiobutton radio {{ background: {bg2}; border-color: {dim}; }}
checkbutton check:checked, radiobutton radio:checked {{ background: {accent}; color: {sel};
    border-color: {accent}; }}
scrollbar {{ background: transparent; }}
scrollbar slider {{ background: {border}; }}
.sb-side {{ background-color: {bg2}; }}
.sb-nav row:selected {{ background-color: {accent}; color: {sel}; }}
""".format(**c)
