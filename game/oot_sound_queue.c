/* (longshot) The sound stop queue's adder runs with the queue's own lock held: the Lost Woods crash.

   After upstream Longshot #3474 (v4.1.0, "the sound stop queue's adder takes the queue's own lock", issue #3455), done here
   with this tree's hook forms instead of 4.x's `wrap` site and Rust. A module of the sound manager keeps a queue of sounds
   to stop (the count at +0x128, the room at +0x12c, the nodes at +0x130, a free list at +0x138) under its own nn::os mutex
   at +0x30. The queue's update (f_83330fc0) and its other users lock it; the adder (f_833316a0, from an actor's teardown)
   takes a node off the free list and appends it with no lock at all. Run on another thread while the update walks the
   queue, the update reads a node the adder has not written yet (guest 0, lr 0x83331040: the crash entering adult Lost
   Woods, reported since v3.0.0 on every GPU maker), or the free list loses a node and the adder takes a null one.

   Two sites on the adder (game/sites/sites.toml): sound.stopQueueAddEntry (entry) locks the module's mutex, and
   sound.stopQueueAddReturn (return: after the body, by any way out) unlocks it. The module (x0 at the entry) is kept per
   thread for the return, where x0 is the adder's answer. HOS_SOUND_QUEUE_LOCK=0: the adder runs with no lock, as shipped.
   A contended add (the lock found the mutex held by another thread: the overlap that ran unguarded before) is logged at
   the 1st, 10th, 100th ... time. */
#include "game_host.h"
#include "sites.h"

#define SOUND_QUEUE_MUTEX 0x30   /* (the module's nn::os mutex) */
#define SOUND_QUEUE_DEPTH 8      /* (adds nested on one thread: the adder calls no other adder, so 1 in practice) */

static _Thread_local uint64_t held_modules[SOUND_QUEUE_DEPTH];
static _Thread_local int held_depth;
static volatile long adds, contended;

static int sound_queue_lock_on(void) {
    static int on = -1;
    if (on < 0) {
        on = env_on_or("HOS_SOUND_QUEUE_LOCK", 1);
        if (!on) hos_log("sound queue: HOS_SOUND_QUEUE_LOCK=0: the stop queue's adder runs with no lock, as shipped");
    }
    return on;
}

/* sound.stopQueueAddEntry (entry): x0 the module; its mutex taken before the adder's first instruction */
int hos_site_sound_queue_add_entry(Ctx *A64_NOESC c) {
    const uint64_t module = c->x[0];
    /* (a module kept even when none is locked, so each return pops what its entry pushed) */
    const uint64_t lock = module && sound_queue_lock_on() ? module : 0;
    if (held_depth < SOUND_QUEUE_DEPTH) held_modules[held_depth] = lock;
    held_depth++;
    if (!lock) return 0;
    __atomic_add_fetch(&adds, 1, __ATOMIC_RELAXED);
    if (hos_guest_mutex_lock(lock + SOUND_QUEUE_MUTEX, c)) {
        const long n = __atomic_add_fetch(&contended, 1, __ATOMIC_RELAXED);
        long k = n;
        while (k % 10 == 0) k /= 10;
        if (k == 1)
            hos_log("sound queue: the stop queue's adder found its lock held by another thread %ld times in %ld adds", n,
                    __atomic_load_n(&adds, __ATOMIC_RELAXED));
    }
    return 0;
}

/* sound.stopQueueAddReturn (return): the mutex the entry took, given back after the adder's body */
int hos_site_sound_queue_add_return(Ctx *A64_NOESC c) {
    if (held_depth <= 0) return 0;   /* (a return with no entry seen: nothing of ours is held) */
    held_depth--;
    const uint64_t lock = held_depth < SOUND_QUEUE_DEPTH ? held_modules[held_depth] : 0;
    if (lock) hos_guest_mutex_unlock(lock + SOUND_QUEUE_MUTEX, c);
    return 0;
}
