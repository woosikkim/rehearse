#!/usr/bin/env python3
"""rehearse: the single hook entry. Reads one Claude Code hook payload on stdin, dispatches on hook_event_name.

UserPromptSubmit: activation, `rehearse stop`, `rehearse job`, the user's words.
PreToolUse: the edit gate in the locked phases; the plugin's own records; created files may not run there.
PostToolUse(Failure): the log, REHEARSE-RESULT lines from bin/rehearse, the user's answers in the question dialog.
The Agent tool's events and SubagentStop go to frame5.agent: the checker. Stop: when the turn may end.
Fails open: any error or malformed input exits 0 with no decision.
"""
import json
import os
import re
import shutil
import signal
import traceback
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fingerprint as F  # noqa: E402
import frame5 as F5  # noqa: E402
import log as L  # noqa: E402
import provenance as P  # noqa: E402
import state as S  # noqa: E402

EDIT_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
ACTIVATE = re.compile(r"^(?:/rehearse(?::rehearse)?(?:\s+|$)|(?:rehearse|diy)(?:\s*:\s*|\s+))(.*)$", re.I | re.S)
LONG_RUN = re.compile(r"(?:^|[\s;&|(])(?:\S*rehearse|\$\w+)\s+check\b")
BIN = os.path.join(os.path.dirname(HERE), "bin", "rehearse")
BASH_CAP_MS = 600000  # Claude Code's largest Bash timeout; rehearse check gets it so a slow script is not cut off
# harness and other agents' messages that arrive as prompts: never the user's words (an agent's was stored as theirs once)
WRAPPED = re.compile(r"<(?:task-notification|system-reminder|agent-message|teammate-message|cross-session-message)\b")
PLUGIN_FILES = ("results.jsonl", "state.json", "commands.jsonl", "log.md", "report.md")  # the run folder's own records


def status_line(s):
    return "[rehearse] job %s, phase %s · next: %s" % (s["run_id"], s["phase"], S.next_step(s))


def context(event, text):
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}


def deny(s, why):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": "rehearse: %s.\n%s" % (why, status_line(s))}}


def block(s, why):
    return {"decision": "block", "reason": "rehearse: %s.\n%s" % (why, status_line(s))}


def option(name, default):
    # A saved plugin setting, else a plain variable, else the EVAL_ form (the only
    # kind of variable `claude plugin eval` lets through), else the default.
    return (os.environ.get("CLAUDE_PLUGIN_OPTION_" + name) or os.environ.get("REHEARSE_" + name)
            or os.environ.get("EVAL_REHEARSE_" + name) or default)


def instruction(name):
    try:
        with open(os.path.join(HERE, "instructions", name), encoding="utf-8") as f:
            return f.read().rstrip()
    except OSError:
        return "[rehearse] instructions pending: %s" % name


# ---------- UserPromptSubmit ----------

def user_said(cur, text):
    """Every message the user sends, with its stamp: what `rehearse yes --says` must match."""
    cur.setdefault("user_words", []).append({"text": text, "at": S.now(cur)})


class TooBig(Exception):  # not an OSError: fingerprint's own handlers must let it through
    pass


def activation_snapshot(root):
    """The folder snapshot under one deadline, git calls included (4.0.1): Claude Code cancels this hook at 30 s
    without a word, so past the budget no job starts and the user is told why."""
    def stop(*_):
        raise TooBig()
    os.environ["GIT_OPTIONAL_LOCKS"] = "0"  # a `git status` killed at the deadline would leave .git/index.lock behind
    signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, float(option("START_BUDGET", "20")))  # seconds; a slow drive can be given more
    try:
        return F.fingerprint(root)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


def on_prompt(p, sid):
    if str((S.current(sid) or {}).get("phase")).startswith("end."):  # a new prompt means its turn is over (Esc: no Stop)
        F5.turn_end(S.current(sid))  # closes it
    prompt = str(p.get("prompt") or "").strip()
    if WRAPPED.match(prompt):  # a background agent's completion, delivered as a user message: not the user
        return None
    m = ACTIVATE.match(prompt)
    rest = m.group(1).strip() if m else None
    stop = re.match(r"stop(?:\s+(\S.*))?$", rest, re.I | re.S) if rest is not None else None
    s = S.current(sid)
    if stop:  # `rehearse stop [<reason>]`
        if not s:
            return None
        with S.locked(s) as cur:
            cur.update(phase="done.cancelled", stop_reason=(stop.group(1) or "").strip() or None)
            cur["notes"].append("cancelled by user" + (": " + cur["stop_reason"] if cur["stop_reason"] else ""))
        return {"systemMessage": "rehearse stopped (job %s cancelled)" % s["run_id"]}
    if rest is not None and rest.lower() == "job":  # a status question, never a new job
        msg = F5.job_text(s) if s else "no active rehearse job"
        return dict(context("UserPromptSubmit", msg), systemMessage=msg)
    if s:
        with S.locked(s) as cur:
            user_said(cur, prompt)
        return None
    if rest is None:
        return None
    root = p.get("cwd") or os.getcwd()
    headless = (option("HEADLESS", "").lower() in ("1", "true", "yes")
                or option("CONFIRM_ENDING", "true").lower() in ("false", "0", "no"))  # the old spelling of headless
    websearch = str(option("WEBSEARCH", "1")).strip().lower() not in ("0", "false", "no", "off")
    try:
        fp = activation_snapshot(root)
    except TooBig:
        msg = "rehearse did not start: this folder is too big to snapshot. Start in a smaller folder."
        return dict(context("UserPromptSubmit", "[rehearse] " + msg + " No job was started: do no work on the task, "
                                                "and tell the user this line."), systemMessage=msg)
    s = S.new_run(sid, root, prompt, fp, headless, rest, websearch)
    text = instruction("try.md") + "\n[rehearse] job %s activated\n%s\ncommand: rehearse (if not on PATH: %s)" % (
        s["run_id"], F5.start(s), BIN)
    return dict(context("UserPromptSubmit", text), systemMessage="rehearse is on — type `rehearse stop` to stop")


# ---------- PreToolUse ----------

def new_code_file(s, path):
    """A project code file present now and absent at the job start, that no program produced. Decided from the
    job-start snapshot and git alone: the snapshot lists every untracked or changed code file (in git) or every
    code file (outside git), so absence means new; a file's modification time is never read (the OS stamps it
    with a wall clock that can step back)."""
    if not F.is_code(path) or path in s["produced"] or F.kind(s["root"], path) != "code":
        return False
    rel = os.path.relpath(path, s["root"])
    if rel in s["fp_activation"]["files"]:
        return False
    if s["fp_activation"].get("git"):
        tracked = F._git(s["root"], "ls-files", "--error-unmatch", "--", rel)
        if tracked and tracked.returncode == 0:
            return False
    return os.path.isfile(path)


def updated(tin, text, model):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": dict(
        tin, prompt=text, model=model, run_in_background=False)}}  # the agent waits instead of polling (probe P16)


OWN_BIN = os.path.join(os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")), "bin", "rehearse")
SUBCOMMANDS = r"(?:fetch|job|feedback|result|yes|check|wall)\b"


def foreign_rehearse(command):
    """A rehearse command in `command` that is not this plugin's copy, or None: an absolute <other>/bin/rehearse,
    or a bare `rehearse <subcommand>` that PATH resolves elsewhere (a session started from inside another Claude
    Code session inherits the installed plugin's bin, and its CLI would then act on this job)."""
    for m in re.finditer(r"(?:^|[\s;&|(=])(/\S*/bin/rehearse)(?=\s|$)", command):
        if os.path.realpath(m.group(1)) != OWN_BIN:
            return m.group(1)
    if re.search(r"(?:^|[\s;&|(])rehearse\s+" + SUBCOMMANDS, command):
        found = shutil.which("rehearse")
        if found and os.path.realpath(found) != OWN_BIN:
            return found
    return None


def on_pre(p, sid):
    s = S.current(sid)
    if not s:
        return None
    tool = p.get("tool_name")
    tin = p.get("tool_input") if isinstance(p.get("tool_input"), dict) else {}
    cwd = p.get("cwd") or s["root"]
    if tool == "Bash":
        other = foreign_rehearse(str(tin.get("command") or ""))
        if other:
            return deny(s, "%s is another copy of rehearse, not this plugin's; this job's command is %s: use that "
                           "path" % (other, OWN_BIN))
    locked = s["phase"] in S.LOCKED
    # the plugin's own records in the run folder are written by the plugin only, in every phase, for any caller:
    # results.jsonl is what the hook reads, commands.jsonl is what citations cite, state.json is what bin reads
    # ponytail: edit tools and shell write targets only; a script opening the file for append is not seen
    own = {os.path.realpath(os.path.join(s["run_folder"], n)) for n in PLUGIN_FILES}
    need = "edits are locked until %s, and once the job has ended" % (
        "the checker approves the result" if S.headless(s) else "the user's yes")
    if tool in EDIT_TOOLS:
        path = tin.get("file_path") or tin.get("notebook_path")
        if not path:
            return None
        real = P.realpath(cwd, path)
        if real in own:
            return deny(s, "%s is the plugin's own record; it is written by the plugin only" % path)
        if locked and F.kind(s["root"], real):
            return deny(s, "%s; %s is project code" % (need, path))
        if tool == "Write" and not os.path.exists(real):
            with S.locked(s) as cur:
                cur["created"].append(real)
        return None
    if tool != "Bash":
        return None
    segs = P.parse(str(tin.get("command") or ""), cwd)
    for seg in segs:
        for t in seg["targets"]:
            if t in own:
                return deny(s, "this command writes %s, the plugin's own record; it is written by the plugin only" % t)
    if locked:
        for seg in segs:
            for t in seg["targets"]:
                if F.kind(s["root"], t) == "code":
                    return deny(s, "%s; this command writes the code file %s" % (need, t))
        made = set()  # outputs of earlier segments of this same command (cc -o prog x.c && ./prog)
        created = set(s["created"])
        for seg in segs:
            pp = seg["pp"]
            # not for the checker: it runs the helpers it wrote; each subagent call names it (probes P1, P18d)
            if pp and os.path.isabs(pp) and pp not in made and p.get("agent_type") != F5.CHECKER and (
                    pp in created or new_code_file(s, pp)):
                return deny(s, "%s was created during this job; it may not run while edits are locked. Run "
                               "programs that existed when the job started" % pp)
            made.update(seg["outputs"])
    targets = [t for seg in segs for t in seg["targets"]]
    outputs = [o for seg in segs for o in seg["outputs"]]
    if targets or outputs:
        with S.locked(s) as cur:
            cur["created"] += [t for t in targets if t not in cur["created"]]
            cur["produced"] += [o for o in outputs if o not in cur["produced"]]
    if LONG_RUN.search(str(tin.get("command") or "")):
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": dict(tin, timeout=BASH_CAP_MS)}}
    return None


# ---------- PostToolUse ----------

def scratch(root, real):
    """A scratch edit: a code file outside the project. Logged, never refused."""
    return F.is_code(real) and not real.startswith(os.path.realpath(root) + os.sep)


def drain(cur):
    """Self-healing: apply every record the CLI wrote that no hook call has read yet (a PostToolUse that was
    missed, timed out or failed open), before any decision rests on it."""
    recorded, cur["results_read"] = L.new_results(cur["run_folder"], cur.get("results_read", 0))
    out = []
    for res in (r for r in recorded if r.get("run") == cur["run_id"]):
        F5.apply(cur, res, out)
    if out:
        cur["notes"].append("applied at a later hook call: " + " ".join(out))
    return recorded


def results(text):
    """Every REHEARSE-RESULT object in the output, in order (`$R result ... && $R job` prints two)."""
    out = []
    for ln in text.splitlines():
        if ln.startswith("REHEARSE-RESULT "):
            try:
                res = json.loads(ln[len("REHEARSE-RESULT "):])
            except ValueError:
                continue
            if isinstance(res, dict):
                out.append(res)
    return out


def note(event, msgs):
    return context(event, "\n".join("rehearse: " + m for m in msgs)) if msgs else None


def on_post(p, sid):
    s = S.current(sid)
    if not s:
        return None
    tool = p.get("tool_name")
    tin = p.get("tool_input") if isinstance(p.get("tool_input"), dict) else {}
    cwd = p.get("cwd") or s["root"]
    event = p.get("hook_event_name")
    msgs, refused = [], False
    if tool in EDIT_TOOLS:
        path = tin.get("file_path") or tin.get("notebook_path")
        real = P.realpath(cwd, path) if path else None
        if real and (F.kind(s["root"], real) or scratch(s["root"], real)):
            with S.locked(s) as cur:
                L.log_edit(cur["run_folder"], tool, path, cur["phase"])
        return None
    if tool == "AskUserQuestion":
        resp = p.get("tool_response") if isinstance(p.get("tool_response"), dict) else {}
        answers = resp.get("answers") if isinstance(resp.get("answers"), dict) else {}
        answers = [str(a).strip() for a in answers.values() if str(a).strip()]
        if answers:  # the first answer counts as the user's message, as a typed one does
            with S.locked(s) as cur:
                user_said(cur, answers[0])
        return None
    if tool in L.SEARCH_TOOLS:  # a search is a logged step a wall can cite
        with S.locked(s) as cur:
            L.log_command(cur["run_folder"], "%s: %s" % (tool, tin.get("query") or tin.get("url") or ""),
                          L.output_text(p), cur["phase"], tool=tool)
        return None
    if tool != "Bash":
        return None
    cmd = str(tin.get("command") or "")
    out = L.output_text(p)
    segs = P.parse(cmd, cwd)
    with S.locked(s) as cur:
        # The CLI records every result in the run folder before printing it (results.jsonl); the hook reads that
        # record, so a filter on the output (head, tail -c, cut, a redirect) loses nothing. A printed line with an
        # id is only an echo (cat log.md); lines without one (an older CLI, a test) still count when the command
        # names rehearse (`R=/path/bin/rehearse; $R result` names it through a variable).
        recorded, cur["results_read"] = L.new_results(cur["run_folder"], cur.get("results_read", 0))
        plain = any(seg["prog"] == "rehearse" or os.path.basename(seg["pp"] or "") == "rehearse" for seg in segs)
        named = plain or bool(re.search(r"(?<![\w-])rehearse(?![\w-])", cmd))
        found = recorded + ([r for r in results(out) if not r.get("id")] if named else [])
        L.log_command(cur["run_folder"], cmd, out, cur["phase"], [r.get("kind") for r in found])
        if plain or found:
            if not found:
                msgs.append("no result recorded for this rehearse command; run it again on its own, from the project")
            for res in (r for r in found if r.get("run") == cur["run_id"]):
                refused = F5.apply(cur, res, msgs) or refused
    if not msgs:
        return None
    return block(cur, "\n".join(msgs)) if refused else note(event, msgs)


# ---------- Stop ----------

def on_stop(p, sid):
    s = S.current(sid)
    if not s:
        return None
    with S.locked(s) as cur:
        if drain(cur):  # the AI's own results, if a hook call was missed: the turn end reads them
            s = cur
    why = F5.turn_end(s)
    return block(s, why) if why else None


def main():
    try:
        p = json.loads(sys.stdin.read())
    except ValueError:
        return
    if not isinstance(p, dict) or not p.get("hook_event_name"):
        return
    sid = str(p.get("session_id") or "no-session")
    s = S.current(sid)
    if s:
        S.ensure_mirror(s)
    handler = {"UserPromptSubmit": on_prompt, "PreToolUse": on_pre, "PostToolUse": on_post,
               "PostToolUseFailure": on_post, "Stop": on_stop}.get(p["hook_event_name"])
    if p.get("tool_name") == "Agent" or p["hook_event_name"] == "SubagentStop":  # the checker's rules
        handler = (lambda p, sid: F5.agent(p, s, sys.modules[__name__])) if s else None  # noqa: E731
    out = handler(p, sid) if handler else None
    if out:
        print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # a hook bug must never block the user, but it must not pass in silence either
        log = os.path.join(os.path.dirname(S.sessions_root()), "hook-errors.log")
        try:
            os.makedirs(os.path.dirname(log), exist_ok=True)
            with open(log, "a", encoding="utf-8") as f:
                f.write("%s\n%s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), traceback.format_exc()))
        except OSError:
            pass
        print(json.dumps({"systemMessage": "rehearse: hook error; this check did not run; see %s" % log}))
    sys.exit(0)
