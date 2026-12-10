"""rehearse 5.0, the new frame: the try, the result, the user's yes, the check.

The job file is made by S.new_run unchanged, then marked frame 5 in phase try. The hook comes here only for a job
with frame 5, so a job without it never reaches this module. bin/rehearse asks `refused` before a command prints
anything; the hook asks again past it, sources and all, so a printed or appended result line meets the same rule.
"""
import os
import re

import ending as E
import fingerprint as F
import log as L
import provenance as P
import state as S

CHECKS = ("equals", "contains", "regex")  # a result row's checks: each is judged against its cited source


def start(s):
    """Mark a job from S.new_run as frame 5 in try; return the activation's line about who can answer."""
    with S.locked(s) as cur:
        cur.update(frame=5, phase="try")
    if S.headless(cur):
        return "headless: nobody is there to answer; after the result, rehearse yes with no words"
    return "a person is there: after the result, show them its table, ask once, then stop and wait"


def table(rows):
    cell = lambda x: str(x).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    return "\n".join(["| what | check | value | source |", "|---|---|---|---|"] + [
        "| %s |" % " | ".join(cell(r.get(k)) for k in ("requirement", "check", "value", "cite")) for r in rows])


def refused(s, kind, says=None, rows=None, check=None):
    """Why `rehearse result`, `yes` or `check` is refused now, or None. The result: each value word for word in its
    cited source (a regex matches it). The yes: one whole message the user sent after the result was registered
    (stamps from the job file, never a raw clock), and not a question. The check: its command starts the listed
    scripts and nothing else, read from the project root, where it runs."""
    want = "make" if kind == "check" else "try"
    if s.get("phase") != want:
        return "rehearse %s is accepted in %s; the job is in %s" % (kind, want, s.get("phase"))
    if kind == "check":
        cmd, scripts, parts = (check.get(k) for k in ("cmd", "scripts", "parts"))
        if not (isinstance(cmd, str) and isinstance(scripts, list) and scripts and isinstance(parts, list)
                and all(isinstance(x, str) for x in scripts) and all(isinstance(x, dict) and isinstance(
                    x.get("text"), str) and x["text"].strip() and isinstance(x.get("cite"), str) for x in parts)):
            return "a check names the command, one or more scripts and its parts, each with its own cite"
        missing = [x for x in scripts if not os.path.isfile(os.path.join(s["root"], x))]
        if missing:
            return "no such script: " + ", ".join(missing)
        files = {os.path.realpath(os.path.join(s["root"], x)) for x in scripts}
        progs = [g["pp"] for g in P.parse(cmd, s["root"])]
        if not progs or not all(x and os.path.realpath(x) in files for x in progs):
            return "--run must start the listed scripts and nothing else; it starts %s" % (
                ", ".join(map(str, progs)) or "nothing")
        return None
    changed = F.code_change(s["fp_activation"], F.fingerprint(s["root"]))  # a script or git the lock could not see
    if changed:
        return "code changed while edits were locked: %s; put them back, then run this again" % ", ".join(changed)
    r = s.get("result")
    if kind == "result":
        if not (isinstance(rows, list) and rows and all(isinstance(x, dict) and x.get("check") in CHECKS for x in rows)):
            return "a result is one or more rows, and the check is equals, contains or regex"
        return "; ".join(E.validate(rows, E.sources(s))) or None
    if r and S.headless(s):
        return None
    if not r:
        return "no result is registered: rehearse result first, show the user its table, ask once"
    says = str(says or "").strip()
    words = [w.get("text", "").strip() for w in s.get("user_words") or [] if w.get("at", 0) > r["at"]]
    if not says or says not in words:
        return ("--says must be one whole message the user sent after the result was registered, word for word; "
                "if they said what is wrong, record no yes: keep trying and register a new result")
    if S.QUESTION.search(says):
        return "a question is not a yes: answer it, then ask again"
    return None


def apply(cur, res, msgs):
    """A frame-5 job's command result; every old kind is ignored here. True when the record is refused."""
    kind = res.get("kind")
    if kind == "fetch" and res.get("ok") and isinstance(res.get("fixture"), str):
        cur["fixtures"].append(res["fixture"])
    if kind not in ("result", "yes", "check") or not res.get("ok"):
        return False
    try:  # a line the checks cannot read (a NUL byte, an unreadable script) is refused: a raise stops every later hook
        why = refused(cur, kind, res.get("says"), res.get("rows"), res)
        if kind == "check" and not why:  # the hook cannot run the command again: check A's count is from the line
            why = "; ".join(untraced(cur, res)) or (
                None if res.get("a") == len(cur["result"]["rows"]) else "check A did not pass every row")
    except Exception as x:
        why = "this %s line could not be checked: %s: %s" % (kind, type(x).__name__, x)
    if why:
        msgs.append(why)
        return True
    if kind == "check":
        cur["phase"] = "check"
        cur["check"] = dict({k: res[k] for k in ("cmd", "scripts", "parts", "a")}, b=len(res["parts"]),
                            fp=F.fingerprint(cur["root"]), at=S.now(cur),  # sigs: a script the snapshot skips
                            sigs={x: F._sig(os.path.join(cur["root"], x)) for x in res["scripts"]})
        msgs.append("the check passed and is recorded. Next: " + S.next_step(cur))
        return False
    if kind == "result":
        cur["result"] = {"rows": res.get("rows") or [], "at": S.now(cur)}
        msgs.append("result registered: show the user its table and ask once: is this the result you want? " + (
            "Nobody is there: rehearse yes" if S.headless(cur) else "Then stop and wait"))
        return False
    cur["yes"] = {"says": None if S.headless(cur) else str(res["says"]).strip(), "at": S.now(cur)}
    if not res.get("once"):
        cur["phase"] = "make"
        msgs.append("the yes is recorded; edits are open. Next: " + S.next_step(cur))
        return False
    # not done.*: the old hook skips a done.* job, and report.md must stay the plugin's until the turn ends
    cur["phase"] = "end.by_hand"
    path = os.path.join(cur["run_folder"], "report.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(["done by hand: no script was built", "", "## The request", cur.get("request") or "", "",
                           "## The user's yes", cur["yes"]["says"] or "no person saw the result", "",
                           "## The result", table(cur["result"]["rows"])]) + "\n")
    msgs.append("the job is done by hand; the plugin wrote %s: show it to the user, then end the turn" % path)
    return False


def untraced(s, check):
    """Check B: the parts that fail, each with why. A part's text must be in a listed script and in its cited step,
    the command or its logged output. That step must not have failed (Claude Code's error text for a failed call
    starts "Exit code"), nor be a rehearse result, ending, run or check, nor name a listed script: a step that wrote
    or printed the script holds all of its text."""
    names = [re.compile(r"(?<![\w.-])%s(?![\w.-])" % re.escape(os.path.basename(x))) for x in check["scripts"]]
    texts = [open(os.path.join(s["root"], x), encoding="utf-8", errors="replace").read() for x in check["scripts"]]
    steps = {"step:" + r["step"]: r for r in L.records(s["run_folder"])
             if "step" in r and r.get("result") not in ("ending", "run", "result", "check")}
    bad = []
    for p in check["parts"]:
        r = steps.get(p["cite"])
        cmd, out = str((r or {}).get("cmd") or ""), str((r or {}).get("out") or "")
        why = ("is in no listed script" if not any(p["text"] in x for x in texts)
               else "cites no logged step" if r is None
               else "cites a step that failed" if out.startswith("Exit code ")
               else "cites a step that names a listed script" if any(n.search(cmd) for n in names)
               else "is not in its step" if p["text"] not in cmd + "\n" + out else None)
        if why:
            bad.append("part %r %s (%s)" % (p["text"], why, p["cite"]))
    return bad


def turn_end(s):
    """Why the turn may not end now, or None (`rehearse stop` always ends the job). A job that ended is closed here,
    as the old frame's is at its last Stop: a later `rehearse stop` cannot cancel it, later work is not logged in it."""
    if s["phase"] == "end.by_hand":
        with S.locked(s) as cur:
            cur["closed"] = True
        return None
    if s["phase"] == "check":
        return "the check passed: start the rehearse:checker agent"
    if s["phase"] != "try":
        return "the build has no passing check yet"
    if not s.get("result"):
        return "no result is registered yet"
    return "nobody is there to answer: rehearse yes" if S.headless(s) else None
