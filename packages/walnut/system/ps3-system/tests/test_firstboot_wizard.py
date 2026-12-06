#!/usr/bin/env python3
"""walnut-firstboot's steps on a fake root (tools/run-tests.sh suite ps3-firstboot): a stand-in whiptail answers
from a queue and stand-ins for the programs that change the system record what they were asked, so the dry run
applies everything to the fake root. The keyboard step first (setupcon before the password; without setupcon a
notice), Back and Esc at every prompt, the time zone from zone.tab, the clock after it, SSH off unless asked, the
values' rules (a value holding a newline is refused), and the image side of it in system/image/customize.sh.
  python3 -I packages/walnut/system/ps3-system/tests/test_firstboot_wizard.py"""
import json, os, re, shutil, subprocess, sys, tempfile, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SBIN = HERE.parent / "files" / "sbin"
FIRSTBOOT = str(SBIN / "walnut-firstboot")
UNIT = HERE.parent / "debian" / "ps3-system.walnut-firstboot.service"
REPO = HERE.parents[4]
CUSTOMIZE = REPO / "system" / "image" / "customize.sh"
PACKAGES_TXT = REPO / "system" / "image" / "packages.txt"
PW = "-e Zy#yz\\%\u00e9 "          # y, z, a symbol, a backslash and %, an accent, a leading - and a trailing space

# whiptail: logs each call, answers the input boxes, menus and yes/no from the queue (msgbox and infobox: OK, no
# answer used). The answer goes to stderr, as whiptail's does.
FAKE_WHIPTAIL = r'''
import json, os, sys
a = sys.argv[1:]
kinds = ("--msgbox", "--infobox", "--inputbox", "--passwordbox", "--menu", "--yesno")
k = next(i for i, x in enumerate(a) if x in kinds)
kind, text = a[k][2:], a[k + 1]
opts = a[:k]
title = opts[opts.index("--title") + 1] if "--title" in opts else ""
ev = {"who": "whiptail", "kind": kind, "title": title, "text": text, "opts": opts}
if kind == "menu":
    rest = a[k + 5:]
    ev["tags"] = rest[0::2]
    ev["items"] = rest[1::2]
    ev["default"] = opts[opts.index("--default-item") + 1] if "--default-item" in opts else ""
elif kind == "inputbox":
    ev["default"] = a[k + 4] if len(a) > k + 4 else ""
def log(ev):
    with open(os.environ["FB_LOG"], "a") as f:
        f.write(json.dumps(ev) + "\n")
if kind in ("msgbox", "infobox"):
    log(ev)
    sys.exit(0)
q = os.environ["FB_WT_QUEUE"]
with open(q) as f:
    queue = json.load(f)
if not queue:
    ev["error"] = "queue empty"
    log(ev)
    sys.exit(98)
rc, answer = queue.pop(0)
with open(q, "w") as f:
    json.dump(queue, f)
ev["rc"], ev["answer"] = rc, answer
if kind == "menu" and rc == 0 and answer not in ev["tags"]:
    ev["error"] = "answer not offered"
    log(ev)
    sys.exit(97)
log(ev)
sys.stderr.write(answer)
sys.exit(rc)
'''
# the programs that change the system: each logs its arguments (and what it needs to show: chpasswd its input,
# setupcon the keyboard file it would read and whether the old cache is still there, date its TZ). FB_FAIL_<name>
# makes one fail, FB_SIG_<name> stops the setup there (SIGTERM to the process group, as systemd's stop does);
# with FB_ACCOUNTS, useradd and userdel change the fake root's passwd as the real ones do (useradd also when it fails
# afterwards: a home directory that can't be made)
STAND_IN = r'''#!/bin/bash
n=${0##*/}
extra=""
last=${!#}
case $n in
chpasswd) extra=$(cat; echo .) ;;
setupcon) extra="$(grep -h '^XKB' "$WALNUT_FB_ROOT/etc/default/keyboard" | paste -sd' ') cache=$(ls "$WALNUT_FB_ROOT"/etc/console-setup/ 2>/dev/null | grep -c 'kmap')" ;;
date) extra="TZ=${TZ:-}" ;;
useradd) extra="pending=$(cat "$WALNUT_FB_ROOT/var/lib/walnut/firstboot-account" 2>/dev/null)"
	[ -z "${FB_ACCOUNTS:-}" ] || echo "$last:x:1000:1000::/home/$last:/bin/bash" >> "$WALNUT_FB_ROOT/etc/passwd" ;;
userdel) [ -z "${FB_ACCOUNTS:-}" ] || { grep -v "^$last:" "$WALNUT_FB_ROOT/etc/passwd" > "$WALNUT_FB_ROOT/etc/passwd.new"; mv "$WALNUT_FB_ROOT/etc/passwd.new" "$WALNUT_FB_ROOT/etc/passwd"; } ;;
esac
X="$extra" python3 -I -c 'import json, os, sys; open(os.environ["FB_LOG"], "a").write(json.dumps({"who": "tool", "argv": sys.argv[1:], "extra": os.environ["X"]}) + "\n")' "$n" "$@"
s=FB_SIG_$n
[ -z "${!s:-}" ] || kill -TERM 0
v=FB_FAIL_$n
[ -z "${!v:-}" ] || exit 1
exit 0
'''
HASH = "$6$abcdefgh$KQeXafAQAaOoKTevphVU215RvJdgzyfASRasIOuh12hO8u0r1bGW92ZnTmC9IjsiQ8VPiTXBiZF49dFL1U4wX/"   # openssl passwd -6
TOOLS = ("useradd", "userdel", "chpasswd", "hostnamectl", "hostname", "timedatectl", "systemctl", "date", "setupcon", "udevadm")

ZONE_TAB = """# tzdb timezone descriptions (a few)
#codes\tcoordinates\tTZ\tcomments
DE\t+5230+01322\tEurope/Berlin\tmost of Germany
GB\t+513030-0000731\tEurope/London
FR\t+4852+00220\tEurope/Paris
US\t+404251-0740023\tAmerica/New_York\tEastern (most areas)
AR\t-3436-05827\tAmerica/Argentina/Buenos_Aires\tBuenos Aires (BA, CF)
JP\t+353916+1394441\tAsia/Tokyo
XX\t+0000+00000\tEurope/Atlantis\ta zone this zoneinfo lacks
"""
ZONES = ("Etc/UTC", "Europe/Berlin", "Europe/London", "Europe/Paris", "America/New_York", "America/Argentina/Buenos_Aires",
         "Asia/Tokyo")
EVDEV_LST = """! model
  pc105           Generic 105-key PC

! layout
  us              English (US)
  gb              English (UK)
  de              German
  fr              French
  es              Spanish
  it              Italian
  ch              German (Switzerland)
  ru              Russian

! variant
  intl            us: English (US, intl., with dead keys)
  nodeadkeys      de: German (no dead keys)
  T3              de: German (T3)
  fr              ch: French (Switzerland)
  de_nodeadkeys   ch: German (Switzerland, no dead keys)

! option
  grp             Switching to another layout
"""
STALE_CACHE = "etc/console-setup/cached_UTF-8_del.kmap.gz"

# The prompts of a run with every step, and their answers (kind, title, answer)
HAPPY = [
    ("menu", "Walnut setup: keyboard", [0, "de"]),
    ("inputbox", "Your account", [0, "bob"]),
    ("passwordbox", "Your password", [0, PW]),
    ("passwordbox", "Your password", [0, PW]),
    ("inputbox", "Computer name", [0, "box"]),
    ("menu", "Time zone", [0, "Europe"]),
    ("menu", "Time zone", [0, "Berlin"]),
    ("menu", "SSH", [0, "no"]),
]
# Back from prompt N shows prompt BACK_TO[N] next (the step before; the first step shows itself; the second password
# box returns to the first, the city list to the region list)
BACK_TO = {0: 0, 1: 0, 2: 1, 3: 2, 4: 2, 5: 4, 6: 5, 7: 5}


def zone_bytes(name):
    host = Path("/usr/share/zoneinfo") / name
    return host.read_bytes() if host.is_file() else b"TZif2" + b"\0" * 40


class Base(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="fbw-test-"))
        self.root = self.t / "root"
        r = self.root
        for d in ("boot", "etc/walnut", "etc/default", "etc/console-setup", "var/lib/walnut", "run", "tmp",
                  "usr/share/X11/xkb/rules"):
            (r / d).mkdir(parents=True)
        (r / "etc/passwd").write_text("root:x:0:0:root:/root:/bin/bash\ndaemon:x:1:1::/:/usr/sbin/nologin\n"
                                      "messagebus:x:100:101::/nonexistent:/usr/sbin/nologin\n"
                                      "sshd:x:101:65534::/run/sshd:/usr/sbin/nologin\n")
        (r / "etc/group").write_text("root:x:0:\nsudo:x:27:\naudio:x:29:\nvideo:x:44:\nrender:x:105:\ninput:x:104:\n"
                                     "messagebus:x:101:\n")
        (r / "etc/hosts").write_text("127.0.0.1\tlocalhost\n127.0.1.1\twalnut\n")
        (r / "etc/hostname").write_text("walnut\n")
        (r / "etc/timezone").write_text("Etc/UTC\n")
        (r / "etc/default/keyboard").write_text('XKBMODEL="pc105"\nXKBLAYOUT="us"\nXKBVARIANT=""\nXKBOPTIONS=""\n')
        (r / "etc/default/ps3-desktop").write_text("# The user that gets the desktop on tty1\nPS3_DESKTOP_USER=\n")
        (r / STALE_CACHE).write_bytes(b"old us keymap")
        (r / "usr/share/X11/xkb/rules/evdev.lst").write_text(EVDEV_LST)
        zi = r / "usr/share/zoneinfo"
        for z in ZONES:
            (zi / z).parent.mkdir(parents=True, exist_ok=True)
            (zi / z).write_bytes(zone_bytes(z))
        os.symlink("Etc/UTC", zi / "UTC")
        (zi / "zone.tab").write_text(ZONE_TAB)
        (zi / "leapseconds").write_text("# not a zone\n")
        self.bin = self.t / "bin"
        self.bin.mkdir()
        wt = self.bin / "whiptail"
        wt.write_text("#!%s -I\n%s" % (sys.executable, FAKE_WHIPTAIL))
        wt.chmod(0o755)
        for n in TOOLS:
            p = self.bin / n
            p.write_text(STAND_IN)
            p.chmod(0o755)
        self.ps3dc = self.t / "ps3dc"
        self.ps3dc.mkdir()
        self.log = self.t / "log"
        self.queue = self.t / "queue"

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def run_wiz(self, answers, env=None, ok=True, extra=(), force=True):
        self.log.write_text("")
        self.queue.write_text(json.dumps([list(a) for a in answers]))
        e = dict(os.environ, DRY_RUN="1", WALNUT_FB_ROOT=str(self.root), WALNUT_FB_BIN=str(self.bin),
                 WALNUT_FB_UI="whiptail", WALNUT_FB_PS3DC_DIR=str(self.ps3dc), WALNUT_FB_TRUST_UID=str(os.getuid()),
                 FB_LOG=str(self.log), FB_WT_QUEUE=str(self.queue), TERM="dumb", LANG="C.UTF-8")
        e.pop("PRESEED_FILE", None)
        e.update(env or {})
        p = subprocess.run(["bash", FIRSTBOOT, "--dry-run", *(["--force"] if force else []), *extra], stdin=subprocess.DEVNULL,
                           env=e, capture_output=True, text=True, timeout=120, start_new_session=True)
        self.events = [json.loads(l) for l in self.log.read_text().splitlines() if l.strip()]
        if ok:
            self.assertEqual(p.returncode, 0, p.stderr + p.stdout + "\n" + self.dump())
            self.assertEqual(json.loads(self.queue.read_text()), [], "answers left over\n" + self.dump())
        return p

    def dump(self):
        return "\n".join(json.dumps(ev)[:200] for ev in self.events)

    def prompts(self):
        """(kind, title) of every whiptail call that takes an answer"""
        return [(ev["kind"], ev["title"]) for ev in self.events if ev["who"] == "whiptail" and ev["kind"] not in ("msgbox", "infobox")]

    def msgs(self):
        return [ev for ev in self.events if ev["who"] == "whiptail" and ev["kind"] == "msgbox"]

    def tool(self, name):
        return [ev for ev in self.events if ev["who"] == "tool" and ev["argv"][0] == name]

    def index(self, pred):
        return next(i for i, ev in enumerate(self.events) if pred(ev))

    def happy(self, **change):
        out = [list(a) for _, _, a in HAPPY]
        for i, ans in change.items():
            out[int(i[1:])] = ans
        return out


class Order(Base):
    def test_every_step_in_order_and_applied(self):
        p = self.run_wiz(self.happy())
        self.assertEqual(self.prompts(), [(k, t) for k, t, _ in HAPPY])
        first = self.events[0]
        self.assertIn("--nocancel", first["opts"])                           # the first step has no Back button
        self.assertIn("Welcome to Walnut", first["text"])
        self.assertEqual(first["tags"], ["us", "gb", "de", "fr", "es", "it", "other"])
        for ev in self.events[1:]:
            if ev["who"] == "whiptail" and ev["kind"] in ("inputbox", "passwordbox", "menu"):
                self.assertIn("Back", ev["opts"], ev)                          # every later step can go back
        self.assertEqual(self.tool("useradd")[0]["argv"][1:], ["-m", "-s", "/bin/bash", "-G", "sudo,video,render,audio,input", "bob"])
        self.assertEqual(self.tool("useradd")[0]["extra"], "pending=bob")      # named for the next boot first
        self.assertFalse((self.root / "var/lib/walnut/firstboot-account").exists())
        self.assertEqual(self.tool("chpasswd")[0]["extra"], "bob:%s\n." % PW)
        self.assertEqual((self.root / "etc/hostname").read_text(), "box\n")
        self.assertEqual((self.root / "etc/hosts").read_text(), "127.0.0.1\tlocalhost\n127.0.1.1\tbox\n")
        self.assertEqual((self.root / "etc/timezone").read_text(), "Europe/Berlin\n")
        self.assertEqual(os.readlink(self.root / "etc/localtime"), "/usr/share/zoneinfo/Europe/Berlin")
        self.assertEqual((self.root / "etc/default/ps3-desktop").read_text(),
                         "# The user that gets the desktop on tty1\nPS3_DESKTOP_USER=bob\n")
        self.assertTrue((self.root / "var/lib/walnut/firstboot-done").exists())
        self.assertEqual([ev["argv"][1:] for ev in self.tool("systemctl")],
                         [["disable", "--now", "ssh.service"], ["disable", "--now", "ssh.socket"], ["daemon-reload"], ["--no-block", "restart", "getty@tty1.service"]])
        self.assertIn("Keyboard: de", p.stdout)
        self.assertEqual(self.tool("date"), [])                               # the clock is not behind: not asked, not set

    def test_the_password_with_y_z_and_symbols_reaches_chpasswd_whole(self):
        for pw in (PW, "yzYZ!@#$^&*()", "-n", "a:b:c"):
            self.run_wiz(self.happy(p2=[0, pw], p3=[0, pw]))
            got = self.tool("chpasswd")
            self.assertEqual(len(got), 1)
            self.assertEqual(got[0]["extra"], "bob:%s\n." % pw, pw)

    def test_the_unit_waits_for_console_setup(self):
        text = UNIT.read_text()
        after = " ".join(l.split("=", 1)[1] for l in text.splitlines() if l.startswith("After="))
        self.assertIn("console-setup.service", after.split())
        self.assertIn("keyboard-setup.service", after.split())


class Back(Base):
    def go_back(self, k, rc):
        answers = self.happy()
        seq = answers[:k] + [[rc, ""]] + answers[BACK_TO[k]:]
        self.run_wiz(seq)
        want = [(kd, t) for kd, t, _ in HAPPY]
        self.assertEqual(self.prompts(), want[:k + 1] + want[BACK_TO[k]:], "prompt %d, status %d" % (k, rc))
        self.assertEqual(self.tool("chpasswd")[0]["extra"], "bob:%s\n." % PW)
        self.assertEqual(len(self.tool("useradd")), 1)
        self.assertTrue((self.root / "var/lib/walnut/firstboot-done").exists())

    def test_back_and_esc_at_every_prompt_go_back_a_step(self):
        for k in range(len(HAPPY)):
            for rc in (1, 255):
                with self.subTest(prompt=k, status=rc):
                    self.go_back(k, rc)

    def test_esc_on_the_first_step_shows_it_again_and_never_ends_without_a_user(self):
        self.run_wiz([[255, ""]] * 5 + [[1, ""]] * 2 + self.happy())
        self.assertEqual([t for _, t in self.prompts()[:8]], ["Walnut setup: keyboard"] * 8)
        self.assertEqual(len(self.tool("useradd")), 1)

    def test_ssh_is_a_menu_off_by_default_and_on_turns_it_on(self):
        self.run_wiz(self.happy())
        ssh = [ev for ev in self.events if ev.get("title") == "SSH"][0]
        self.assertEqual((ssh["kind"], ssh["tags"], ssh["default"]), ("menu", ["no", "yes"], "no"))
        self.run_wiz(self.happy(p7=[0, "yes"]))
        self.assertIn(["enable", "--now", "ssh.service"], [ev["argv"][1:] for ev in self.tool("systemctl")])

    def test_a_whiptail_that_keeps_failing_on_the_first_step_hands_over_to_text_prompts(self):
        # 30 Esc in a row on the first screen is not a person: the text prompts take over, and with no one at a
        # terminal the setup stops (it runs again at the next boot) instead of looping for ever
        p = self.run_wiz([[255, ""]] * 30, ok=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn("no answer", p.stderr)
        self.assertEqual(self.tool("useradd"), [])


class Keyboard(Base):
    def test_the_layout_is_written_and_on_the_console_before_the_password(self):
        self.run_wiz(self.happy())
        kb = (self.root / "etc/default/keyboard").read_text()
        self.assertIn('XKBLAYOUT="de"\n', kb)
        self.assertIn('XKBVARIANT=""\n', kb)
        self.assertIn('XKBMODEL="pc105"\n', kb)
        sc = self.tool("setupcon")
        self.assertEqual(len(sc), 1)
        self.assertEqual(sc[0]["argv"][1:], ["--force", "--save", "-k"])
        self.assertIn('XKBLAYOUT="de"', sc[0]["extra"])                       # the file was written first
        self.assertIn("cache=0", sc[0]["extra"])                              # the old us cache went first
        i_setupcon = self.index(lambda ev: ev["who"] == "tool" and ev["argv"][0] == "setupcon")
        i_pw = self.index(lambda ev: ev.get("kind") == "passwordbox")
        self.assertLess(i_setupcon, i_pw)
        self.assertEqual(self.msgs(), [])                                    # no notice: the console switched
        trig = self.tool("udevadm")                                          # X reads the keyboards' udev properties
        self.assertEqual(trig[0]["argv"][1:], ["trigger", "--action=change", "--subsystem-match=input", "--property-match=ID_INPUT_KEY=1"])
        self.assertEqual(trig[1]["argv"][1:], ["settle", "--timeout=10"])
        self.assertLess(self.index(lambda ev: ev.get("argv", [""])[0] == "udevadm"),
                        self.index(lambda ev: ev.get("argv", ["", ""])[1:2] == ["daemon-reload"]))

    def test_the_password_prompt_names_the_layout(self):
        self.run_wiz(self.happy())
        pw = [ev for ev in self.events if ev.get("kind") == "passwordbox"][0]
        self.assertIn("Keyboard: German.", pw["text"])

    def test_without_setupcon_the_file_is_written_and_a_notice_says_the_screen_stays_us(self):
        (self.bin / "setupcon").unlink()
        self.run_wiz(self.happy())
        self.assertIn('XKBLAYOUT="de"\n', (self.root / "etc/default/keyboard").read_text())
        self.assertEqual(self.tool("setupcon"), [])
        notes = self.msgs()
        self.assertEqual(len(notes), 1)
        self.assertIn("work as on a US keyboard", notes[0]["text"])
        self.assertEqual(len(self.tool("udevadm")), 2)                        # the desktop still gets German

    def test_without_setupcon_us_needs_no_notice(self):
        (self.bin / "setupcon").unlink()
        self.run_wiz(self.happy(p0=[0, "us"]))
        self.assertEqual(self.msgs(), [])

    def test_a_failing_setupcon_gives_the_notice(self):
        self.run_wiz(self.happy(), env={"FB_FAIL_setupcon": "1"})
        self.assertEqual(len(self.msgs()), 1)

    def test_uk_writes_gb(self):
        self.run_wiz(self.happy(p0=[0, "gb"]))
        self.assertIn('XKBLAYOUT="gb"\n', (self.root / "etc/default/keyboard").read_text())

    def test_another_layout_and_its_variant(self):
        a = self.happy()
        self.run_wiz([[0, "other"], [0, "ch"], [0, "fr"]] + a[1:])
        kb = (self.root / "etc/default/keyboard").read_text()
        self.assertIn('XKBLAYOUT="ch"\n', kb)
        self.assertIn('XKBVARIANT="fr"\n', kb)
        menus = [ev for ev in self.events if ev.get("kind") == "menu"]
        self.assertEqual(menus[1]["tags"], ["us", "gb", "de", "fr", "es", "it", "ch", "ru"])
        self.assertEqual(menus[2]["tags"], [":standard", "fr", "de_nodeadkeys"])
        self.assertIn("Keyboard: French (Switzerland).", [ev for ev in self.events if ev.get("kind") == "passwordbox"][0]["text"])

    def test_another_layout_standard_variant_and_a_layout_without_variants(self):
        a = self.happy()
        self.run_wiz([[0, "other"], [0, "de"], [0, ":standard"]] + a[1:])
        self.assertIn('XKBLAYOUT="de"\nXKBVARIANT=""\n', (self.root / "etc/default/keyboard").read_text())
        self.run_wiz([[0, "other"], [0, "ru"]] + a[1:])                         # no variants: no second list
        self.assertIn('XKBLAYOUT="ru"\n', (self.root / "etc/default/keyboard").read_text())

    def test_back_from_the_variants_and_the_list(self):
        a = self.happy()
        self.run_wiz([[0, "other"], [0, "ch"], [255, ""], [1, ""], [0, "other"], [0, "de"], [0, "T3"]] + a[1:])
        titles = [ev["tags"][:2] for ev in self.events if ev.get("kind") == "menu"][:7]
        self.assertEqual(titles, [["us", "gb"], ["us", "gb"], [":standard", "fr"], ["us", "gb"], ["us", "gb"], ["us", "gb"],
                                  [":standard", "nodeadkeys"]])
        self.assertIn('XKBLAYOUT="de"\nXKBVARIANT="T3"\n', (self.root / "etc/default/keyboard").read_text())

    def test_the_first_menu_defaults_to_the_current_layout(self):
        (self.root / "etc/default/keyboard").write_text('XKBLAYOUT="fr"\n')
        self.run_wiz(self.happy())
        self.assertEqual(self.events[0]["default"], "fr")
        (self.root / "etc/default/keyboard").write_text('XKBLAYOUT="$(reboot)"\n')
        self.run_wiz(self.happy())
        self.assertEqual(self.events[0]["default"], "us")                      # read as text, never sourced


class TimeZone(Base):
    def test_regions_then_cities_from_zone_tab(self):
        self.run_wiz(self.happy())
        menus = [ev for ev in self.events if ev.get("kind") == "menu"]
        self.assertEqual(menus[1]["tags"], ["UTC", "America", "Asia", "Europe"])
        self.assertEqual(menus[1]["default"], "UTC")
        self.assertEqual(menus[2]["tags"], ["Berlin", "London", "Paris"])      # Atlantis: zone.tab has it, zoneinfo not

    def test_utc_and_a_three_level_zone(self):
        self.run_wiz(self.happy(p5=[0, "UTC"])[:6] + self.happy()[7:])
        self.assertEqual((self.root / "etc/timezone").read_text(), "Etc/UTC\n")
        self.run_wiz(self.happy(p5=[0, "America"], p6=[0, "Argentina/Buenos_Aires"]))
        self.assertEqual((self.root / "etc/timezone").read_text(), "America/Argentina/Buenos_Aires\n")
        city = [ev for ev in self.events if ev.get("kind") == "menu"][2]
        self.assertIn("Argentina / Buenos Aires", city["items"])
        self.assertEqual(self.tool("timedatectl")[0]["argv"][1:], ["set-timezone", "America/Argentina/Buenos_Aires"])

    def test_a_setup_files_bad_time_zone_is_asked_not_dropped(self):
        for bad in ("newbie", "../../etc/shadow", "leapseconds", "localtime", "Europe"):
            (self.root / "etc/walnut/walnut-setup.conf").write_text(
                "WALNUT_USER=bob\nWALNUT_PASSWORD_HASH=%s\nWALNUT_HOSTNAME=box\nWALNUT_SSH=no\nWALNUT_TIMEZONE=%s\n" % (HASH, bad))
            p = self.run_wiz([[0, "us"], [0, "Asia"], [0, "Tokyo"]])
            self.assertEqual(self.prompts(), [("menu", "Walnut setup: keyboard"), ("menu", "Time zone"), ("menu", "Time zone")], bad)
            self.assertIn("time zone is not usable", p.stderr)
            self.assertEqual((self.root / "etc/timezone").read_text(), "Asia/Tokyo\n")

    def test_a_setup_files_good_time_zone_asks_nothing(self):
        (self.root / "etc/walnut/walnut-setup.conf").write_text(
            "WALNUT_USER=bob\nWALNUT_PASSWORD_HASH=%s\nWALNUT_HOSTNAME=box\nWALNUT_SSH=no\nWALNUT_TIMEZONE=UTC\n" % HASH)
        self.run_wiz([])
        self.assertEqual(self.prompts(), [])
        self.assertEqual(self.tool("setupcon"), [])                           # nothing asked: not even the keyboard
        self.assertEqual(self.tool("chpasswd")[0]["argv"][1:], ["-e"])


class Clock(Base):
    def setUp(self):
        super().setUp()
        self.build = int(time.time()) + 400 * 86400                           # the image is "newer" than the clock
        (self.root / "etc/walnut/build-date").write_text("%d\n" % self.build)

    def fmt(self, epoch, f="%Y-%m-%d %H:%M"):
        return time.strftime(f, time.gmtime(epoch))

    def test_the_clock_step_comes_after_the_time_zone_with_the_build_date_as_default(self):
        later = self.fmt(self.build + 86400)
        a = self.happy(p5=[0, "UTC"])
        self.run_wiz(a[:6] + [[0, "set"], [0, later]] + a[7:])
        self.assertEqual(self.prompts()[5:], [("menu", "Time zone"), ("menu", "Clock"), ("inputbox", "Clock"), ("menu", "SSH")])
        q = [ev for ev in self.events if ev.get("kind") == "menu" and ev["title"] == "Clock"][0]
        self.assertEqual((q["tags"], q["default"]), (["set", "keep"], "set"))
        self.assertIn("Back", q["opts"])
        box = [ev for ev in self.events if ev.get("kind") == "inputbox" and ev["title"] == "Clock"][0]
        self.assertEqual(box["default"], self.fmt(self.build))
        d = self.tool("date")
        self.assertEqual(d[0]["argv"][1:], ["-s", later])
        self.assertEqual(d[0]["extra"], "TZ=:%s/usr/share/zoneinfo/Etc/UTC" % self.root)

    def test_a_date_before_the_build_or_not_a_date_is_asked_again(self):
        later = self.fmt(self.build + 86400)
        a = self.happy(p5=[0, "UTC"])
        self.run_wiz(a[:6] + [[0, "set"], [0, "2001-01-01 00:00"], [0, "tomorrow"], [0, "2026-13-45 99:99"], [0, later]] + a[7:])
        texts = [m["text"] for m in self.msgs()]
        self.assertIn("before this system's release", texts[0])
        self.assertIn("is not a date and time", texts[1])
        self.assertIn("is not a date and time", texts[2])
        self.assertEqual(self.tool("date")[0]["argv"][1:], ["-s", later])

    def test_keep_keeps_the_clock_and_back_returns_to_the_time_zone(self):
        a = self.happy(p5=[0, "UTC"])
        for rc in (1, 255):
            self.run_wiz(a[:6] + [[rc, ""], [0, "UTC"], [0, "keep"]] + a[7:])
            self.assertEqual(self.prompts()[5:9], [("menu", "Time zone"), ("menu", "Clock"), ("menu", "Time zone"), ("menu", "Clock")])
            self.assertEqual(self.tool("date"), [])

    def test_back_from_the_date_box_returns_to_the_question(self):
        later = self.fmt(self.build + 86400)
        a = self.happy(p5=[0, "UTC"])
        self.run_wiz(a[:6] + [[0, "set"], [1, ""], [0, "set"], [0, later]] + a[7:])
        self.assertEqual([k for k, t in self.prompts() if t == "Clock"], ["menu", "inputbox", "menu", "inputbox"])

    def test_a_bad_build_date_file_is_ignored(self):
        (self.root / "etc/walnut/build-date").write_text("$(reboot)\n")
        self.run_wiz(self.happy())                                           # the default (2026-10-01): not behind
        self.assertNotIn(("menu", "Clock"), self.prompts())


class Names(Base):
    """the values' rules where a person types them (the stand-in whiptail can answer what a real one can't: a value
    holding a newline)"""
    def test_user_names_that_are_refused_then_a_good_one(self):
        bad = ["bob\nroot", "Bob", "b", "1bob", "_bob", "bob.x", "b\u00f6b", "root", "messagebus", "sshd", "video", "a" * 33]
        a = self.happy()
        self.run_wiz(a[:1] + [[0, n] for n in bad] + a[1:])
        notes = self.msgs()
        self.assertEqual(len(notes), len(bad))
        for n, m in zip(bad, notes):
            if n in ("root", "messagebus", "sshd", "video"):
                self.assertIn('"%s" is already taken' % n, m["text"])
            else:
                self.assertIn("lowercase letters (a-z), digits, - and _, starting with a letter", m["text"], n)
        self.assertEqual(self.tool("useradd")[0]["argv"][-1], "bob")
        self.assertEqual(self.tool("chpasswd")[0]["extra"].count("\n"), 1)
        self.assertEqual((self.root / "etc/default/ps3-desktop").read_text().count("PS3_DESKTOP_USER="), 1)

    def test_the_prompt_states_the_rule_it_checks(self):
        self.run_wiz(self.happy())
        box = [ev for ev in self.events if ev.get("kind") == "inputbox" and ev["title"] == "Your account"][0]
        self.assertIn("2 to 32 characters: lowercase letters (a-z), digits, - and _, starting with a letter.", box["text"])

    def test_host_names_that_are_refused(self):
        bad = ["box\n127.0.0.1 evil", "-box", "box-", "b x", "box.lan", "a" * 64, "b\u00f6x"]
        a = self.happy()
        self.run_wiz(a[:4] + [[0, n] for n in bad] + a[4:])
        self.assertEqual(len(self.msgs()), len(bad))
        hosts = (self.root / "etc/hosts").read_text()
        self.assertEqual(hosts, "127.0.0.1\tlocalhost\n127.0.1.1\tbox\n")
        self.assertEqual(self.tool("hostnamectl")[0]["argv"][1:], ["set-hostname", "box"])

    def test_a_password_holding_a_line_break_or_empty_is_refused(self):
        a = self.happy()
        self.run_wiz(a[:2] + [[0, ""], [0, "pw\nroot:x"]] + a[2:])
        self.assertEqual([m["text"] for m in self.msgs()], ["The password can't be empty.", "The password can't hold a line break."])
        self.assertEqual(self.tool("chpasswd")[0]["extra"], "bob:%s\n." % PW)

    def test_two_different_passwords_are_asked_again(self):
        a = self.happy()
        self.run_wiz(a[:3] + [[0, "other"]] + a[2:])
        self.assertIn("not the same", self.msgs()[0]["text"])

    def test_a_setup_files_unusable_values_are_asked(self):
        (self.root / "etc/walnut/walnut-setup.conf").write_text(
            "WALNUT_USER=sshd\nWALNUT_PASSWORD_HASH=$6$x:0:0\nWALNUT_HOSTNAME=-x\nWALNUT_TIMEZONE=UTC\nWALNUT_SSH=maybe\n")
        p = self.run_wiz([a for i, a in enumerate(self.happy()) if i not in (5, 6)])
        for what in ("user name", "password hash", "host name", "SSH answer"):
            self.assertIn("the setup file's %s is not usable" % what, p.stderr)
        self.assertEqual(self.tool("useradd")[0]["argv"][-1], "bob")

    def test_the_validators_refuse_values_holding_a_newline(self):
        text = Path(FIRSTBOOT).read_text()
        block = text[text.index("# BEGIN validators"):text.index("# END validators")]
        cases = [
            ("valid_user", "bob", 0), ("valid_user", "bob\nroot", 1), ("valid_user", "root\nbob", 1), ("valid_user", "b\u00e9b", 1),
            ("valid_hostname", "box", 0), ("valid_hostname", "box\nevil", 1), ("valid_hostname", "evil\nbox", 1),
            ("valid_hash", HASH, 0), ("valid_hash", HASH + "\nroot:" + HASH, 1), ("valid_hash", HASH[:-1] + ":", 1),
            ("valid_hash", "$y$j9T$KFkV01EE5LPZHTLMEKhoJ/$fGylThQANV0FDTXuocBwsqDyYZbQhQdPsVX3eb4aUU1", 0),
            ("valid_hash", "$5$AX2mnmYCzIy69JGJ$nbhNSF/Me03E1INz8dQX/8s1nHw6Qib6NXwqPsx/Mx.", 0),
            ("valid_hash", "$6$x$y", 1), ("valid_hash", "$x", 1), ("valid_hash", "$1$abcdefgh$0123456789abcdefghijkl", 1),
            ("valid_password", "a b", 0), ("valid_password", "a\nb", 1), ("valid_password", "a\rb", 1), ("valid_password", "", 1),
            ("valid_layout", "de", 0), ("valid_layout", "de\nXKBOPTIONS=x", 1), ("valid_layout", 'de"', 1),
            ("valid_variant", "T3", 0), ("valid_variant", "", 0), ("valid_variant", "T3\n", 1), ("valid_variant", "a b", 1),
            ("valid_datetime", "2026-12-06 10:00", 0), ("valid_datetime", "2026-12-06 10:00\n2001-01-01 00:00", 1),
            ("valid_zone_name", "Europe/Berlin", 0), ("valid_zone_name", "America/Argentina/Buenos_Aires", 0),
            ("valid_zone_name", "Europe/Berlin\n../../etc/shadow", 1), ("valid_zone_name", "../etc", 1),
            ("valid_zone_name", "/etc/shadow", 1), ("valid_zone_name", "localtime", 1),
        ]
        # under a UTF-8 locale whose [a-z] takes letters with accents (en_US.UTF-8, where the system has it): the rules
        # hold whatever locale the setup runs in
        locales = subprocess.run(["locale", "-a"], capture_output=True, text=True).stdout.lower().split()
        lang = "en_US.UTF-8" if ("en_us.utf8" in locales or "en_us.utf-8" in locales) else "C.UTF-8"
        for fn, val, want in cases:
            r = subprocess.run(["bash", "-c", block + '\n%s "$1"' % fn, "-", val], env=dict(os.environ, LANG=lang, LC_ALL=""),
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, want, (fn, val, lang, r.stderr))


class Rollback(Base):
    """the account goes with everything else: a run that ends before the setup is marked done removes it again, and
    the next boot runs the setup in full (an account left behind would end the setup for good)"""
    PENDING = "var/lib/walnut/firstboot-account"
    ACCOUNTS = {"FB_ACCOUNTS": "1"}

    def users(self):
        return [l.split(":")[0] for l in (self.root / "etc/passwd").read_text().splitlines()]

    def assert_rolled_back(self, p, said=True):
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn(["-r", "bob"], [ev["argv"][1:] for ev in self.tool("userdel")])
        self.assertNotIn("bob", self.users())
        self.assertFalse((self.root / "var/lib/walnut/firstboot-done").exists())
        self.assertFalse((self.root / self.PENDING).exists())
        if said:
            self.assertIn("the setup runs again at the next boot", p.stderr)

    def test_a_useradd_that_fails_halfway(self):
        p = self.run_wiz(self.happy(), env=dict(self.ACCOUNTS, FB_FAIL_useradd="1"), ok=False)
        self.assert_rolled_back(p)
        self.assertEqual(self.tool("chpasswd"), [])

    def test_a_password_that_cant_be_set(self):
        self.assert_rolled_back(self.run_wiz(self.happy(), env=dict(self.ACCOUNTS, FB_FAIL_chpasswd="1"), ok=False))

    def test_a_stop_between_the_account_and_its_password(self):
        self.assert_rolled_back(self.run_wiz(self.happy(), env=dict(self.ACCOUNTS, FB_SIG_chpasswd="1"), ok=False))

    def test_a_stop_after_the_password_before_the_end(self):
        p = self.run_wiz(self.happy(), env=dict(self.ACCOUNTS, FB_SIG_hostnamectl="1"), ok=False)
        self.assert_rolled_back(p, said=False)          # the stop came under hostnamectl's 2>/dev/null: the journal has it
        self.assertEqual(len(self.tool("chpasswd")), 1)

    def test_after_a_power_cut_the_account_goes_and_the_setup_runs_again(self):
        with open(self.root / "etc/passwd", "a") as f:
            f.write("bob:x:1000:1000::/home/bob:/bin/bash\n")
        (self.root / self.PENDING).write_text("bob\n")
        self.run_wiz(self.happy(), env=self.ACCOUNTS, force=False)          # without --force: a user there skips it
        self.assertEqual([ev["argv"][1:] for ev in self.tool("userdel")], [["-r", "bob"]])
        self.assertEqual(self.prompts(), [(k, t) for k, t, _ in HAPPY])
        self.assertEqual(self.users().count("bob"), 1)                       # made again by this run
        self.assertTrue((self.root / "var/lib/walnut/firstboot-done").exists())
        self.assertFalse((self.root / self.PENDING).exists())

    def test_a_finished_setup_keeps_its_account(self):
        with open(self.root / "etc/passwd", "a") as f:
            f.write("bob:x:1000:1000::/home/bob:/bin/bash\n")
        (self.root / self.PENDING).write_text("bob\n")
        (self.root / "var/lib/walnut/firstboot-done").write_text("")        # the power went right after the mark
        self.run_wiz([], env=self.ACCOUNTS, force=False)
        self.assertEqual(self.tool("userdel"), [])
        self.assertIn("bob", self.users())

    def test_the_marker_goes_before_the_done_file(self):
        # a power cut between the two must never leave the marker beside a done file: deleting firstboot-done by hand
        # to run the setup again would then remove the person's account and home
        tail = open(FIRSTBOOT).read()
        tail = tail[tail.index("# Mark first-run completed"):]
        self.assertLess(tail.index("ACCOUNT_PENDING=0"), tail.index('rm -f "$PENDING_FILE"'))
        self.assertLess(tail.index('rm -f "$PENDING_FILE"'), tail.index('touch "$DONE_FILE"'))

    def test_the_marker_never_removes_a_system_account(self):
        for name in ("messagebus", "root", "../bob"):
            (self.root / self.PENDING).write_text(name + "\n")
            self.run_wiz(self.happy(), env=self.ACCOUNTS, force=False)
            self.assertEqual(self.tool("userdel"), [], name)
            self.assertIn("messagebus", self.users())
            (self.root / "var/lib/walnut/firstboot-done").unlink()            # the next round from the start
            p = self.root / "etc/passwd"
            p.write_text("".join(l for l in p.read_text().splitlines(True) if not l.startswith("bob:")))


class Notice(Base):
    def test_a_dev_hdd1_file_ends_with_the_word_to_delete_it(self):
        (self.ps3dc / "walnut-setup.conf").write_text(
            "WALNUT_USER=bob\nWALNUT_PASSWORD_HASH=%s\nWALNUT_HOSTNAME=box\nWALNUT_SSH=no\nWALNUT_TIMEZONE=UTC\n" % HASH)
        p = self.run_wiz([], env={"WALNUT_FB_CONFIRM": "/bin/true"})
        self.assertIn("Using it would:", p.stderr)
        notes = self.msgs()
        self.assertEqual([m["title"] for m in notes], ["Setup file"])
        self.assertIn("still on dev_hdd1 with your password (or its hash) in it", notes[0]["text"])
        self.assertGreater(self.events.index(notes[0]), self.index(lambda ev: ev.get("argv", [""])[0] == "chpasswd"))
        self.assertTrue((self.ps3dc / "walnut-setup.conf").exists())            # read only: the person deletes it

    def test_a_trusted_file_ends_without_it(self):
        (self.root / "etc/walnut/walnut-setup.conf").write_text(
            "WALNUT_USER=bob\nWALNUT_PASSWORD_HASH=%s\nWALNUT_HOSTNAME=box\nWALNUT_SSH=no\nWALNUT_TIMEZONE=UTC\n" % HASH)
        self.run_wiz([])
        self.assertEqual(self.msgs(), [])
        self.assertFalse((self.root / "etc/walnut/walnut-setup.conf").exists())   # this disk's copy goes


class Static(Base):
    def test_the_apply_step_writes_only_under_the_root_prefix(self):
        """every system path the apply step opens carries $R (empty in a real run, the fake root in a dry run)"""
        text = Path(FIRSTBOOT).read_text()
        body = text[text.index("# --- 5. Apply"):]
        body = body[body.index('if [ "$APPLY" = print ]'):]
        body = body[body.index("exit 0\nfi\n"):]
        found = []
        for n, line in enumerate(body.splitlines()):
            code = re.sub(r'(warn|echo|note) "[^"]*"', "", line.split("#", 1)[0] if not line.lstrip().startswith("#") else "")
            code = code.replace('"/usr/share/zoneinfo/$WALNUT_TIMEZONE"', "")    # the link's target, not a path opened
            for m in re.finditer(r"(?<![\w$}])/(etc|var|boot|run|home)/", code):
                found.append(line.strip())
        self.assertEqual(found, [])

    def test_a_real_run_has_a_fixed_path_and_seams_only_in_a_dry_run(self):
        text = Path(FIRSTBOOT).read_text()
        self.assertIn("export PATH=/usr/sbin:/usr/bin:/sbin:/bin", text)
        seam_block = text[text.index("# --- Dry runs"):text.index('R=$FB_ROOT')]
        for seam in ("WALNUT_FB_ROOT", "WALNUT_FB_BIN", "WALNUT_FB_TRUST_UID", "WALNUT_FB_CONFIRM"):
            self.assertEqual(text.count("${%s" % seam), seam_block.count("${%s" % seam), seam)
        for line in text.splitlines():                                       # the UI seam: read in a dry run only
            if "${WALNUT_FB_UI" in line:
                self.assertTrue(line.startswith('if [ "$DRY_RUN" = 1 ] && '), line)

    def test_a_dry_run_on_root_or_without_stand_ins_only_prints(self):
        p = self.run_wiz(self.happy(), env={"WALNUT_FB_ROOT": "/"}, ok=False)
        self.assertNotIn('"who": "tool"', self.log.read_text())
        p = self.run_wiz(self.happy(), env={"WALNUT_FB_BIN": ""}, ok=False)
        self.assertNotIn("useradd", self.log.read_text())
        self.assertIn('XKBLAYOUT="us"', (self.root / "etc/default/keyboard").read_text())   # untouched
        del p


class Image(unittest.TestCase):
    """system/image/customize.sh's part in it: the build date for the clock step, SSH off in the public image, the
    kernel's console font kept; and the keyboard packages in the image's package list"""
    CHROOT = '#!/bin/sh\nshift\necho "chroot $*" >> "$LOG"\ncase $1 in passwd|locale-gen|useradd) ;; *) exit 1 ;; esac\n'

    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="fbw-img-"))
        self.root = self.t / "root"
        r = self.root
        for d in ("etc/default", "etc/sudoers.d", "home", "etc/systemd/system/multi-user.target.wants", "etc/ssh",
                  "usr/share/doc/ps3-system", "usr/share/doc/bash", "usr/lib/systemd/system"):
            (r / d).mkdir(parents=True)
        (r / "usr/lib/systemd/system/ssh.service").write_text("[Unit]\n")
        os.symlink("/usr/lib/systemd/system/ssh.service", r / "etc/systemd/system/multi-user.target.wants/ssh.service")
        os.symlink("/usr/lib/systemd/system/ssh.service", r / "etc/systemd/system/sshd.service")
        (r / "etc/systemd/system/sockets.target.wants").mkdir()
        os.symlink("/usr/lib/systemd/system/ssh.socket", r / "etc/systemd/system/sockets.target.wants/ssh.socket")
        (r / "etc/default/console-setup").write_text('ACTIVE_CONSOLES="/dev/tty[1-6]"\nCHARMAP="UTF-8"\nCODESET="guess"\nFONTFACE="TerminusBold"\nFONTSIZE="16"\nVIDEOMODE=\n')
        for pkg, t in (("ps3-system", 1795000000), ("bash", 1780000000)):
            f = r / "usr/share/doc" / pkg / "changelog.Debian.gz"
            f.write_bytes(b"x")
            os.utime(f, (t, t))
        self.bin = self.t / "bin"
        self.bin.mkdir()
        (self.bin / "chroot").write_text(self.CHROOT)
        (self.bin / "chroot").chmod(0o755)

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def run_customize(self, profile, sde="1791849600"):
        env = {"PATH": "%s:%s" % (self.bin, os.environ["PATH"]), "LOG": str(self.t / "log"), "PROFILE": profile,
               "PS3_USER": "dev", "LC_ALL": "C"}
        if sde is not None:
            env["SOURCE_DATE_EPOCH"] = sde
        p = subprocess.run(["bash", str(CUSTOMIZE), str(self.root)], env=env, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_public_image(self):
        self.run_customize("public")
        r = self.root
        self.assertEqual((r / "etc/walnut/build-date").read_text(), "1795000000\n")   # the newest package's date
        self.assertFalse(os.path.lexists(r / "etc/systemd/system/multi-user.target.wants/ssh.service"))
        self.assertFalse(os.path.lexists(r / "etc/systemd/system/sshd.service"))
        self.assertFalse(os.path.lexists(r / "etc/systemd/system/sockets.target.wants/ssh.socket"))
        cs = (r / "etc/default/console-setup").read_text()
        self.assertIn('FONTFACE=""\n', cs)
        self.assertIn('FONTSIZE=""\n', cs)
        self.assertIn('CHARMAP="UTF-8"\n', cs)

    def test_the_build_date_is_at_least_the_snapshots(self):
        for f in (self.root / "usr/share/doc").glob("*/changelog.Debian.gz"):
            f.unlink()
        self.run_customize("public")
        self.assertEqual((self.root / "etc/walnut/build-date").read_text(), "1791849600\n")

    def test_without_source_date_epoch_no_build_date(self):
        self.run_customize("public", sde=None)
        self.assertFalse((self.root / "etc/walnut/build-date").exists())

    def test_dev_image_keeps_ssh(self):
        self.run_customize("dev")
        self.assertTrue(os.path.lexists(self.root / "etc/systemd/system/multi-user.target.wants/ssh.service"))

    def test_a_real_unit_file_named_like_the_alias_stays(self):
        (self.root / "etc/systemd/system/sshd.service").unlink()
        (self.root / "etc/systemd/system/sshd.service").write_text("[Unit]\n")
        self.run_customize("public")
        self.assertTrue((self.root / "etc/systemd/system/sshd.service").is_file())

    def test_keyboard_packages_are_in_the_package_list(self):
        # console-setup joins the list only after its boot cost is measured on the PS3 (packages.txt says so); the
        # setup works without it (the keys stay US until the desktop, and it says so)
        names = [l.strip() for l in PACKAGES_TXT.read_text().splitlines() if l.strip() and not l.lstrip().startswith("#")]
        for n in ("keyboard-configuration", "kbd"):
            self.assertIn(n, names)


if __name__ == "__main__":
    unittest.main()
