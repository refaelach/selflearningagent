"""Try the night's own questions on the real agent before a pilot starts (GPU).

Loads the agent once and keeps it. Small Python jobs from this run's own S3 folder are run in name
order with `gen` (the agent before any sleep) and `out` (a folder that is copied back) in hand. A
file named GO ends it: the boot script then applies the last patches and starts the pilot on the
same box. With no job and no GO for --idle minutes it exits 3 and the box shuts down.

    python -u experiments/tooluse/tryout.py --s3 s3://<bucket>/runs/<RUN>/tryout --agent <name>
"""
import argparse
import contextlib
import os
import subprocess
import sys
import time
import traceback

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))


def next_job(names: list, done: set):
    """The next .py job in name order; "GO" when every job is done and GO is there; else None."""
    todo = sorted(n for n in names if n.endswith(".py") and n not in done)
    return todo[0] if todo else ("GO" if "GO" in names else None)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--s3", required=True)
    ap.add_argument("--agent", required=True)
    ap.add_argument("--work", default="/opt/run/tryout")
    ap.add_argument("--idle", type=float, default=50)
    a = ap.parse_args(argv)
    from sleepcycle.backends import HFTrainer
    from sleepcycle.config import AGENTS
    cfg = AGENTS[a.agent]
    gen = HFTrainer(cfg).generator_with(None)
    print("[tryout] agent:", gen.generate_many("Answer briefly.", ["Say ready."], max_new_tokens=8),
          flush=True)
    jobs, done, last = os.path.join(a.work, "jobs"), set(), time.time()
    os.makedirs(jobs, exist_ok=True)
    while True:
        subprocess.run(["aws", "s3", "sync", f"{a.s3}/jobs/", jobs, "--quiet"])
        name = next_job(os.listdir(jobs), done)
        if name == "GO":
            print("[tryout] GO", flush=True)
            return 0
        if name is None:
            if time.time() - last > a.idle * 60:
                print("[tryout] idle, stopping", flush=True)
                return 3
            time.sleep(10)
            continue
        out = os.path.join(a.work, "out", name[:-3])
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "log.txt"), "w", encoding="utf-8") as f, \
                contextlib.redirect_stdout(f):
            try:
                with open(os.path.join(jobs, name), encoding="utf-8") as src:
                    exec(compile(src.read(), name, "exec"), {"gen": gen, "out": out, "cfg": cfg,
                                                             "__name__": "tryout_job"})
                print("DONE")
            except Exception:
                traceback.print_exc(file=f)
        done.add(name)
        last = time.time()
        subprocess.run(["aws", "s3", "sync", os.path.join(a.work, "out"), f"{a.s3}/out", "--quiet"])
        print(f"[tryout] {name} done", flush=True)


if __name__ == "__main__":
    sys.exit(main())
