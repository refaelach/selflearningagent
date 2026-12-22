"""Keep the box when the pilot fails or ends, and take a fix without losing it.

The boot script applies every patch in /opt/final, starts run.py and shuts the box down when it
ends. A new box costs twenty minutes and may not be there. So run.py starts itself here as a child:

  - a patch that is new in the run's S3 folder final/ stops the child, is applied, tested, and the
    child starts again; it goes on from state.json;
  - when the child fails or ends, the box waits for such a patch, at most `idle` minutes;
  - a file named STOP in final/ ends it at once and the box shuts down.

Only on a box with the file /opt/supervise in it (its text: the S3 address of the run).
"""
import os
import signal
import subprocess
import sys
import time

MARK = "/opt/supervise"


def new_fixes(listed: list, applied: set) -> list:
    return sorted(n for n in listed if (n.endswith(".b64") or n == "STOP") and n not in applied)


def loop(start, fetch, apply, stop, idle_s: float, poll_s: float = 20, clock=time.time,
         sleep=time.sleep) -> int:
    """start() -> process; fetch() -> names of new patches; apply(names) -> bool; stop(process)."""
    p, ended_at, code = start(), None, 1
    while True:
        names = fetch()
        if "STOP" in names:
            if p is not None:
                stop(p)
            return code
        if names:
            if p is not None:
                stop(p)
            p, ended_at, code = (start(), None, 1) if apply(names) else (None, clock(), 1)
        elif p is not None and p.poll() is not None:
            code = p.returncode
            print("[supervise] the pilot " + ("is done" if code == 0 else f"failed (exit {code})")
                  + "; the box stays up", flush=True)
            p, ended_at = None, clock()
        elif p is None and clock() - ended_at > idle_s:
            print("[supervise] nothing came, stopping", flush=True)
            return code
        sleep(poll_s)


def jobs_first(here: str = os.path.dirname(os.path.abspath(__file__))) -> None:
    """If a patch brought a file TRYOUT (its text: "<name> <agent>"), run the small GPU jobs in the
    run's S3 folder <name>/jobs/ (tryout.py) until GO is there, once, then go on with the pilot."""
    ask = os.path.join(here, "TRYOUT")
    if not os.path.exists(ask):
        return
    name, agent = open(ask, encoding="utf-8").read().split()
    if os.path.exists(f"/opt/{name}.done"):
        return
    dest = open(MARK, encoding="utf-8").read().strip()
    # its own process: the GPU is empty again when the pilot loads the agent
    subprocess.run([sys.executable, "-u", os.path.join(here, "tryout.py"), "--s3", f"{dest}/{name}",
                    "--agent", agent, "--work", f"/opt/run/{name}", "--idle", "300"], check=True)
    open(f"/opt/{name}.done", "w").close()


def run(argv: list, idle_min: float = 720) -> int:
    dest = open(MARK, encoding="utf-8").read().strip()
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    here = "/opt/final"
    applied = set(os.listdir(here))

    def start():
        return subprocess.Popen([sys.executable, "-u"] + argv, cwd=repo, start_new_session=True,
                                env=dict(os.environ, PILOT_SUPERVISED="1"))

    def fetch():
        subprocess.run(["aws", "s3", "sync", dest + "/final/", here, "--quiet"])
        return new_fixes(os.listdir(here), applied)

    def apply(names):
        for n in names:
            applied.add(n)
            r = subprocess.run(["bash", "-c", "set -o pipefail; base64 -d \"$0\" | xz -d | git apply",
                                os.path.join(here, n)], cwd=repo)
            print(f"[supervise] patch {n}: " + ("applied" if r.returncode == 0 else "FAILED"),
                  flush=True)
            if r.returncode:
                return False
        env = {k: v for k, v in os.environ.items() if k != "AGENT_USER_PREFIX"}
        ok = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=repo, env=env).returncode == 0
        print("[supervise] tests " + ("passed, starting again" if ok else "FAILED"), flush=True)
        return ok

    def stop(p):
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
        for arm in ("hermes", "dreamer"):          # what an agent left running
            subprocess.run(["pkill", "-9", "-u", os.environ.get("AGENT_USER_PREFIX", "agent-") + arm])
    return loop(start, fetch, apply, stop, idle_min * 60)
