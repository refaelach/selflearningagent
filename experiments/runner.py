"""Job runner for a GPU box that stays up between tests.

The box loads a model once and keeps it on the GPU. Jobs are JSON files in S3; the runner checks
for new ones, runs them in this process (so the loaded model is reused) and writes the results
back. It stops after IDLE minutes with no job; the boot script then shuts the box down.

    python -u experiments/runner.py --s3 s3://<bucket>/runner/<RUN> --idle 45

S3 layout under --s3:
    jobs/<name>.json      one job, run in name order, each once
    <patch>.b64           code patches a job names (xz + base64 git diffs), applied in order
    out/<name>/           the job's output, run.log and DONE (its status)

A job: {"patches": ["fix19.b64"], "organizers": "mistral-small-3.1-24b",
        "methods": "organizer,factlog", "day": "/opt/day"}
Patches that touch only experiment or organizer code are reloaded in place. A patch that touches
sleepcycle/backends.py restarts the runner (the loaded model is lost; jobs already done stay done).
"""
import argparse
import contextlib
import importlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import time
import traceback

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
CHECK = os.path.join(ROOT, "experiments", "context_loss", "organize_check.py")
RELOAD = ["sleepcycle.config", "sleepcycle.reward", "sleepcycle.day", "sleepcycle.organize",
          "sleepcycle.factlog"]


def pending(names: list, done: set) -> list:
    """Job names not run yet, in name order."""
    return sorted(n for n in names if n.endswith(".json") and n[:-5] not in done)


def touched(patch_text: str) -> set:
    """Files a git diff changes."""
    return {l.split(" b/", 1)[1] for l in patch_text.splitlines()
            if l.startswith("diff --git ") and " b/" in l}


def needs_restart(files: set) -> bool:
    """A patch to any sleepcycle module that load_check() does not reload (backends.py, nrem.py,
    ...) needs a fresh process, or the job would run stale code without a word."""
    reloadable = {m.replace(".", "/") + ".py" for m in RELOAD}
    return any(f.startswith("sleepcycle/") and f.endswith(".py") and f not in reloadable
               for f in files)


def sh(cmd: list, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def load_check():
    for m in RELOAD:
        if m in sys.modules:
            importlib.reload(sys.modules[m])
    spec = importlib.util.spec_from_file_location("organize_check", CHECK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_LOADED = {"model": None}   # the model whose files are on disk, kept between jobs


def _model_of(name: str):
    from sleepcycle.config import ORGANIZERS
    return ORGANIZERS[name].model_id


def _drop(model_id: str):
    from sleepcycle.backends import drop_from_cache
    drop_from_cache(model_id)


def run_job(job: dict, out: str, check=None, model_of=_model_of, drop=_drop) -> str:
    """Run one organizer job with the model kept loaded. A job on another model first deletes
    the old one (two 24B models don't fit the disk). Returns a one-line status."""
    check = check or load_check()
    names = job.get("organizers", "mistral-small-3.1-24b").split(",")
    methods = job.get("methods", "organizer").split(",")
    errors = []
    for name in names:
        mid = model_of(name)
        if mid and _LOADED["model"] and mid != _LOADED["model"]:
            drop(_LOADED["model"])
        _LOADED["model"] = mid or _LOADED["model"]
        res = check.run_one(name, job["day"], out, methods, keep=True) or {}
        each = res.values() if len(methods) > 1 else [res]
        errors += [f"{name}: {r['error']}" for r in each if isinstance(r, dict) and "error" in r]
    return "ok" if not errors else "error: " + "; ".join(errors)[:300]


class Tee(io.TextIOBase):
    def __init__(self, *streams):
        self.streams = streams

    def write(self, s):
        for st in self.streams:
            st.write(s)
            st.flush()
        return len(s)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--s3", required=True)
    ap.add_argument("--idle", type=float, default=45, help="minutes with no job before stopping")
    ap.add_argument("--work", default="/opt/run/runner")
    a = ap.parse_args(argv)
    os.makedirs(os.path.join(a.work, "jobs"), exist_ok=True)
    state = os.path.join(a.work, "done.json")
    done = set(json.load(open(state))) if os.path.exists(state) else set()
    pfile = os.path.join(a.work, "patches.json")
    applied = set(json.load(open(pfile))) if os.path.exists(pfile) else set()
    last = time.time()
    print(f"[runner] watching {a.s3}/jobs/, stop after {a.idle} idle minutes", flush=True)
    while True:
        sh(["aws", "s3", "sync", f"{a.s3}/jobs/", os.path.join(a.work, "jobs"), "--quiet"])
        todo = pending(os.listdir(os.path.join(a.work, "jobs")), done)
        if not todo:
            if time.time() - last > a.idle * 60:
                print("[runner] idle, stopping", flush=True)
                return 0
            time.sleep(30)
            continue
        name = todo[0][:-5]
        out = os.path.join(a.work, "out", name)
        os.makedirs(out, exist_ok=True)
        job = json.load(open(os.path.join(a.work, "jobs", todo[0])))
        print(f"[runner] job {name}: {json.dumps(job)}", flush=True)
        restart = False
        status = "ok"
        with open(os.path.join(out, "run.log"), "a", encoding="utf-8") as logf, \
                contextlib.redirect_stdout(Tee(sys.__stdout__, logf)), \
                contextlib.redirect_stderr(Tee(sys.__stderr__, logf)):
            try:
                for p in job.get("patches", []):
                    if p in applied:
                        continue
                    r = sh(["aws", "s3", "cp", f"{a.s3}/{p}", "-"])
                    diff = sh(["bash", "-c", "base64 -d | xz -d"], input=r.stdout).stdout
                    g = sh(["git", "apply"], input=diff, cwd=ROOT)
                    if g.returncode:
                        raise RuntimeError(f"patch {p} failed: {g.stderr[:300]}")
                    applied.add(p)
                    restart |= needs_restart(touched(diff))
                    print(f"[runner] applied {p}", flush=True)
                if not restart:
                    status = run_job(job, out)
            except Exception as e:
                traceback.print_exc()
                status = f"error: {type(e).__name__}: {str(e)[:300]}"
        json.dump(sorted(applied), open(os.path.join(a.work, "patches.json"), "w"))
        if restart:
            print("[runner] a sleepcycle module changed: restarting, the model will load again",
                  flush=True)
            os.execv(sys.executable, [sys.executable, "-u"] + sys.argv)
        with open(os.path.join(out, "DONE"), "w") as f:
            f.write(status + "\n")
        done.add(name)
        json.dump(sorted(done), open(state, "w"))
        sh(["aws", "s3", "sync", os.path.join(a.work, "out", name), f"{a.s3}/out/{name}", "--quiet",
            "--exclude", "*.safetensors"])
        print(f"[runner] job {name}: {status}", flush=True)
        last = time.time()


if __name__ == "__main__":
    sys.exit(main())
