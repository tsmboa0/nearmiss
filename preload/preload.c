// Slipped under a project's programs when its file says `rand = true` or names a `last` thread.
//
// rand() and its relatives take their numbers from the luck that the agent hands out. A copy gets new luck in the middle of a
// run, so its sensor noise, for example, is new from that moment on, in a program that knows nothing about Nearmiss.
//
// The last thread, which moves the world, is put behind all the others the moment it gets its name: it runs only when nobody
// else has anything to do. It never sleeps to keep pace with a clock on the wall, and when others sleep, they sleep for a
// number of its steps. For how much it gets done in a millisecond is different on every computer, and nothing in a run may
// depend on the computer.
//
//   gcc -O2 -shared -fPIC -o preload.so preload.c

#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <linux/futex.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

struct shared { uint64_t key, count; uint32_t last, steps; };       // agent/luck.go has the same one
static struct shared own, *shared = &own;
static const char *last;
static __thread int is_last;

__attribute__((constructor)) static void find(void)
{
	last = getenv("NEARMISS_LAST");
	const char *path = getenv("NEARMISS_SHARED");
	int file = path ? open(path, O_RDWR | O_CLOEXEC) : -1;
	if (file < 0) return;
	void *page = mmap(NULL, sizeof own, PROT_READ | PROT_WRITE, MAP_SHARED, file, 0);
	if (page != MAP_FAILED) shared = page;
	close(file);
}

static uint64_t next(void)
{
	uint64_t x = shared->key + (__atomic_fetch_add(&shared->count, 1, __ATOMIC_RELAXED) + 1) * 0x9e3779b97f4a7c15u;
	x = (x ^ x >> 30) * 0xbf58476d1ce4e5b9u;
	x = (x ^ x >> 27) * 0x94d049bb133111ebu;
	return x ^ x >> 31;
}

int rand(void) { return next() >> 33; }
long random(void) { return next() >> 33; }
long lrand48(void) { return next() >> 33; }
double drand48(void) { return (next() >> 11) * 0x1p-53; }

// Whatever a program starts its numbers from, its luck comes from us.
void srand(unsigned seed) { (void)seed; }
void srandom(unsigned seed) { (void)seed; }
void srand48(long seed) { (void)seed; }

int pthread_setname_np(pthread_t thread, const char *name)
{
	static int (*real)(pthread_t, const char *);
	if (!real) real = dlsym(RTLD_NEXT, "pthread_setname_np");
	if (last && !strcmp(name, last) && pthread_equal(thread, pthread_self())) {
		struct sched_param none = {0};
		shared->last = is_last = 1;                         // first, for the others go on the moment it is behind them
		if (sched_setscheduler(0, SCHED_IDLE, &none)) shared->last = is_last = 0;
	}
	return real(thread, name);
}

// The last thread calls this at the end of every step.
int usleep(useconds_t us)
{
	uint32_t *steps = &shared->steps, now = __atomic_load_n(steps, __ATOMIC_SEQ_CST), end = now + us / 1000 + 1;
	if (is_last) {
		__atomic_store_n(steps, now + 1, __ATOMIC_SEQ_CST);
		return syscall(SYS_futex, steps, FUTEX_WAKE, INT_MAX, NULL, NULL, 0) < 0 ? -1 : 0;
	}
	if (!shared->last) {
		struct timespec time = {us / 1000000, us % 1000000 * 1000};
		return nanosleep(&time, NULL);
	}
	struct timespec long_enough = {1, 0};                       // for the case that the last thread itself waits for us
	while ((int32_t)(end - now) > 0 && (!syscall(SYS_futex, steps, FUTEX_WAIT, now, &long_enough, NULL, 0) || errno != ETIMEDOUT))
		now = __atomic_load_n(steps, __ATOMIC_SEQ_CST);
	return 0;
}
