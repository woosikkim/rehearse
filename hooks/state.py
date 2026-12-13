"""One job file per activation, written only by hooks, under flock.

$CLAUDE_PLUGIN_DATA/sessions/<session_id>/<run_id>.json (else ~/.claude/rehearse/sessions/...) is the state every
decision reads. Each save also writes a copy to <root>/.rehearsal/<run_id>/state.json, which is all that
bin/rehearse (no plugin variables; possibly a sandboxed shell that cannot see the data folder) reads. An edited or
deleted copy changes no decision; a missing copy is written again on the next hook call.
"""
import contextlib
import datetime
import fcntl
import json
import os
import re
import secrets
import time

ASK = "start the rehearse:checker agent; it approves the result or says what is wrong"  # nobody there: the next step
WAIT = "the checker still runs in the background: end your turn and wait for its notification"
QUESTION = re.compile(r"？|\?(?![A-Za-z0-9_])")  # a typed question; the `?` inside a pasted web address does not count
LOCKED = ("try", "end.by_hand", "end.passed", "end.not_verified", "end.not_fixed")  # no project edits
NEXT = {"try": "do the job by hand on a small amount, then rehearse result, ask the user once; no way: rehearse wall",
        "make": "write the script from the noted steps, then rehearse check; no way works: rehearse wall",
        "check": "start the rehearse:checker agent",
        **{e: "the job ended: show the user the report the plugin wrote, then end the turn"
           for e in ("end.by_hand", "end.passed", "end.not_verified", "end.not_fixed")}}


def now(cur):
    """A stamp for ordering inside the job file: never earlier than the last one, even when the wall clock steps
    back between two hook processes (a WSL2 resync). A step back is noted once."""
    t = time.time()
    last = cur.get("clock") or 0
    if t < last - 0.05:
        cur.setdefault("notes", []).append("clock stepped back %.3f s between hook calls" % (last - t))
    t = max(t, last + 1e-6)
    cur["clock"] = t
    return t


def running(s):
    """"checker" while the checker runs in the background and has not stopped, else None."""
    sp = s.get("spawn") or {}
    return sp.get("kind") if sp.get("background") and not sp.get("stopped") else None


def next_step(s):
    """What to do next, from the job file alone (no plugin variables: bin/rehearse calls this in a sandboxed shell)."""
    if s.get("phase") != "try":
        return NEXT.get(s.get("phase"), "see the instructions")
    if not headless(s):  # after a replaced result the user is asked again
        return NEXT["try"].replace("once", "again") if s.get("replaced") else NEXT["try"]
    if not s.get("lines"):
        return "start the rehearse:checker agent first: it writes what must be true; no way: rehearse wall"
    if unpaired(s):
        return "do the job by hand, then rehearse result with a real value on every line; no way: rehearse wall"
    return ASK + "; no way: rehearse wall"


def unpaired(s):
    """Nobody there: the lines no row of the result names yet."""
    have = {x.get("line") for x in (s.get("result") or {}).get("rows") or []}
    return [x["id"] for x in s.get("lines") or [] if x["id"] not in have]


def find_job(run_id, hint=None):
    """A job file by id in the plugin data folder: the folder a known job file lives in, else the usual places."""
    roots = [os.path.dirname(os.path.dirname(hint))] if hint else []
    roots += [sessions_root(), os.path.expanduser("~/.claude/plugins/data/rehearse-rehearse/sessions")]
    for root in roots:
        try:
            for sid in os.listdir(root):
                path = os.path.join(root, sid, run_id + ".json")
                if os.path.isfile(path):
                    return load(path)
        except OSError:
            continue
    return None


def newest_for_cwd(cwd):
    """For `rehearse feedback`: the newest run, in any phase, whose run folder is in cwd or an ancestor."""
    d = os.path.realpath(cwd)
    while True:
        rd = os.path.join(d, ".rehearsal")
        if os.path.isdir(rd):
            for run in sorted(os.listdir(rd), reverse=True):
                s = load(os.path.join(rd, run, "state.json"))
                if s:
                    return s
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def sessions_root():
    data = os.environ.get("CLAUDE_PLUGIN_DATA")
    return os.path.join(data, "sessions") if data else os.path.expanduser("~/.claude/rehearse/sessions")


def session_dir(session_id):
    return os.path.join(sessions_root(), re.sub(r"[^\w.-]", "_", str(session_id)) or "_")


def load(path):
    """A job file, or None. Only a job of this version (frame 5) is read: an older one (the staged job of versions 3
    and 4, a 2.0.1 run file) is never the current job, and is never changed."""
    try:
        with open(path, encoding="utf-8") as f:
            s = json.load(f)
        return s if isinstance(s, dict) and s.get("frame") == 5 else None
    except (OSError, ValueError):
        return None


def live(s):
    """A job still governs the session until it is cancelled or closed (its last Stop was allowed)."""
    return bool(s) and s.get("phase") != "done.cancelled" and not s.get("closed")


def mirror_path(s):
    return os.path.join(s["run_folder"], "state.json")


def _write(path, s):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def _save(s):
    _write(s["path"], s)
    _write(mirror_path(s), s)


def ensure_mirror(s):
    if not os.path.exists(mirror_path(s)):
        _write(mirror_path(s), s)


def newest(session_id):
    """The session's newest run in any phase. Read-only."""
    d = session_dir(session_id)
    try:
        names = sorted((n for n in os.listdir(d) if n.endswith(".json")), reverse=True)
    except OSError:
        return None
    return load(os.path.join(d, names[0])) if names else None


def current(session_id):
    """The session's newest run unless it was cancelled or closed; None otherwise. Read-only."""
    s = newest(session_id)
    return s if live(s) else None


def find_for_cwd(cwd):
    """For bin/rehearse: the newest live run whose run folder is in cwd or an ancestor, from the copy. Read-only."""
    d = os.path.realpath(cwd)
    while True:
        rd = os.path.join(d, ".rehearsal")
        if os.path.isdir(rd):
            for run in sorted(os.listdir(rd), reverse=True):
                s = load(os.path.join(rd, run, "state.json"))
                if live(s):
                    return s
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


STAMP = "%Y%m%dT%H%M%S%fZ"


def _stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime(STAMP)


def headless(s):
    """Nobody can answer (evals, scripts): the checker approves the result in place of the yes."""
    return bool(s.get("headless"))


def new_run(session_id, root, request, fp, headless=False, task=None, websearch=True):
    """A new job in try. The key stays run_id: the hook's result matching reads it."""
    ts = _stamp()
    try:  # newest() and find_for_cwd() sort by this prefix: it must sort after every earlier job of the session,
        names = sorted(n for n in os.listdir(session_dir(session_id)) if n.endswith(".json"))  # whatever the clock did
    except OSError:
        names = []
    if names and ts <= names[-1].split("-")[0]:
        last = datetime.datetime.strptime(names[-1].split("-")[0], STAMP).replace(tzinfo=datetime.timezone.utc)
        ts = (last + datetime.timedelta(microseconds=1)).strftime(STAMP)
    run_id = ts + "-" + secrets.token_hex(3)
    root = os.path.realpath(root)
    folder = os.path.join(root, ".rehearsal", run_id)
    os.makedirs(os.path.join(folder, "fixtures"), exist_ok=True)
    os.makedirs(session_dir(session_id), exist_ok=True)
    s = dict(run_id=run_id, session_id=session_id, path=os.path.join(session_dir(session_id), run_id + ".json"),
             frame=5, phase="try", root=root, fp_activation=fp, created=[], produced=[],
             headless=headless, task=task, websearch=websearch,  # at activation; later checks read the job file
             run_folder=folder, request=request, prompts=[], stop_reason=None, fixtures=[], notes=[], results_read=0,
             user_words=[], created_at=time.time(), updated_at=time.time())
    _save(s)
    return s


@contextlib.contextmanager
def locked(s):
    """Reload the state under its lock, let the caller change it, write it back."""
    with open(s["path"] + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        cur = load(s["path"]) or s
        yield cur
        cur["updated_at"] = time.time()
        _save(cur)
