"""rehearse 5.0, the job: the try, the result, the user's yes, the check, the checker, the report.

The job file is made by S.new_run, marked frame 5 in phase try. bin/rehearse asks `refused` before a command prints
anything; the hook asks again past it, sources and all, so a printed or appended result line meets the same rule.
"""
import json
import os
import re

import ending as E
import fingerprint as F
import log as L
import provenance as P
import state as S

CHECKS = ("equals", "contains", "regex")  # a result row's checks: each is judged against its cited source
CHECKER = "rehearse:checker"  # this frame's only rehearse agent
VERDICTS = {"PASS": "end.passed", "SEND_BACK": "make", "CANNOT_CHECK": "end.not_verified"}


def start(s):
    """The activation's line about who can answer."""
    if S.headless(s):
        return "headless: nobody is there to answer; after the result, rehearse yes with no words"
    return "a person is there: after the result, show them its table, ask once, then stop and wait"


def table(rows):
    cell = lambda x: str(x).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    return "\n".join(["| what | check | value | source |", "|---|---|---|---|"] + [
        "| %s |" % " | ".join(cell(r.get(k)) for k in ("requirement", "check", "value", "cite")) for r in rows])


def refused(s, kind, says=None, rows=None, line=None):
    """Why `rehearse result`, `yes`, `check` or `wall` is refused now, or None. The result: each value word for word
    in its cited source (a regex matches it). The yes: one whole message the user sent after the result was registered
    (stamps from the job file, never a raw clock), and not a question. The check: its command starts the listed
    scripts and nothing else, read from the project root, where it runs. Wall: what is needed, after a logged web
    search, or the recorded reason when web search is off (no_websearch)."""
    want = {"check": ("make",), "wall": ("try", "make", "check")}.get(kind, ("try",))
    if s.get("phase") not in want:
        return "rehearse %s is accepted in %s; the job is in %s" % (kind, ", ".join(want), s.get("phase"))
    if kind == "wall":
        needed, cite, reason = (line.get(k) for k in ("needed", "cite", "reason"))
        if not (isinstance(needed, str) and needed.strip()):
            return "say what is needed: rehearse wall '<what is needed>' --cite step:S<n>"
        if reason is not None:
            return no_websearch(s, str(reason).strip()) if str(reason).strip() else "--no-websearch needs the reason"
        web = L.search_steps(s["run_folder"])
        if not (isinstance(cite, str) and cite.startswith("step:") and cite[5:] in web):
            return "cite a logged web search: --cite step:S<n> (%s)" % (", ".join(sorted(web)) or "none yet")
        return None
    if kind == "check":
        cmd, scripts, parts = (line.get(k) for k in ("cmd", "scripts", "parts"))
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


def no_websearch(s, reason):
    """A reason for citing no WebSearch is accepted only when the job was activated with WebSearch declared
    unavailable (the websearch setting; REHEARSE_WEBSEARCH=0), and never when the log shows one was made."""
    if s.get("websearch", True):
        return ("--no-websearch is refused: WebSearch is available in this environment (the websearch setting; "
                "REHEARSE_WEBSEARCH=0 declares it unavailable); cite a WebSearch step")
    web = L.search_steps(s["run_folder"])
    if web:
        return "--no-websearch is refused: WebSearch was used in this run (%s); cite a WebSearch step" % ", ".join(sorted(web))
    return None


def apply(cur, res, msgs):
    """A command result; a kind without a record of its own (job, feedback) changes nothing. True when refused."""
    kind = res.get("kind")
    if kind == "fetch" and res.get("ok") and isinstance(res.get("fixture"), str):
        cur["fixtures"].append(res["fixture"])
    if kind not in ("result", "yes", "check", "wall") or not res.get("ok"):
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
        cur.pop("checker_note", None)
        msgs.append("the check passed and is recorded. Next: " + S.next_step(cur))
        return False
    if kind == "wall":
        cur["wall"] = {k: res.get(k) for k in ("needed", "cite", "reason")}
        return end(cur, "end.not_fixed", msgs)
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
    return end(cur, "end.by_hand", msgs)


def listed(xs, a, b):
    """Each finding or note on two lines: what, then its evidence or risk."""
    return [y for x in xs for y in (["- %s" % x.get(a), "  %s: %s" % (b, x.get(b))] if isinstance(x, dict) else
                                    ["- %s" % x])]


def end(cur, phase, msgs):
    """End the job in `phase` with report.md written from the record, never by the AI. report.md stays the
    plugin's until the turn ends; turn_end closes the job then."""
    cur["phase"] = phase
    v, c, st, r = cur.get("verdict") or {}, cur.get("check"), cur.get("wall") or {}, cur.get("result")
    need = st.get("needed") or "; ".join(str(x.get("what") if isinstance(x, dict) else x)
                                          for x in v.get("findings") or []) or "the checker named nothing"
    lines = [{"end.passed": "passed", "end.by_hand": "done by hand: no script was built",
              "end.not_verified": "not verified: " + need, "end.not_fixed": "not fixed: " + need}[phase],
             "", "## The request", cur.get("request") or "", "", "## The user's yes",
             (cur.get("yes") or {}).get("says") or ("no person saw the result" if cur.get("yes") else
                                                    "none: the job ended before " + ("the user's yes" if r else
                                                                                     "a result was shown")),
             "", "## The result", table(r["rows"]) if r else "none registered"]
    if c:
        lines += ["", "## The check", "command: " + c["cmd"],
                  "A %s of %d rows, B %d parts" % (c["a"], len(r["rows"]), c["b"])]
    if v:
        lines += ["", "## The checker's verdict", v["verdict"]] + listed(v["findings"], "what", "evidence") + [
            "notes:"] + listed(v["notes"], "what", "risk")
    if st:
        lines += ["", "## Why it stopped", "searched the web first: %s" % st["cite"] if st["cite"] else
                  "no web search: %s" % st["reason"]]
    path = os.path.join(cur["run_folder"], "report.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    msgs.append("the job ended (%s); the plugin wrote %s: show it to the user, then end the turn" % (lines[0], path))
    return False


def moved(s, snap, now):
    """Project code and listed scripts that differ from a snapshot: the check record, or the checker's start."""
    return sorted(set(F.code_change(snap["fp"], now)) | {
        x for x, sig in snap["sigs"].items() if F._sig(os.path.join(s["root"], x)) != sig})


def agent(p, s, H):
    """The Agent tool's events and SubagentStop in a job; H is the hook module (deny, updated, context, drain,
    instruction, option). A start is recorded at its pre event, so a background one is too."""
    event, tin = p["hook_event_name"], p.get("tool_input") if isinstance(p.get("tool_input"), dict) else {}
    if event == "SubagentStop":
        return verdict(s, p) if p.get("agent_type") == CHECKER else None
    if tin.get("subagent_type") != CHECKER:
        old = event == "PreToolUse" and str(tin.get("subagent_type")).startswith("rehearse:")
        return H.deny(s, "this job's only agent is rehearse:checker, started in check") if old else None
    if event == "PreToolUse":
        return checker_start(s, tin, H)
    resp = p.get("tool_response")
    if isinstance(resp, dict) and (resp.get("status") == "async_launched" or resp.get("isAsync")):
        with S.locked(s) as cur:  # interactive sessions run it in the background anyway (probes P19, P20)
            (cur.get("spawn") or {}).update(agent_id=resp.get("agentId"), background=True)
        return H.context(event, "[rehearse] the checker runs in the background: end your turn now; when its "
                                "notification arrives, run rehearse job and do its next step")
    return H.context(event, "[rehearse] %s\nphase %s · next: %s" % (
        s.get("checker_note") or "no verdict was recorded", s["phase"], S.next_step(s)))


def checker_start(s, tin, H):
    """Only in check, one at a time, on the code the check passed; the frame writes the prompt."""
    with S.locked(s) as cur:
        H.drain(cur)  # a check result the post hook missed
    if S.running(cur) == "checker":
        return H.deny(cur, "the checker still runs in the background: end your turn and wait for its notification")
    if cur["phase"] != "check":
        return H.deny(cur, "the checker is started in check, after a passing rehearse check; the job is in %s"
                      % cur["phase"])
    now = F.fingerprint(cur["root"])
    gone = moved(cur, cur["check"], now)
    with S.locked(cur) as cur:
        if gone:
            cur["phase"] = "make"
        else:
            cur["spawn"] = {"kind": "checker", "at": S.now(cur), "background": False, "stopped": False, "fp": now,
                            "sigs": cur["check"]["sigs"]}
    if gone:
        return H.deny(cur, "the code changed after the check passed (%s): run rehearse check again" % ", ".join(gone))
    c, folder = cur["check"], cur["run_folder"]
    edits = {os.path.realpath(os.path.join(cur["root"], r["edit"])) for r in L.records(folder) if "edit" in r}
    made = sorted(set(F.code_change(cur["fp_activation"], now)) | {  # one name per file: relative inside the root
        os.path.relpath(x, cur["root"]) if x.startswith(cur["root"] + os.sep) else x for x in edits})
    text = "\n".join([H.instruction("checker.md"), "", "## The request", cur.get("request") or "", "",
                      "## The result the user said yes to", table(cur["result"]["rows"]), "",
                      "## The command that runs the script", c["cmd"], "", "## The script files"]
                     + ["- " + x for x in c["scripts"]] + ["", "## The parts and the steps that saw them work"]
                     + ["- %r: %s" % (x["text"], x["cite"]) for x in c["parts"]]
                     + ["", "## Files created or changed in this job"] + ["- " + x for x in made]
                     + ["", "## The log of every step", os.path.join(folder, "log.md")])
    # only these fields: an isolation or a name the AI asked for would put the checker on another tree
    return H.updated({k: tin.get(k) for k in ("subagent_type", "description")}, text, H.option("CHECKER_MODEL", "opus"))


def last_verdict(text):
    """The JSON object that ends the message, the outermost one only, read from its last 20,000 characters after
    trailing space and one closing code fence: an object inside it, or one followed by prose, is no verdict."""
    t = str(text)[-20000:].rstrip()
    t = t[:-3].rstrip() if t.endswith("```") else t
    for m in re.finditer(r"{", t):
        try:
            v, at = json.JSONDecoder().raw_decode(t, m.start())
        except Exception:  # not JSON, or nested too deep
            continue
        if at == len(t):
            return v if isinstance(v, dict) else {}
    return {}


def verdict(s, p):
    """The checker's stop. Its last message is untrusted: a shape that cannot be read is no verdict, never a raise."""
    v = last_verdict(p.get("last_assistant_message") or "")
    word = str(v.get("verdict")).upper()
    got = {k: v[k] if isinstance(v.get(k), list) else [v[k]] if v.get(k) else [] for k in ("findings", "notes")}
    msgs = []
    with S.locked(s) as cur:
        sp = cur.get("spawn") or {}  # read under the lock: a second stop cannot overwrite the first
        if cur["phase"] != "check" or sp.get("kind") != "checker" or sp.get("stopped") or (
                sp.get("agent_id") and p.get("agent_id") != sp["agent_id"]):
            return None  # not the checker we started (a stray stop fires right after a background launch)
        sp["stopped"] = True
        gone = moved(cur, cur["spawn"], F.fingerprint(cur["root"]))
        if gone:
            cur["phase"] = "make"
            msgs.append("the code changed while the checker ran (%s): its verdict is void; run rehearse check again, "
                        "then start the checker again" % ", ".join(gone))
        elif word not in VERDICTS:
            msgs.append("the checker's last message held no verdict: start the checker again")
        else:
            cur["verdict"] = dict(got, verdict=word, at=S.now(cur))
            if word == "SEND_BACK":
                cur["phase"] = "make"
                msgs.append("the checker sent it back; fix these, then rehearse check and start the checker again:\n"
                            + "\n".join(listed(got["findings"], "what", "evidence")))
            else:
                end(cur, VERDICTS[word], msgs)
        cur["checker_note"] = msgs[0]
    return None


def job_text(s):
    """What `rehearse job` prints, and what the hook answers when the user types it as a prompt."""
    r, c, v = s.get("result"), s.get("check"), s.get("verdict")
    return "\n".join(["rehearse job %s · phase %s" % (s["run_id"], s["phase"]), "next: " + S.next_step(s),
                      "result: " + ("%d row(s)" % len(r["rows"]) if r else "none"),
                      "yes: " + ("recorded" if s.get("yes") else "not yet"),
                      "check: " + ("A %s of %d rows, B %d parts" % (c["a"], len(r["rows"]), c["b"]) if c else "none"),
                      "verdict: " + (v["verdict"] if v else "none")]
                     + (["the checker runs in the background: end your turn and wait for its notification"]
                        if S.running(s) == "checker" else []) + ([s["checker_note"]] if s.get("checker_note") else []))


def untraced(s, check):
    """Check B: the parts that fail, each with why. A part's text must be in a listed script and in its cited step,
    the command or its logged output. That step must not have failed (Claude Code's error text for a failed call
    starts "Exit code"), nor be a rehearse result or check, nor name a listed script: a step that wrote or printed
    the script holds all of its text."""
    names = [re.compile(r"(?<![\w.-])%s(?![\w.-])" % re.escape(os.path.basename(x))) for x in check["scripts"]]
    texts = [open(os.path.join(s["root"], x), encoding="utf-8", errors="replace").read() for x in check["scripts"]]
    steps = {"step:" + r["step"]: r for r in L.records(s["run_folder"])
             if "step" in r and r.get("result") not in ("result", "check")}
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
    """Why the turn may not end now, or None (`rehearse stop` always ends the job). A job that ended is closed here:
    a later `rehearse stop` cannot cancel it, later work is not logged in it."""
    if s["phase"].startswith("end."):
        with S.locked(s) as cur:
            cur["closed"] = True
        return None
    if s["phase"] == "check":
        return None if S.running(s) == "checker" else "the check passed: start the rehearse:checker agent"
    if s["phase"] == "make":
        return "the build has no passing check yet: rehearse check, or rehearse wall when no way works"
    if not s.get("result"):
        return "no result is registered yet: rehearse result, or rehearse wall when no way works"
    return "nobody is there to answer: rehearse yes" if S.headless(s) else None
