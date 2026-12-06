"""walnut_rate.py: walnut-rate, played sessions for anyone with a Walnut PS3 (the walnut-rate package; docs/games/
SUITE.md "Played sessions", docs/GAMEDB.md "How a game is tested"). Python stdlib (and python3-pil for the
screenshots' JPEGs), run as the player, from a terminal of the desktop or from a PC (tools/gamedb/rate):

  walnut-rate list                      the games with a played test: installed or not, medal, sessions so far
  walnut-rate check [--close] [GAME]    is the console clean for a session? (bench/harness/cleancheck.py); with
                                        GAME, also whether that game has a played test and is installed
  walnut-rate play GAME [LAUNCHER] [--close] [--from-pc]
                                        the check, then the session exactly as session.sh runs it for us (fresh
                                        defaults, game mode, the recorder, screenshots), watched for interference
                                        (BENCH_WATCH=1), with the root reads through walnut-rate-helper
                                        (BENCH_ROOT_HELPER); then the form and a summary. --from-pc: started by
                                        tools/gamedb/rate start on a PC (systemd-run, no terminal): it waits up
                                        to FROM_PC_WAIT seconds for that SSH login to end, shows a refusal in a
                                        window on the TV, and the form is the large-type window
  walnut-rate export RUN DIR [--nick NAME] [--publish yes] [--yes] [--from-pc]
                                        the session as the folder a submission adds, DIR/submissions/<game>/<id>/:
                                        the run directory as tools/gamedb/import-run.py reads it (shots as JPEG),
                                        the check's record, submitter.toml; scrubbed of the console's user, host
                                        and addresses, checked by submission_check.py, its contents and sizes shown
                                        before anything is written; then the steps to send it from a PC's web
                                        browser (--from-pc: without them, tools/gamedb/rate fetch runs it)
  walnut-rate status                    the sessions on this console and what became of them (exported)

A session goes to GitHub from a PC: tools/gamedb/rate fetch in a clone of the repository, or the exported folder
uploaded in a web browser (the steps export prints). The console itself never talks to GitHub.

The package's tree (/usr/lib/walnut-rate): bench/ (harness/, lib/, games/<id>/: the same files make bench-push
copies to /var/tmp/bench for our own runs), evidence.py (tools/gamedb/'s: the scrub), submission_check.py
(tools/gamedb/'s: the check the pull request's workflow runs), walnut-rate-helper, version.
"""
import datetime
import getpass
import io
import json
import os
import pwd
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

LIB = Path(__file__).resolve().parent
BENCH = LIB / "bench"
HELPER = LIB / "walnut-rate-helper"
OUT = Path("/var/tmp/ps3-bench")
CATALOG = Path("/usr/share/walnut-games/catalog.json")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
RUN_RE = re.compile(r"^(?:ps3-bench-)?\d{8}T\d{6}Z-session-([a-z0-9][a-z0-9-]*)-([a-z0-9]+)$")   # ps3-bench.sh's names
LOG = "walnut-rate.log"         # in the run directory: what walnut-rate did with it (exports)
CHECK = "clean-check.txt"       # in the run directory: the check before the session (submission_check.EXTRA_FILES)
FROM_PC_WAIT = 30               # --from-pc: seconds to wait for the SSH login that started the session to end
NOTICE_SECONDS = 15 * 60        # --from-pc: a message on the TV closes by itself after this
UPLOAD_MAX = 100                # GitHub's web upload takes at most this many files at once

# The consent asked before a session leaves the console or the PC (walnut-rate export, tools/gamedb/rate fetch).
PUBLIC = ("A session you send is public. It goes to GitHub as a pull request, where anyone can read its files\n"
          "(the logs, the game's own settings, your answers, the screenshots). The commit's name and e-mail\n"
          "address and your GitHub account name show on it too. The session is published on walnut.nanobyte.dev\n"
          "under CC BY 4.0 (Creative Commons Attribution), credited to your nickname, or to \"a tester\" when you\n"
          "give none. If you ask us to remove it, we take it off the site and out of the repository's\n"
          "current files, but copies stay in the repository's history and in the pull request on GitHub.")


def _harness():
    for d in (BENCH / "harness", BENCH.parent / "tools" / "gamedb"):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))


def _evidence():
    _harness()
    if str(LIB) not in sys.path:
        sys.path.insert(0, str(LIB))
    import evidence
    return evidence


def _checker():
    """tools/gamedb/submission_check.py (the package's copy beside this file): the submission's names, limits and check"""
    _evidence()
    import submission_check
    return submission_check


def version():
    try:
        return (LIB / "version").read_text().strip()
    except OSError:
        return "dev"


# ---- list ------------------------------------------------------------------------------------------

def catalog(path=None):
    try:
        return {g["id"]: g for g in json.loads(Path(path or CATALOG).read_text())["games"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def installed(packages):
    """{package: True|False} from dpkg (None for all when dpkg can't be asked)"""
    if not packages:
        return {}
    try:
        p = subprocess.run(["dpkg-query", "-W", "-f", "${Package}\t${db:Status-Abbrev}\n"] + sorted(set(packages)),
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return {k: None for k in packages}
    st = dict(line.split("\t", 1) for line in p.stdout.splitlines() if "\t" in line)
    return {k: st.get(k, "").startswith("ii") for k in packages}


def games_list(bench=None, cat=None):
    """[(id, title, installed True|False|None, medal, sessions)] of the games with a played test and a recipe"""
    _harness()
    import games
    root = games.root()
    cat = catalog() if cat is None else cat
    ids = [g for g in games.dirs() if (root / g / "rating" / "test.toml").is_file()]
    inst = installed([p for g in ids for p in cat.get(g, {}).get("packages", [])[:1]])
    out = []
    for g in ids:
        c = cat.get(g, {})
        pk = c.get("packages", [])[:1]
        out.append((g, c.get("title", g), inst.get(pk[0]) if pk else None, (c.get("rating") or {}).get("medal") or "-",
                    sum(1 for t in c.get("tests", []) if t.get("kind") == "session")))
    return out


def cmd_list(args):
    rows = games_list()
    if not rows:
        print("walnut-rate: no games with a played test (the package's bench/games is empty?)")
        return 1
    w = max(len(r[0]) for r in rows)
    t = min(32, max(len(r[1]) for r in rows))
    print("%-*s  %-*s  %-9s  %-9s  %s" % (w, "GAME", t, "TITLE", "INSTALLED", "MEDAL", "SESSIONS"))
    for g, title, inst, medal, n in rows:
        print("%-*s  %-*s  %-9s  %-9s  %d" % (w, g, t, title[:t], {True: "yes", False: "no", None: "-"}[inst], medal, n))
    print("\nwalnut-rate play GAME  plays one (install it first: Walnut Games, or sudo apt install)")
    return 0


# ---- check -----------------------------------------------------------------------------------------

SSH_BLOCK = "an SSH login is open"      # cleancheck's words for another login
SSH_MASTER = ("an SSH login can be a shared connection that a PC keeps open (ControlMaster or ControlPersist in "
              "its SSH settings): on that PC, ssh -O exit USER@ADDRESS closes it")


def game_problems(game, rows=None):
    """[str] why GAME can't be played now: not a game id, no played test in this package, its package not installed
    (when the catalog names it and dpkg says so)"""
    if not ID_RE.match(game):
        return ["%r is not a game id (walnut-rate list shows them)" % game[:64]]
    rows = {r[0]: r for r in (games_list() if rows is None else rows)}
    if game not in rows:
        return ["%s has no played test (walnut-rate list shows the games that have one)" % game]
    if rows[game][2] is False:
        return ["%s is not installed: install it with Walnut Games (or sudo apt install), then start again" % game]
    return []


def run_check(close=False, out=sys.stdout, game=None):
    """(ready, the report) of the clean-system check, with GAME's problems as blocks when a game is named"""
    _harness()
    import cleancheck
    extra = [cleancheck.Finding("block", x) for x in (game_problems(game) if game else [])]
    again = lambda: cleancheck.check(os.getpid(), str(BENCH), str(HELPER), str(OUT)) + extra
    f = again()
    if close:
        f = cleancheck.close_and_check(f, again, out=out)
    if any(x.level == "block" and x.text.startswith(SSH_BLOCK) for x in f):
        f.append(cleancheck.Finding("note", SSH_MASTER))
    buf = io.StringIO()
    ready = cleancheck.report(f, buf)
    out.write(buf.getvalue())
    return ready, buf.getvalue()


def cmd_check(args):
    close = "--close" in args
    rest = [a for a in args if a != "--close"]
    if len(rest) > 1 or [a for a in rest if a.startswith("-")]:
        return usage()
    print("walnut-rate check: looking at the console (a few seconds)")
    ready, _ = run_check(close, game=rest[0] if rest else None)
    if not ready and not close:
        print("(walnut-rate check --close asks the windows and programs above to close)")
    return 0 if ready else 1


# ---- messages on the TV (--from-pc: no terminal) ----------------------------------------------------

def form_palette():
    """the form's colours (bench/harness/session-form.py's BG, TEXT, ACCENT), so a message looks like it; {} when
    the file can't be read"""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("session_form", BENCH / "harness" / "session-form.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return {k: getattr(m, k) for k in ("BG", "TEXT", "ACCENT")}
    except Exception:
        return {}


def tv_notice(text, seconds=NOTICE_SECONDS):
    """text in a large window on the desktop until OK (or seconds), for a session started from a PC; xmessage
    when Tk can't open one. Printed too (journalctl --user keeps it). True when a window was shown"""
    print(text, flush=True)
    if not os.environ.get("DISPLAY"):
        return False
    try:
        import tkinter as tk
        pal = form_palette()
        colours = {"bg": pal["BG"], "fg": pal["TEXT"]} if pal else {}
        root = tk.Tk()
        root.title("walnut-rate")
        if pal:
            root.configure(bg=pal["BG"])
        big = 22 if root.winfo_screenheight() >= 1000 else 15
        tk.Label(root, text=text, font=("DejaVu Sans", big), justify="left", wraplength=root.winfo_screenwidth() - 300,
                 **colours).pack(padx=48, pady=(36, 18))
        ok = tk.Button(root, text="OK", font=("DejaVu Sans", big, "bold"), command=root.destroy, padx=40,
                       **({"bg": pal["ACCENT"], "fg": pal["BG"]} if pal else {}))
        ok.pack(pady=(0, 36))
        for key in ("<Return>", "<KP_Enter>", "<Escape>"):
            root.bind(key, lambda e: root.destroy())
        root.update_idletasks()
        w, h = root.winfo_reqwidth(), root.winfo_reqheight()
        root.geometry("+%d+%d" % (max(0, (root.winfo_screenwidth() - w) // 2), max(0, (root.winfo_screenheight() - h) // 2)))
        root.attributes("-topmost", True)
        root.after(seconds * 1000, root.destroy)
        ok.focus_force()
        root.mainloop()
        return True
    except Exception:          # no tkinter, or no display it can open
        pass
    xm = shutil.which("xmessage")
    if not xm:
        return False
    try:
        subprocess.run([xm, "-center", "-timeout", str(seconds), "-buttons", "OK:0", text], timeout=seconds + 10,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return True


def ssh_logins_gone(wait=FROM_PC_WAIT):
    """--from-pc: wait up to `wait` seconds for every SSH login to end (the one that ran systemd-run is closing).
    True when none is left; False after the wait (the check then names what is left)"""
    _harness()
    import cleancheck
    end = time.monotonic() + wait
    while True:
        if not cleancheck.ssh_logins(cleancheck.proc_rows()):
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(1)


# ---- play ------------------------------------------------------------------------------------------

def session_env(run_file, ps3_bench):
    """the session's environment: the player's, without any harness switch of theirs, plus ours"""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("BENCH_", "SESSION_", "GALLIUM_HUD", "WALNUT_FORM")) and k != "PS3_BENCH"}
    env.update(BENCH_ROOT_HELPER=str(HELPER), BENCH_WATCH="1", SESSION_FORM="0", SESSION_RUN_FILE=str(run_file),
               PS3_BENCH=ps3_bench)
    return env


def kv(path):
    out = {}
    try:
        for line in Path(path).read_text(errors="replace").splitlines():
            k, _, v = line.partition("=")
            out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def minutes(s):
    try:
        s = float(s)
    except (TypeError, ValueError):
        return "?"
    return "%d min %02d s" % (s // 60, s % 60)


def summary(run, out=sys.stdout, from_pc=False):
    b = kv(Path(run) / "bench.txt")
    shots = [line for line in (Path(run) / "bench.txt").read_text(errors="replace").splitlines()
             if line.startswith(("shot=", "shot_mark="))] if (Path(run) / "bench.txt").exists() else []
    marks = sum(1 for s in shots if s.startswith("shot_mark="))
    p = lambda s="": print(s, file=out)
    p("== the session: %s, %s of play, ended: %s%s" % (b.get("game", "?"), minutes(b.get("play_seconds")),
                                                      b.get("ended", "?"), " (%s)" % b["ended_why"] if b.get("ended_why") else ""))
    rec = ["frame times" if (Path(run) / "hud").is_dir() else "no frame times (not a GL game?)",
           "%d screenshots (%d of yours)" % (len(shots), marks),
           "sound: %s audible dropouts" % b.get("xruns_audible", b.get("underruns", "?")),
           "the input devices" if (Path(run) / "input.tsv").exists() else "no input log"]
    p("   recorded: " + ", ".join(rec))
    p("   the form: " + ("saved" if (Path(run) / "session.toml").exists() else
                         "not saved (tools/gamedb/rate fetch asks it on the PC)" if from_pc else
                         "not saved (answer it later: python3 -I %s --terminal %s %s base)" %
                         (BENCH / "harness" / "session-form.py", run, b.get("game", "GAME"))))
    if b.get("interfered") == "1" or b.get("unexpected"):
        p("!! the session was disturbed and can't be rated: %s" %
          "; ".join(x for x in (b.get("interference"), b.get("unexpected") and "unexpected processes: " + b["unexpected"]) if x))
    if b.get("temp_stop") == "1" or (Path(run) / "THERMAL").exists():
        p("!! stopped by the temperature limit: let the PS3 cool down")
    p("   the run: %s" % run)
    if from_pc:
        p("next: on the PC, tools/gamedb/rate fetch brings the session over and commits it for a pull request")
    else:
        p("next: to send it, either run tools/gamedb/rate fetch on a PC with a clone of the repository (it fetches\n"
          "      the session over SSH), or write it to a USB stick for a web browser's upload:\n"
          "      walnut-rate export %s /media/$USER/STICK" % Path(run).name)
    return b


def cmd_play(args):
    close = "--close" in args
    from_pc = "--from-pc" in args
    args = [a for a in args if a not in ("--close", "--from-pc")]
    if not 1 <= len(args) <= 2 or [a for a in args if a.startswith("-")]:
        return usage()
    game = args[0]
    again = "start it again from the PC: tools/gamedb/rate start %s" % game if from_pc else \
        "walnut-rate play %s again" % game
    bad = game_problems(game)
    if bad:
        msg = "walnut-rate: %s" % bad[0]
        if from_pc:
            tv_notice("The session didn't start: %s." % bad[0])
        else:
            print(msg)
        return 2
    _harness()
    import cleancheck
    if from_pc and not ssh_logins_gone():
        print("walnut-rate: an SSH login is still open after %d s" % FROM_PC_WAIT)
    print("walnut-rate play %s: the check first (a few seconds)" % game)
    ready, record = run_check(close)
    if not ready:
        if from_pc:
            tv_notice("The session didn't start. The check found:\n\n%s\nFix this, then %s." % (record.rstrip(), again))
        else:
            print("walnut-rate: not starting; fix the above, then %s%s" % (again, "" if close else " (--close asks them to close)"))
        return 1
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    record = "# walnut-rate %s check before the session, %s\n%s" % (version(), stamp, record)
    print("\nThe game starts now. Play it normally and quit it from its own menu when you are done: there is no time\n"
          "limit (ten minutes or more is good). To show something (a glitch): Alt+F12 on the keyboard, or Select+Start\n"
          "on the gamepad, takes a screenshot. Don't use the console for anything else meanwhile, and no SSH: that\n"
          "spoils the session. The form follows %s when the game is over.\n" % ("on the TV" if from_pc else "here"))
    with tempfile.TemporaryDirectory(prefix="walnut-rate-") as tmp:
        rf = Path(tmp) / "run"
        cmd = [str(BENCH / "harness" / "session.sh"), game] + args[1:]
        rc = subprocess.call(cmd, env=session_env(rf, cleancheck.ps3_bench() or "ps3-bench.sh"))
        run = rf.read_text().strip() if rf.exists() else ""
    if not run or not Path(run).is_dir():
        msg = "the session made no run (session.sh exit %d; its log: ~/.cache/ps3-session/)" % rc
        if from_pc:
            tv_notice("Something went wrong: %s." % msg)
        else:
            print("walnut-rate: " + msg)
        return 1
    Path(run, CHECK).write_text(record)
    print()
    # the form: on the terminal it was typed in; from a PC, the large-type window on the TV (no terminal there)
    form = [sys.executable, "-I", str(BENCH / "harness" / "session-form.py")] + ([] if from_pc else ["--terminal"])
    subprocess.call(form + [run, game, "base"], stdin=subprocess.DEVNULL if from_pc else None)
    print()
    buf = io.StringIO()
    summary(run, buf, from_pc)
    print(buf.getvalue(), end="")
    if from_pc:
        tv_notice("The session is over and recorded. Press OK, then go back to the PC.\n\n" + buf.getvalue().rstrip())
    return 0


# ---- status ----------------------------------------------------------------------------------------

def runs(out_dir=None):
    d = Path(out_dir or OUT)
    return sorted((p for p in d.glob("*-session-*") if p.is_dir() and RUN_RE.match(p.name)), key=lambda p: p.name) \
        if d.is_dir() else []


def cmd_status(args):
    if args:
        return usage()
    rr = runs()
    if not rr:
        print("walnut-rate: no sessions on this console yet (walnut-rate play GAME)")
        return 0
    print("%-34s  %-14s  %-12s  %-6s  %-5s  %s" % ("RUN", "GAME", "PLAY", "ENDED", "FORM", "STATE"))
    for r in rr:
        b = kv(r / "bench.txt")
        state = []
        if b.get("interfered") == "1" or b.get("unexpected"):
            state.append("disturbed: not rated")
        exp = [line for line in (r / LOG).read_text(errors="replace").splitlines() if line.startswith("exported ")] \
            if (r / LOG).exists() else []
        state.append(exp[-1] if exp else "not exported")
        print("%-34s  %-14s  %-12s  %-6s  %-5s  %s" % (r.name, b.get("game", "?"), minutes(b.get("play_seconds")),
                                                     b.get("ended", "?"), "yes" if (r / "session.toml").exists() else "no",
                                                     "; ".join(x for x in state if x)))
    return 0


# ---- export ----------------------------------------------------------------------------------------
# A session leaves the console as one folder, submissions/<game>/<id>/ (tools/gamedb/submission_check.py: what it
# holds and what the check refuses), sent as a GitHub pull request to nanobyte-dev/walnut-linux that adds only that
# folder (no receiver of ours). export writes it to a directory: a USB stick for a web browser's upload, or a
# temporary directory that tools/gamedb/rate fetch copies to the PC (--from-pc) and commits there.

def resolve_run(name, out_dir=None):
    if name == "last":
        rr = runs(out_dir)
        return rr[-1] if rr else None
    p = Path(name)
    if not p.is_dir():
        p = Path(out_dir or OUT) / name
    return p if p.is_dir() and (p / "bench.txt").is_file() else None


def addresses():
    """the console's own IP addresses (iproute2), loopback left out"""
    try:
        p = subprocess.run(["ip", "-o", "addr", "show"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return set()
    out = set()
    for m in re.finditer(r"\binet6?\s+([0-9a-fA-F.:]+)(?:/\d+)?", p.stdout):
        a = m[1]
        if a not in ("127.0.0.1", "::1") and not a.startswith("127."):
            out.add(a)
    return out


def run_words(run):
    """the words the run's structure is made of: bench.txt's keys and the versions file's package names. A user
    or host named like one of them is left as it is (scrubbing it would break the record)"""
    read = lambda n: (Path(run) / n).read_bytes() if (Path(run) / n).is_file() else b""
    return _checker().run_words(read("bench.txt"), read("versions"))


def console_identity(run=None):
    """(users, hosts, home, left): what the scrub replaces, made from the console itself: the player's login and
    full name, the host name, every address of this machine; home the player's home directory; left the
    names left as they are (submission_check.GENERIC, or a word of the run's structure: run_words)"""
    pw = pwd.getpwuid(os.getuid())
    users = {pw.pw_name, getpass.getuser(), pw.pw_gecos.split(",")[0].strip()}
    hn = socket.gethostname()
    hosts = {hn, hn.split(".")[0]}
    try:
        hosts.add(Path("/etc/hostname").read_text().strip())
    except OSError:
        pass
    voc = run_words(run) if run else set()
    generic = _checker().GENERIC
    left = set()

    def keep(names):
        out = set()
        for x in names:
            if not x or len(x) < 3:
                continue
            if x.lower() in generic or x.lower() in voc:
                left.add(x)
                continue
            out.add(x)
        return out
    users, hosts = keep(users), keep(hosts) | addresses()
    return tuple(sorted(users)), tuple(sorted(hosts)), str(Path.home()), sorted(left)


def scrub_text(text, ident, home=None):
    ev = _evidence()
    if home and not home.startswith("/home/") and home not in ("/", ""):
        text = text.replace(home.rstrip("/") + "/", "~/").replace(home.rstrip("/"), "~")
    return ev.scrub(text, ident)


def xwd_rgb(src):
    """(width, height, RGB bytes) of an X window dump (xwd: 24 or 32 bits per pixel TrueColor, either byte order);
    stdlib only. Raises ValueError for any other kind"""
    data = Path(src).read_bytes()
    if len(data) < 100:
        raise ValueError("%s: too short for an xwd" % src)
    h = struct.unpack(">25I", data[:100])
    hsize, version, fmt, w, ht = h[0], h[1], h[2], h[4], h[5]
    byte_order, bpp, bpl, vclass = h[7], h[11], h[12], h[13]
    masks, ncolors = h[14:17], h[19]
    if version != 7 or fmt != 2 or bpp not in (24, 32) or vclass not in (4, 5) or not w or not ht:
        raise ValueError("%s: an xwd this can't read (version %d, format %d, %d bpp, visual class %d)" %
                         (src, version, fmt, bpp, vclass))
    off = hsize + 12 * ncolors
    n = bpp // 8
    if len(data) < off + bpl * ht or bpl < w * n:
        raise ValueError("%s: truncated" % src)
    idx = []
    for m in masks:
        sh = (m & -m).bit_length() - 1
        if m >> sh != 0xff or sh % 8:
            raise ValueError("%s: colour masks %s aren't whole bytes" % (src, [hex(x) for x in masks]))
        idx.append(sh // 8 if byte_order == 0 else n - 1 - sh // 8)
    img = data[off:off + bpl * ht]
    if bpl != w * n:
        img = b"".join(img[y * bpl:y * bpl + w * n] for y in range(ht))
    rgb = bytearray(w * ht * 3)
    for c in range(3):
        rgb[c::3] = img[idx[c]::n]
    return w, ht, bytes(rgb)


def xwd_to_png(src, dst, level=6):
    """an X window dump as a PNG (stdlib only); (width, height). Raises ValueError for a kind xwd_rgb can't read"""
    w, ht, rgb = xwd_rgb(src)
    row = w * 3
    raw = b"".join(b"\0" + rgb[y * row:(y + 1) * row] for y in range(ht))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, ht, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(raw, level)) + chunk(b"IEND", b"")
    Path(dst).write_bytes(png)
    return w, ht


SCALES = (1.0, 0.75, 0.5, 0.35)     # the screenshots made smaller until they fit submission_check.SHOTS_MAX


def shot_jpeg(src, dst, scale=1.0):
    """a screenshot (xwd, PNG or JPEG) as a JPEG at evidence.py's quality (SHOT_QUALITY), scale times its size; no
    metadata. A JPEG at full size is copied as it is"""
    src = Path(src)
    if scale == 1.0 and src.suffix == ".jpg":
        shutil.copyfile(src, dst)
        return
    try:
        from PIL import Image
    except ImportError:
        raise ValueError("python3-pil is missing (sudo apt install python3-pil): the screenshots go as JPEG")
    if src.suffix == ".xwd":
        w, h, rgb = xwd_rgb(src)
        im = Image.frombytes("RGB", (w, h), rgb)
    else:
        with Image.open(src) as f:
            im = f.convert("RGB")
    if scale < 1.0:
        im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
    im.save(dst, "JPEG", quality=int(_evidence().SHOT_QUALITY), optimize=True)


def shot_files(run):
    """the run's screenshots as bench.txt lists them (shot= and shot_mark=): [the file as recorded, relative]"""
    out = []
    for line in (Path(run) / "bench.txt").read_text(errors="replace").splitlines():
        if line.startswith(("shot=", "shot_mark=")):
            parts = line.split("=", 1)[1].split(":")
            if len(parts) >= 2 and parts[1] and ".." not in parts[1].split("/") and not parts[1].startswith("/"):
                out.append(parts[1])
    return list(dict.fromkeys(out))


def plan_bundle(run):
    """[(rel, kind, source)] of what goes into the folder: kind text (scrubbed) or shot (as JPEG, shots/<name>.jpg)"""
    ev = _evidence()
    run = Path(run)
    rels = [r for r in ev.RAW_FILES + _checker().EXTRA_FILES if (run / r).is_file()]
    for g in ev.RAW_GLOBS:
        rels += sorted(str(f.relative_to(run)) for f in run.glob(g) if f.is_file())
    out, total = [], 0
    for r in dict.fromkeys(rels):
        data = (run / r).read_bytes()
        if len(data) <= ev.RAW_MAX and ev.is_text(data):
            out.append((r, "text", run / r))
    fresh = run / "fresh-home"
    for f in sorted(fresh.rglob("*")) if fresh.is_dir() else []:
        if f.is_file() and not f.is_symlink():
            data = f.read_bytes()
            if len(data) <= ev.FRESH_MAX and ev.is_text(data) and total + len(data) <= ev.FRESH_TOTAL:
                total += len(data)
                out.append((str(f.relative_to(run)), "text", f))
    for rel in shot_files(run):
        p = run / rel
        for c in (p, p.with_suffix(".png"), p.with_suffix(".jpg")):
            if c.is_file() and not c.is_symlink():
                out.append((str(Path(rel).with_suffix(".jpg")), "shot", c))
                break
    return out


def ask(prompt, default=""):
    try:
        a = input(prompt).strip()
    except EOFError:
        return default
    return a or default


def human(n):
    for u in ("B", "KB", "MB"):
        if n < 1024 or u == "MB":
            return ("%d %s" % (n, u)) if u == "B" else "%.1f %s" % (n, u)
        n /= 1024


def submitter_toml(nick, run, game, sid):
    ev = _evidence()
    return ev.toml_text({"nickname": nick, "publish": True, "walnut_rate": version(), "exported": now_stamp(),
                         "run": run, "game": game, "id": sid},
                        ["walnut-rate: who played this session and what they allow (docs/GAMEDB.md \"How a game is tested\")",
                         "nickname: the name the site credits (empty: \"a tester\"); publish: the tester agrees that",
                         "the session's numbers, answers and screenshots are published on walnut.nanobyte.dev"])


def submission_id(run, fresh=False):
    """the session's submission id (submission_check.ID_RE: its date and six random letters or digits), kept in the
    run's walnut-rate.log so every export of the same run names the same folder"""
    if not fresh:
        try:
            for line in reversed((Path(run) / LOG).read_text(errors="replace").splitlines()):
                m = re.match(r"^id (\S+)$", line)
                if m and _checker().ID_RE.match(m[1]):
                    return m[1]
        except OSError:
            pass
    m = re.search(r"(\d{4})(\d{2})(\d{2})T\d{6}Z", Path(run).name)
    day = "%s-%s-%s" % m.groups() if m else datetime.date.today().isoformat()
    import secrets
    sid = day + "-" + "".join(secrets.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(6))
    log_run(Path(run), "id " + sid)
    return sid


def build_folder(run, dest, ident, home, nick, sid, progress=None):
    """the submission's files under dest (submissions/<game>/<id>/): text scrubbed, the shots as JPEG (smaller
    until they fit submission_check.SHOTS_MAX), submitter.toml. Returns ([(rel, size)], [problems]); a problem
    (something the scrub left, a picture that can't be read) means nothing may be written or sent"""
    ev, sc = _evidence(), _checker()
    run, dest = Path(run), Path(dest)
    files, problems = [], []
    plan = plan_bundle(run)
    for rel, kind, src in plan:
        if kind != "text":
            continue
        text = src.read_bytes().decode("utf-8", "surrogateescape")
        if rel.startswith("fresh-home/"):       # the game's settings: a saved login or password blanked, some files left out
            text = ev.fresh_scrub(rel[len("fresh-home/"):], text)
            if text is None:
                continue
        orel = scrub_text(rel, ident, home)
        out = dest / orel
        out.parent.mkdir(parents=True, exist_ok=True)
        text = scrub_text(text, ident, home)
        for what, m in ev.leftovers(text, ident):
            problems.append("%s: %s left (%r)" % (orel, what, m))
        if home and home not in ("/", "") and home in text:
            problems.append("%s: the home directory left" % orel)
        out.write_bytes(text.encode("utf-8", "surrogateescape"))
        files.append((orel, out.stat().st_size))
    shots = [(rel, src) for rel, kind, src in plan if kind == "shot"]
    for scale in SCALES:
        made, total = [], 0
        for i, (rel, src) in enumerate(shots):
            if progress:
                progress("  the screenshots as JPEG%s: %d of %d" % ("" if scale == 1.0 else " at %d%%" % (scale * 100),
                                                                  i + 1, len(shots)))
            out = dest / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            try:
                shot_jpeg(src, out, scale)
            except (ValueError, OSError) as e:
                problems.append("%s: %s" % (rel, e))
                continue
            made.append((rel, out.stat().st_size))
            total += made[-1][1]
        if total <= sc.SHOTS_MAX or problems:
            break
    files += made
    if total > sc.SHOTS_MAX:
        problems.append("the screenshots are %s even at %d%% of their size, at most %s" %
                        (human(total), SCALES[-1] * 100, human(sc.SHOTS_MAX)))
    b = kv(run / "bench.txt")
    (dest / sc.SUBMITTER).write_text(submitter_toml(nick, run.name, b.get("game", ""), sid))
    files.append((sc.SUBMITTER, (dest / sc.SUBMITTER).stat().st_size))
    for what, m in ev.leftovers((dest / sc.SUBMITTER).read_text(), ident):
        problems.append("submitter.toml: %s (%r): leave it out of the nickname" % (what, m))
    return files, problems


def bundle_args(args, npos, flags=()):
    """(positional, {--nick, --publish}, {flag: bool}) of export's arguments; None: usage"""
    opts = {"--nick": None, "--publish": None}
    on = {f: f in args for f in ("--yes",) + tuple(flags)}
    args = [a for a in args if a not in on]
    pos = []
    while args:
        a = args.pop(0)
        if a in opts:
            if not args:
                return None
            opts[a] = args.pop(0)
        elif a.startswith("--"):
            return None
        else:
            pos.append(a)
    return (pos, opts, on) if len(pos) in npos else None


def session_run(name):
    """the run directory of a played session, or None after saying why"""
    run = resolve_run(name)
    if not run:
        print("walnut-rate: no run %r (walnut-rate status lists them; `last` is the newest)" % name)
        return None
    b = kv(run / "bench.txt")
    if b.get("kind") != "session":
        print("walnut-rate: %s is not a played session" % run.name)
        return None
    if not ID_RE.match(b.get("game", "")):
        print("walnut-rate: %s names no game" % run.name)
        return None
    if b.get("interfered") == "1" or b.get("unexpected"):
        print("!! this session was disturbed (%s): it can't be rated, but it can still show us a problem" %
              (b.get("interference") or "unexpected processes: " + b.get("unexpected", "")))
    return run


NICK_MAX = 40          # submission_check.SUBMITTER_KEYS' nickname


def nickname_problem(nick):
    """why the nickname can't be used, or None (the PC's tools/gamedb/rate asks the same)"""
    if len(nick) > NICK_MAX or any(ord(c) < 32 or 127 <= ord(c) < 160 for c in nick):
        return "the nickname: at most %d characters on one line" % NICK_MAX
    return None


def submitter_answers(opts):
    """(nickname, yes to publishing) from the options, else asked on the terminal; None: not allowed or too long"""
    interactive = sys.stdin.isatty()
    nick = opts["--nick"] if opts["--nick"] is not None else (
        ask("A nickname to credit you with on the site (Enter: none, the site says \"a tester\"): ") if interactive else "")
    if nickname_problem(nick):
        print("walnut-rate: " + nickname_problem(nick))
        return None
    pub = opts["--publish"]
    if pub is None:
        print(PUBLIC)
        pub = ask("Do you agree? [y/N] ", "n") if interactive else "no"
    if pub.lower() not in ("y", "yes"):
        print("walnut-rate: a session is only sent with your yes to publishing it; nothing written")
        return None
    return nick, True


def games_exist():
    """submission_check's game_exists for the games this package has played tests of"""
    _harness()
    import games
    return lambda g: (games.root() / g / "rating" / "test.toml").is_file()


def stage_folder(run, stage, nick, sid):
    """the submission staged as stage/submissions/<game>/<id>/, checked by submission_check and listed for the
    tester; (the folder, [(rel, size)]), or None when the scrub left something or the check refuses it"""
    sc = _checker()
    users, hosts, home, left = console_identity(run)
    game = kv(run / "bench.txt").get("game", "")
    dest = Path(stage) / sc.TOP / game / sid
    dest.mkdir(parents=True)
    print("walnut-rate: preparing %s" % run.name)
    files, problems = build_folder(run, dest, (users, hosts), home, nick, sid,
                                   progress=lambda s: print(s, end="\r", flush=True))
    print()
    for x in problems:
        print("!! " + x)
    if problems:
        print("walnut-rate: the folder isn't right (above); nothing written or sent")
        return None
    try:
        sc.check_folder(dest, games_exist())
    except sc.Refused as e:
        for r in e.reasons:
            print("!! " + r)
        print("walnut-rate: the submission check refuses it (above); nothing written or sent")
        return None
    total = sum(s for _, s in files)
    print("\nThe submission %s/%s/%s/: %d files, %s" % (sc.TOP, game, sid, len(files), human(total)))
    for rel, s in sorted(files):
        print("  %9s  %s" % (human(s), rel))
    print("Scrubbed out of every text file: your user name%s, the host name, this console's addresses, MAC and "
          "LAN addresses, home directories. The submission check passes." % ("s" if len(users) > 1 else ""))
    if left:
        print("Left as they are (words of the logs themselves): %s" % ", ".join(left))
    print("submitter.toml: nickname %r, publish yes" % nick)
    return dest, files


def log_run(run, line):
    try:
        with open(Path(run) / LOG, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def now_stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stage_root(run):
    return run.parent if os.access(run.parent, os.W_OK) else Path(tempfile.gettempdir())


def cmd_export(args):
    a = bundle_args(args, (2,), ("--from-pc",))
    if not a:
        return usage()
    (name, dest_dir), opts, on = a
    run = session_run(name)
    if not run:
        return 2
    dest_dir = Path(dest_dir)
    if not dest_dir.is_dir():
        print("walnut-rate: %s is not a directory (a USB stick's, for example)" % dest_dir)
        return 2
    ans = submitter_answers(opts)
    if not ans:
        return 2
    sid = submission_id(run)
    with tempfile.TemporaryDirectory(prefix=".walnut-rate-export-", dir=stage_root(run)) as stage:
        st = stage_folder(run, stage, ans[0], sid)
        if st is None:
            return 1
        folder, files = st
        rel = folder.relative_to(stage)
        dest = dest_dir / rel
        total = sum(s for _, s in files)
        free = shutil.disk_usage(dest_dir).free
        if free < total + (1 << 20):
            print("walnut-rate: only %s free in %s" % (human(free), dest_dir))
            return 1
        if dest.exists():
            print("(%s exists: it will be replaced)" % dest)
        if not on["--yes"] and not (sys.stdin.isatty() and ask("Write it to %s? [y/N] " % dest_dir, "n").lower()
                                    in ("y", "yes")):
            print("walnut-rate: nothing written")
            return 1
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.parent / ("." + dest.name + ".part")
        shutil.rmtree(part, ignore_errors=True)
        shutil.copytree(folder, part)
        if dest.exists():
            shutil.rmtree(dest)
        os.rename(part, dest)
    log_run(run, "exported %s to %s (%d bytes)%s" % (now_stamp(), dest, total, " for a PC" if on["--from-pc"] else ""))
    if on["--from-pc"]:
        print("walnut-rate: the folder is ready for the PC (%s, %d files)." % (human(total), len(files)))
        return 0
    print("walnut-rate: wrote %s (%s, %d files)." % (dest, human(total), len(files)))
    print(browser_steps(rel, len(files)))
    return 0


def browser_steps(rel, nfiles):
    """how to send an exported folder from a PC's web browser (no git, no developer setup), numbered"""
    repo = _checker().REPO
    many = ("\n     That is more than GitHub takes at once, so this session can't go this way: send it with git\n"
            "     from a PC instead (tools/gamedb/rate fetch, https://walnut.nanobyte.dev/gamedb/help/)."
            if nfiles > UPLOAD_MAX else "")
    return ("To send it from a PC with a web browser:\n"
            "  1. Take the USB stick to the PC and sign in to github.com (a free account is enough).\n"
            "  2. Open https://github.com/%s and press Fork, then Create fork.\n"
            "  3. In your fork, press Add file, then Upload files, and drag the stick's submissions folder onto the\n"
            "     page (only this session may be in it). GitHub keeps the folders inside it. It takes up to %d\n"
            "     files at once; this session has %d.%s\n"
            "  4. Under the files, choose \"Create a new branch for this commit and start a pull request\", press\n"
            "     Propose changes, then Create pull request.\n"
            "The pull request must add only the folder %s/ and nothing else.\n"
            "Two checks run on it: \"walnut: validate submission\" must pass, and \"submission: import, don't\n"
            "merge\" is red on purpose (the maintainer imports a session instead of merging the pull request)."
            % (repo, UPLOAD_MAX, nfiles, many, rel))


def usage():
    print(__doc__.split("\n\n")[1].rstrip(), file=sys.stderr)
    return 2


COMMANDS = {"list": cmd_list, "check": cmd_check, "play": cmd_play, "export": cmd_export, "status": cmd_status}


def main(argv):
    if not argv or argv[0] not in COMMANDS:
        return usage()
    if argv[0] != "list" and os.geteuid() == 0:
        print("walnut-rate: run it as the player, not as root")
        return 2
    try:
        return COMMANDS[argv[0]](argv[1:])
    except KeyboardInterrupt:
        print("\nwalnut-rate: stopped")
        return 130
