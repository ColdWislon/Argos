"""Runs many commands, on LSF or on this machine. Agents never call bsub, xrun or imc themselves.

A job is a directory with a cmd.sh. It is finished when it holds an rc file. A job that disappears (killed by LSF,
host lost, licence refused) is tried again, and if that fails it is 'lost': it never counts as a pass nor as a fail."""
import os
import re
import signal
import subprocess
import sys
import threading
import time

from .cfg import Stop

RUNNER = r'''#!/bin/sh
# one LSF array element runs a slice of the jobs of list.txt, one after the other
i=${LSB_JOBINDEX:-1}; n=%(chunk)d
sed -n "$(( (i-1)*n+1 )),$(( i*n ))p" "%(list)s" > "%(dir)s/slice.$i"
while read -r d <&3; do
  cd "$d" || continue
  %(limit)s sh ./cmd.sh > run.out 2>&1 < /dev/null
  echo $? > rc.tmp && mv rc.tmp rc
done 3< "%(dir)s/slice.$i"
'''


def sh(cmd, timeout=120):
    try:
        p = subprocess.run(cmd, shell=isinstance(cmd, str), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, timeout=timeout)
        return p.returncode, p.stdout
    except subprocess.TimeoutExpired:
        return 124, "no answer after %d s: %s" % (timeout, cmd)
    except OSError as x:
        return 127, str(x)


def interrupted(*_):
    raise KeyboardInterrupt


class Farm(object):
    def __init__(self, cfg, quiet=False):
        self.cfg, self.quiet = cfg, quiet
        self.mode = cfg.get("farm", "mode", "local")
        if self.mode not in ("lsf", "local"):
            raise Stop("[farm] mode must be lsf or local")
        self.jobs = cfg.num("farm", "max_jobs", 2)
        self.retries = cfg.num("farm", "retries", 2)
        self.poll = cfg.num("farm", "poll_s", 10)
        self.chunk_s = cfg.num("farm", "chunk_s", 120)
        self.active = []

    def note(self, text):
        if not self.quiet:
            sys.stderr.write(text + "\n")
            sys.stderr.flush()

    def run(self, jobs, label, limit_s, typical_s=None, at_once=None):
        """jobs: list of (directory, command). Returns a list of return codes, None for a lost job."""
        self.now = min(self.jobs, at_once or self.jobs)
        if threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGTERM, interrupted)           # argos stop ends like Ctrl-C: the simulations stop too
        for d, cmd in jobs:
            os.makedirs(d, exist_ok=True)
            for f in ("rc", "rc.tmp"):
                if os.path.exists(os.path.join(d, f)):
                    os.remove(os.path.join(d, f))
            with open(os.path.join(d, "cmd.sh"), "w") as f:
                f.write("#!/bin/sh\n%s\n" % cmd)
        todo, t0 = [d for d, _ in jobs], time.time()
        for attempt in range(1 + self.retries):
            if not todo:
                break
            if attempt:
                self.note("%s: %d job(s) lost, attempt %d" % (label, len(todo), attempt + 1))
            (self._lsf if self.mode == "lsf" else self._local)(todo, label, limit_s, typical_s)
            todo = [d for d in todo if rc(d) is None]
        if len(jobs) > 1:
            self.note("%s: %d job(s) in %d s%s" % (label, len(jobs), time.time() - t0,
                                                   ", %d lost" % len(todo) if todo else ""))
        return [rc(d) for d, _ in jobs]

    # -- this machine
    def _local(self, dirs, label, limit_s, typical_s):
        queue, lock, done, running = list(dirs), threading.Lock(), [0], set()

        def worker():
            while True:
                with lock:
                    if not queue:
                        return
                    d = queue.pop(0)
                with open(os.path.join(d, "run.out"), "w") as out:
                    p = subprocess.Popen(["sh", "./cmd.sh"], cwd=d, stdout=out, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, preexec_fn=os.setsid)
                    running.add(p.pid)
                    try:
                        code = p.wait(timeout=limit_s)
                    except subprocess.TimeoutExpired:
                        os.killpg(p.pid, signal.SIGKILL)
                        p.wait()
                        code = 124
                    running.discard(p.pid)
                with open(os.path.join(d, "rc"), "w") as f:
                    f.write("%d\n" % code)
                with lock:
                    done[0] += 1
                    if done[0] % 200 == 0:
                        self.note("%s: %d/%d" % (label, done[0], len(dirs)))
        ts = [threading.Thread(target=worker) for _ in range(min(self.now, len(dirs)))]
        for t in ts:
            t.daemon = True
            t.start()
        try:
            for t in ts:
                while t.is_alive():
                    t.join(1)
        except KeyboardInterrupt:                                # nothing keeps running behind the back of the person
            with lock:
                del queue[:]
            for pid in list(running):
                try:
                    os.killpg(pid, signal.SIGKILL)
                except OSError:
                    pass
            raise

    # -- LSF
    def _lsf(self, dirs, label, limit_s, typical_s):
        """One job array. Short simulations are packed so that each element lasts about chunk_s seconds."""
        chunk = max(1, min(50, int(self.chunk_s / max(1.0, typical_s or limit_s))))
        n = (len(dirs) + chunk - 1) // chunk
        d = os.path.join(self.cfg.work, "farm", "%s.%d.%d" % (label, os.getpid(), int(time.time())))
        os.makedirs(d, exist_ok=True)
        lst = os.path.join(d, "list.txt")
        with open(lst, "w") as f:
            f.write("".join(x + "\n" for x in dirs))
        with open(os.path.join(d, "slice.sh"), "w") as f:
            f.write(RUNNER % {"chunk": chunk, "list": lst, "dir": d, "limit": "timeout -k 30 %d" % limit_s})
        most = max(1, self.cfg.num("farm", "max_array", 1000))
        ids = []
        for first in range(1, n + 1, most):
            last = min(n, first + most - 1)
            cmd = 'bsub -J "argos_%s[%d-%d]%%%d" %s -oo %s sh %s' % (
                re.sub(r"\W", "_", label), first, last, self.now, self.cfg.command("farm", "bsub"),
                os.path.join(d, "lsf.%I.out"), os.path.join(d, "slice.sh"))
            code, out = sh(cmd)
            m = re.search(r"Job <(\d+)>", out)
            if code or not m:
                raise Stop("bsub refused the job.\n  command: %s\n  answer:  %s" % (cmd, out.strip()[-800:]))
            ids.append((m.group(1), first, last))
        self.active += [i for i, _, _ in ids]
        self.note("%s: LSF job %s, %d job(s) in %d element(s), %d at a time" % (
            label, " ".join(i for i, _, _ in ids), len(dirs), n, self.now))
        try:
            self._wait(ids, dirs, chunk, label)
        except KeyboardInterrupt:
            self.note("stopping LSF job " + " ".join(i for i, _, _ in ids))
            sh(["bkill"] + [i for i, _, _ in ids])
            raise
        finally:
            for i, _, _ in ids:
                self.active.remove(i)

    def _wait(self, ids, dirs, chunk, label):
        """Results are read from the disk; bjobs is asked rarely, and only to find the jobs that died."""
        gone, turn, shown = {}, 0, time.time()
        while True:
            left = [k for k, d in enumerate(dirs) if rc(d) is None]
            if not left:
                return
            waiting = set(k // chunk + 1 for k in left)
            if turn % 6 == 5 or len(left) == len([k for k in left if (k // chunk + 1) in gone]):
                states = {}
                for i, _, _ in ids:
                    code, out = sh(["bjobs", "-a", "-noheader", "-o", "jobindex stat exit_reason delimiter='|'", i])
                    for l in out.splitlines():
                        p = l.split("|")
                        if len(p) >= 2 and p[0].strip().isdigit():
                            states[int(p[0])] = (p[1].strip(), p[2].strip() if len(p) > 2 else "")
                for e in waiting:
                    st = states.get(e, ("GONE", ""))
                    if st[0] in ("DONE", "EXIT", "GONE", "ZOMBI"):
                        gone.setdefault(e, time.time())              # let the shared disk catch up
                        if time.time() - gone[e] > self.cfg.num("farm", "grace_s", 60):
                            for k in left:
                                if k // chunk + 1 == e:
                                    with open(os.path.join(dirs[k], "lost"), "w") as f:
                                        f.write("%s %s\n" % st)
                if all(time.time() - gone.get(e, time.time()) > self.cfg.num("farm", "grace_s", 60) for e in waiting):
                    return
            if time.time() - shown > 120:
                shown = time.time()
                self.note("%s: %d/%d done" % (label, len(dirs) - len(left), len(dirs)))
            turn += 1
            time.sleep(min(self.poll, 1 + turn))


def rc(d):
    try:
        with open(os.path.join(d, "rc")) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None
