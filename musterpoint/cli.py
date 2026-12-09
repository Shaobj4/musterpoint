"""Command-line side of Musterpoint (musterpoint --list, --snapshot ...)."""

import json
import sys
import time

from .core import *          # noqa: F401,F403
from .core import __doc__ as DOC


# ---- command line ----------------------------------------------------------------

def cli():
    import signal
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)   # quiet when piped into head
    args = sys.argv[1:]
    # never just before you look in the Bin, or ask for something back
    gone = 0 if {"--restore", "--bin", "--empty-bin"} & set(args) else purge_old()
    if gone:
        print(f"(Bin: {gone} session(s) older than {BIN_DAYS} days deleted for good)")
    ids = [a for a in args if UUID.match(a)]
    if "--bin" in args:
        items = bin_items()
        print(f"{len(items)} in the Bin ({BIN})")
        for i in items:
            print(f"  {i['days_left']:4.0f} days left  {size_h(i['size']):>9}  "
                  f"{i['title'][:55]:55}  {i['id']}")
        return
    if "--restore" in args or "--empty-bin" in args:
        if "--empty-bin" in args:
            items = bin_items()
            # An "empty" that doesn't show what it empties is dangerous:
            # show the contents first, and only delete with --yes.
            if "--yes" not in args:
                print(f"The Bin holds {len(items)} session(s); nothing deleted. "
                      "Add --yes to delete these for good:")
                for i in items:
                    print(f"  {i['title'][:60]:60}  binned "
                          f"{time.strftime('%d %b %H:%M', time.localtime(i['deleted_at']))}")
                return
            ids = [i["id"] for i in items if not ids or i["id"] in ids]
        for sid in ids:
            ok, msg = (delete_forever if "--empty-bin" in args else restore)(sid)
            print(f"  {'✓' if ok else '✗'} {sid} — {msg}")
        return
    # these need no list of sessions, so they are quick even the first time
    if "--stop-watch" in args:
        from .watch import stop
        print(stop())
        return
    if "--stop-phone-page" in args:
        from . import phone
        if "--off" in args:
            phone.switch(False)
            phone.start_at_login(False)
        print(phone.stop())
        return
    sessions = all_sessions()
    live = live_sessions()
    by_id = {s["id"]: s for s in sessions}
    if "--snapshot" in args:
        rec = snapshot(live, sessions)
        if rec:
            print(f"Saved {len(rec['sessions'])} open sessions to {OPEN_SET}:")
            for x in rec["sessions"]:
                print(f"  {x['title'][:60]:60}  {short_dir(x['cwd'])}")
        else:
            print("No sessions open; nothing saved (the old list is kept).")
        return
    if "--digest" in args:
        ok, rec = make_digest(sessions)
        print(json.dumps(rec["digest"], indent=1) + f"\n({rec['model']}, {rec['seconds']} s, "
              f"{len(rec['sessions'])} sessions)" if ok else f"  ✗ {rec}")
        return
    if "--phone-page" in args:
        from .phone import main as phone_main
        phone_main()
        return
    if "--watch" in args:
        from .watch import main as watch_main
        watch_main()
        return
    if "--summarise" in args:
        for sid in ids:
            if sid not in by_id:
                print(f"  ✗ {sid} — no such session")
                continue
            print(f"Asking the local model about: {by_id[sid]['title'][:60]} …", flush=True)
            ok, rec = summarise(by_id[sid])
            print(json.dumps(rec["summary"], indent=1) + f"\n({rec['model']}, {rec['seconds']} s)"
                  if ok else f"  ✗ {rec}")
        return
    if "--autoreopen" in args:
        print(autoreopen(dry="--dry-run" in args))
        return
    if "--pause-plan" in args:
        for x in pause_plan(sessions):
            print(f"  {x['status']:8} {'📱' if x['remote'] else '  '} "
                  f"{'tmux' if x['tmux'] else 'tab '}  {x['title'][:50]:50} "
                  f"{('scratch ' + size_h(x['scratch'])) if x['scratch'] >= SCRATCH_WARN else ''}")
        print(f"Reboot allowed without a password: {can_reboot()}")
        return
    if "--move" in args:
        target = args[-1]
        for sid in ids:
            ok, msg = rehome(by_id[sid], target) if sid in by_id else (False, "no such session")
            print(f"  {'✓' if ok else '✗'} {sid} — {msg}")
        return
    if "--phone-on" in args or "--phone-off" in args:
        for sid in ids:
            ok, msg = set_remote(sid, "--phone-on" in args)
            print(f"  {'✓' if ok else '✗'} {sid} — {msg}")
        return
    if "--delete" in args:
        for sid in ids:
            if sid not in by_id:
                print(f"  ✗ {sid} — no such session")
                continue
            ok, msg = move_to_bin(by_id[sid])
            print(f"  {'✓' if ok else '✗'} {by_id[sid]['title'][:60]} — {msg}")
        return
    if "--reopen" in args:
        ids, how = before_reboot(sessions)
        ids = [i for i in ids if i not in live and i in by_id]
        print(f"Reopening {len(ids)} sessions — {how}")
        for i in ids:
            ok, msg = open_session(by_id[i], use_tmux=True if "--tmux" in args else None)
            print(f"  {'✓' if ok else '✗'} {by_id[i]['title'][:60]} — {msg}")
            time.sleep(0.8)
        return
    snapshot(live, sessions)
    show_all = "--all" in args
    for s in sessions:
        if is_small(s) and not show_all and s["id"] not in live:
            continue
        mark = "●" if s["id"] in live else " "
        rc = "📱" if live.get(s["id"], {}).get("remote") else "  "
        print(f"{mark}{rc} {ago(s['mtime']):>12}  {s['title'][:55]:55}  "
              f"{short_dir(s['cwd'])[:40]:40}  {s['id']}")
