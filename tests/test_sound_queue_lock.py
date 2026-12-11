"""The sound stop queue's adder runs with the module's mutex held (game/oot_sound_queue.c, the Lost Woods crash, after
upstream Longshot #3474): the entry site locks module + 0x30, the return site unlocks the same mutex once, nested adds
on a thread each give back their own, HOS_SOUND_QUEUE_LOCK=0 locks nothing, a null module locks nothing, and a return
with no entry seen unlocks nothing. Also that the two sites are in the table, the build's locations and sites.def.
Game-free: the file is compiled with stand-ins for the host's calls."""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = []


def check(ok, what):
    if not ok:
        fails.append(what)
        print("FAIL: " + what)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


table = read("game/sites/sites.toml")
loc = read("game/sites/e0f3ccfaf50065ae4ea01eb5aeb13b1a45da3348/locations.toml")
sdef = read("game/sites.def")
for name, at, fn in (("sound.stopQueueAddEntry", "entry", "hos_site_sound_queue_add_entry"),
                     ("sound.stopQueueAddReturn", "return", "hos_site_sound_queue_add_return")):
    check(re.search(r'name = "%s"\ndoc = "[^"]*"\nat = "%s"' % (re.escape(name), at), table) is not None,
          "sites.toml has %s at %s" % (name, at))
    check(re.search(r'name = "%s"\nfunction = "f_833316a0"' % re.escape(name), loc) is not None,
          "the build's locations put %s at f_833316a0" % name)
    check('"%s", %s)' % (name, fn) in sdef, "sites.def's line for %s calls %s" % (name, fn))
check('SW(HOS_SOUND_QUEUE_LOCK, ' in read("gpu/vk/switches.def"), "HOS_SOUND_QUEUE_LOCK has its row")

STUB_HOST = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef struct { uint64_t x[32]; } Ctx;
#define A64_NOESC
int hos_guest_mutex_lock(uint64_t guest, Ctx *c);
void hos_guest_mutex_unlock(uint64_t guest, Ctx *c);
void hos_log(const char *fmt, ...);
#include "%s"
''' % os.path.join(ROOT, "gpu", "vk", "compat", "longshot_env.h")
MAIN = r'''
#include <stdarg.h>
#include <string.h>
static uint64_t log_[64]; static int n_;   /* (+lock, -unlock: the mutex addresses in order) */
static int busy;
int hos_guest_mutex_lock(uint64_t g, Ctx *c) { (void)c; log_[n_++] = g; return busy; }
void hos_guest_mutex_unlock(uint64_t g, Ctx *c) { (void)c; log_[n_++] = g | 1ULL << 63; }
void hos_log(const char *fmt, ...) { va_list a; va_start(a, fmt); vprintf(fmt, a); va_end(a); printf("\n"); }
int hos_site_sound_queue_add_entry(Ctx *c);
int hos_site_sound_queue_add_return(Ctx *c);
#define U (1ULL << 63)
int main(int argc, char **argv) {
    Ctx c; memset(&c, 0, sizeof c);
    if (argc > 1 && !strcmp(argv[1], "off")) {
        c.x[0] = 0x1000; hos_site_sound_queue_add_entry(&c); c.x[0] = 7; hos_site_sound_queue_add_return(&c);
        return n_ != 0;
    }
    /* one add: lock module+0x30 at the entry; x0 at the return is the adder's answer, not the module */
    c.x[0] = 0x1000; hos_site_sound_queue_add_entry(&c); c.x[0] = 42; hos_site_sound_queue_add_return(&c);
    if (n_ != 2 || log_[0] != 0x1030 || log_[1] != (0x1030 | U)) return 1;
    /* nested adds give back their own, innermost first */
    c.x[0] = 0x2000; hos_site_sound_queue_add_entry(&c); c.x[0] = 0x3000; hos_site_sound_queue_add_entry(&c);
    hos_site_sound_queue_add_return(&c); hos_site_sound_queue_add_return(&c);
    if (n_ != 6 || log_[2] != 0x2030 || log_[3] != 0x3030 || log_[4] != (0x3030 | U) || log_[5] != (0x2030 | U)) return 2;
    /* a null module locks nothing, and its return unlocks nothing */
    c.x[0] = 0; hos_site_sound_queue_add_entry(&c); hos_site_sound_queue_add_return(&c);
    if (n_ != 6) return 3;
    /* a return with no entry seen unlocks nothing */
    hos_site_sound_queue_add_return(&c);
    if (n_ != 6) return 4;
    /* a contended lock is counted and logged */
    busy = 1; c.x[0] = 0x4000; hos_site_sound_queue_add_entry(&c); hos_site_sound_queue_add_return(&c);
    return n_ != 8 ? 5 : 0;
}
'''

cc = shutil.which("gcc") or shutil.which("clang")
if cc:
    with tempfile.TemporaryDirectory(prefix="sound-queue-") as tmp:
        with open(os.path.join(tmp, "game_host.h"), "w") as f:
            f.write(STUB_HOST)
        with open(os.path.join(tmp, "sites.h"), "w") as f:
            f.write("/* (stand-in) */\n")
        src = read("game/oot_sound_queue.c")
        with open(os.path.join(tmp, "oot_sound_queue.c"), "w") as f:
            f.write(src)
        with open(os.path.join(tmp, "main.c"), "w") as f:
            f.write(STUB_HOST + MAIN)
        exe = os.path.join(tmp, "t")
        r = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-I" + tmp, os.path.join(tmp, "oot_sound_queue.c"),
                            os.path.join(tmp, "main.c"), "-o", exe], capture_output=True, text=True)
        check(r.returncode == 0, "game/oot_sound_queue.c compiles: " + r.stderr[-800:])
        if r.returncode == 0:
            env = {k: v for k, v in os.environ.items() if k != "HOS_SOUND_QUEUE_LOCK"}
            on = subprocess.run([exe], capture_output=True, text=True, env=env)
            check(on.returncode == 0, "the entry locks module+0x30 and the return unlocks it (case %d)" % on.returncode)
            check("found its lock held by another thread 1 times" in on.stdout, "a contended add is logged: " + on.stdout)
            off = subprocess.run([exe, "off"], capture_output=True, text=True, env=dict(os.environ, HOS_SOUND_QUEUE_LOCK="0"))
            check(off.returncode == 0, "HOS_SOUND_QUEUE_LOCK=0 locks nothing")
else:
    print("note: no C compiler: the behaviour is not checked here")

print("sound_queue_lock: " + ("FAILED" if fails else "OK"))
sys.exit(1 if fails else 0)
