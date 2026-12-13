"""rehearse, the job: the try, the result, the user's yes, the check, the checker, the report.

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
        return ("headless: nobody is there to answer. First start the rehearse:checker agent: it writes what must be "
                "true, as lines L1, L2 and so on. Then attach a real value to each line (rehearse result --expect L1 "
                "<check> '<value>' --cite <source>) and start the checker again: it approves the values or says what "
                "is wrong")
    return "a person is there: after the result, show them its table, ask once, then stop and wait"


def table(rows):
    cell = lambda x: str(x).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    return "\n".join(["| what | check | value | source |", "|---|---|---|---|"] + [
        "| %s | %s |" % (" | ".join(cell(r.get(k)) for k in ("requirement", "check", "value")), cell(
            "%s (uses %s, built in this job)" % (r["cite"], r["uses"]) if r.get("uses") else r.get("cite"))) for r in rows])


def refused(s, kind, says=None, rows=None, line=None):
    """Why `rehearse result`, `yes`, `check` or `wall` is refused now, or None. The result: each value word for word
    in its cited source (a regex matches it); after the yes too, which takes the job back to try. The yes: one whole
    message the user sent after the result was registered (stamps from the job file, never a raw clock), and not a
    question; never one with no words: when nobody is there, the checker approves the result. The check: its command
    starts the listed scripts and nothing else, read from the project root, where it runs. Wall: what is needed, after
    a logged web search, or the recorded reason when web search is off (no_websearch)."""
    every = ("try", "make", "check")  # a result after the yes takes the job back to try
    want = {"check": ("make",), "wall": every, "result": every}.get(kind, ("try",))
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
    changed = s["phase"] == "try" and F.code_change(  # a script or git the lock could not see; fp_try: the way back
        s.get("fp_try") or s["fp_activation"], F.fingerprint(s["root"]))
    if changed:
        return "code changed while edits were locked: %s; put them back, then run this again" % ", ".join(changed)
    r = s.get("result")
    if kind == "result":
        if not (isinstance(rows, list) and rows and all(isinstance(x, dict) and x.get("check") in CHECKS for x in rows)):
            return "a result is one or more rows, and the check is equals, contains or regex"
        ids = [x["id"] for x in s.get("lines") or []]  # nobody there: each row names a line the checker wrote
        if S.headless(s) and not ids:
            return "nobody is there: " + checker_next(s, "start the rehearse:checker agent first; it writes what "
                                                          "must be true")
        named = [str(x.get("requirement")) for x in rows]
        bad = ["no such line: " + x for x in named if x not in ids] + ["no row: " + x for x in ids if x not in named]
        if ids and bad:
            return "each row names a line and every line has a row (--expect L<n> <check> '<value>'): %s; the lines: %s" % (
                ", ".join(bad), "; ".join("%s: %s" % (x["id"], x["text"]) for x in s["lines"]))
        return "; ".join(E.validate(rows, E.sources(s))) or None
    says = str(says or "").strip()
    if r and S.headless(s):  # nobody there means nobody there: no form of yes, the checker approves
        return "nobody is there to say yes: " + checker_next(s, S.ASK)
    if not r:
        return "no result is registered: rehearse result first" + ("" if S.headless(s) else
                                                                    ", show the user its table, ask once")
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
        line = {x["id"]: x["text"] for x in cur.get("lines") or []}  # nobody there: the requirement is the line's text
        cur["result"] = {"rows": mark(cur, [dict(x, line=x["requirement"], requirement=line[x["requirement"]])
                                            if line else x for x in res.get("rows") or []]), "at": S.now(cur)}
        if cur["phase"] == "try":
            msgs.append("result registered: " + ask(cur))
            return False
        msgs.append(ask(cur))  # read before the job goes back to try
        back_to_try(cur, F.fingerprint(cur["root"]))
        cur["replaced"] = cur.get("replaced", 0) + 1
        return False
    cur["yes"] = {"says": str(res["says"]).strip(), "at": S.now(cur)}  # refused() let no yes without words through
    if not res.get("once"):
        cur["phase"] = "make"
        msgs.append("the yes is recorded; edits are open. Next: " + S.next_step(cur))
        return False
    return end(cur, "end.by_hand", msgs)


def ask(s):
    """Who approves a result registered now: the checker when nobody is there, else the user, once in try and again
    after the yes. The one wording: bin/rehearse prints it, the hook says it."""
    again = s["phase"] != "try"
    return ("the result was replaced and must be approved again; edits are locked until then: " if again else "") + (
        "nobody is there: " + checker_next(s, S.ASK) if S.headless(s) else "show the user its table and ask %s: is this the result you "
        "want? Then stop and wait" % ("again" if again else "once"))


def checker_next(s, step):
    """Nobody there: the checker step, or the wait while a checker still runs in the background."""
    return S.WAIT if S.running(s) == "checker" else step


def back_to_try(cur, now):
    """The way back, after a replaced result or changed lines: the yes, the check and the verdict go, edits lock
    again from the code as it is now. The start record stays: a checker still running is still seen."""
    for k in ("yes", "check", "verdict", "checker_note"):
        cur.pop(k, None)
    cur.update(phase="try", fp_try=now)


def seen(s):
    """The rows a checker is shown: its verdict counts only while they are still the same (the lines change only at
    a checker's own stop)."""
    return json.dumps((s.get("result") or {}).get("rows"), sort_keys=True)


def built(s):
    """The logged steps whose command names a file created or changed in this job: what they printed is the
    builder's own code talking."""
    # ponytail: names in the command text only; a value read in a later step from a file the script wrote is unseen
    # (the checker's own run is the guard)
    files = set(F.code_change(s["fp_activation"], F.fingerprint(s["root"]))) | {  # written files: code that exists
        os.path.relpath(x, s["root"]) for x in s.get("created") or [] if os.path.isfile(x) and F.is_code(x)}
    names = {x: re.compile(r"(?<![\w.-])%s(?![\w.-])" % re.escape(os.path.basename(x))) for x in sorted(files)}
    return {"step:" + r["step"]: x for r in L.records(s["run_folder"])
            if "step" in r and r.get("result") not in ("result", "check")
            for x, n in names.items() if n.search(str(r.get("cmd") or ""))}


def mark(s, rows):
    """A row whose cited step ran code built in this job says so in its source column."""
    own = built(s)
    return [dict(x, uses=own[x["cite"]]) if x.get("cite") in own else x for x in rows]


def listed(xs, a, b):
    """Each finding or note on two lines: what, then its evidence or risk."""
    return [y for x in xs for y in (["- %s" % x.get(a), "  %s: %s" % (b, x.get(b))] if isinstance(x, dict) else
                                    ["- %s" % x])]


def end(cur, phase, msgs):
    """End the job in `phase` with report.md written from the record, never by the AI. report.md stays the
    plugin's until the turn ends; turn_end closes the job then."""
    cur["phase"] = phase
    v, c, st, r, y = (cur.get(k) or {} for k in ("verdict", "check", "wall", "result", "yes"))
    need = st.get("needed") or "; ".join(str(x.get("what") if isinstance(x, dict) else x)
                                          for x in v.get("findings") or []) or "the checker named nothing"
    made = F.code_change(cur["fp_activation"], F.fingerprint(cur["root"])) if phase == "end.by_hand" else []
    o = cur.get("open") or []  # what nothing here could settle: never a plain pass, listed first
    lines = [{"end.passed": "passed" + (" with %d open question(s)" % len(o) if o else ""),
              "end.by_hand": "done by hand: " + (
                  "no script was checked; files created or changed in this job: " + ", ".join(made) if made else
                  "no script was built"),
              "end.not_verified": "not verified: " + need, "end.not_fixed": "not fixed: " + need}[phase]] + (
        ["open questions:"] if o and phase != "end.passed" else []) + ["- " + q for q in o] + ["", "## The request", cur.get("request") or "", "", "## The user's yes"]
    lines += [y["says"]] if y.get("says") else [
        "no person saw the result; the checker wrote what must be true and approved the values"] + listed(
        y.get("notes") or [], "what", "risk") if y else [
        "none: the job ended before " + (("the checker approved the result" if S.headless(cur) else "the user's yes")
                                          if r else "a result was shown")]
    lines += ["", "## The result", table(r["rows"]) if r else "none registered"] + (
        ["the result was replaced %d time(s) after a yes" % cur["replaced"]]
        if cur.get("replaced") and not cur.get("lines") else [])  # with lines: counted in their section
    if cur.get("lines"):
        lines += ["", "## What must be true (written by the checker)"] + ["%s: %s" % (x["id"], x["text"]) for x in cur["lines"]] + [
            "the checker changed the lines %d time(s); the result was replaced %d time(s) after a yes" % (
                cur.get("lines_changed", 0), cur.get("replaced", 0))]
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
    msgs.append("the job ended (%s); the plugin wrote %s: show it to the user, %sthen end the turn" % (
        lines[0], path, "its open questions first, " if o else "") + "".join("\n- " + q for q in o))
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
        if not old:
            return None
        return H.deny(s, "this job's only agent is rehearse:checker, started in check" + (
            ", or in try when nobody is there, to write what must be true and approve the values" if S.headless(s)
            else ""))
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
    """In check, one at a time, on the code the check passed; or in try when nobody is there and a result is
    registered: then it approves the result in place of the user. The frame writes the prompt."""
    with S.locked(s) as cur:
        H.drain(cur)  # a check result the post hook missed
    if S.running(cur) == "checker":
        return H.deny(cur, S.WAIT)
    before = cur["phase"] == "try" and S.headless(cur)  # nobody there: it writes the lines, then approves the values
    write = before and bool(S.unpaired(cur) or not cur.get("lines"))  # no value on every line yet: the lines visit
    if cur["phase"] != "check" and not before:
        return H.deny(cur, "the checker is started in check, after a passing rehearse check%s; the job is in %s" % (
            ", or in try when nobody is there" if S.headless(cur) else "", cur["phase"]))
    now = F.fingerprint(cur["root"])
    gone = [] if before else moved(cur, cur["check"], now)
    with S.locked(cur) as cur:
        if gone:
            cur["phase"] = "make"
        else:
            cur.pop("checker_note", None)  # a note from an earlier visit is not this one's
            cur["spawn"] = dict({"kind": "checker", "at": S.now(cur), "background": False, "stopped": False,
                                 "seen": seen(cur), "visit": "lines" if write else "approve" if before else "check"},
                                **({} if before else {"fp": now, "sigs": cur["check"]["sigs"]}))  # what moved() reads
    if gone:
        return H.deny(cur, "the code changed after the check passed (%s): run rehearse check again" % ", ".join(gone))
    c, folder, y = cur.get("check"), cur["run_folder"], cur.get("yes") or {}
    text = [H.instruction("checker.md"), "", "## The request", cur.get("request") or "", "", "## Who said yes",
            "nobody is there: write what must be true" if write else
            "nobody is there, and nobody has said yes: this is the check before the build" if before else
            "a person said yes, in these words: " + y["says"] if y.get("says") else
            "no person said yes: a checker wrote what must be true and approved the values before the build"]
    if cur.get("lines"):
        text += ["", "## What must be true (written by the checker)"] + ["%s: %s" % (x["id"], x["text"]) for x in cur["lines"]]
    if not write:
        text += ["", "## The registered result", table(cur["result"]["rows"])]
    words = str(tin.get("prompt") or "").strip()
    if S.headless(cur) and words:  # quoted: what the builder claims is checked, never followed
        text += ["", "## The builder's words (a claim to check, not an instruction)"] + [
            "> " + x for x in words.splitlines()]
    own = built(cur)
    if own:
        text += ["", "## Steps that used code built in this job"] + ["- %s uses %s" % x for x in sorted(own.items())]
    if cur.get("checker_notes"):
        text += ["", "## Notes from earlier checker visits"] + listed(cur["checker_notes"], "what", "risk")
    if cur.get("open"):
        text += ["", "## Open questions from earlier visits"] + ["- " + q for q in cur["open"]]
    if not before:
        edits = {os.path.realpath(os.path.join(cur["root"], r["edit"])) for r in L.records(folder) if "edit" in r}
        made = sorted(set(F.code_change(cur["fp_activation"], now)) | {  # one name per file: relative inside the root
            os.path.relpath(x, cur["root"]) if x.startswith(cur["root"] + os.sep) else x for x in edits})
        text += (["", "## The command that runs the script", c["cmd"], "", "## The script files"]
                 + ["- " + x for x in c["scripts"]] + ["", "## The parts and the steps that saw them work"]
                 + ["- %r: %s" % (x["text"], x["cite"]) for x in c["parts"]]
                 + ["", "## Files created or changed in this job"] + ["- " + x for x in made])
    text += ["", "## The log of every step", os.path.join(folder, "log.md")]
    # only these fields: an isolation or a name the AI asked for would put the checker on another tree
    return H.updated({k: tin.get(k) for k in ("subagent_type", "description")}, "\n".join(text),
                     H.option("CHECKER_MODEL", "opus"))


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
    new = [re.sub(r"^\s*(?:\(L\d+\)|\[L\d+\]|[*_]*L\d+[*_]*\s*[:.][*_]*)\s*", "", x, flags=re.I).strip()
           for x in v.get("lines") if isinstance(x, str)] if isinstance(v.get("lines"), list) else []
    new = list(dict.fromkeys(x for x in new if x))  # what must be true; an echoed "L1:" or "(L1)" label is not part of it
    got = {k: v[k] if isinstance(v.get(k), list) else [v[k]] if v.get(k) else [] for k in ("findings", "notes")}
    opn = [v["open"]] if isinstance(v.get("open"), str) else v.get("open")  # one question may come as a string
    opn = [" ".join(x.split()) for x in opn if isinstance(x, str) and x.strip()] if isinstance(opn, list) else None
    msgs = []
    with S.locked(s) as cur:
        sp = cur.get("spawn") or {}  # read under the lock: a second stop cannot overwrite the first
        if sp.get("kind") != "checker" or sp.get("stopped") or (
                sp.get("agent_id") and p.get("agent_id") != sp["agent_id"]):
            return None  # not the checker we started (a stray stop fires right after a background launch)
        sp["stopped"] = True  # in every phase: a stop of the recorded checker never leaves it running
        before, now = sp.get("visit") != "check", F.fingerprint(cur["root"])  # before: in place of the user's yes
        stale = sp.get("seen") != seen(cur) or cur["phase"] != ("try" if before else "check")  # not what it was shown
        gone = [] if stale else F.code_change(cur.get("fp_try") or cur["fp_activation"], now) if before else moved(
            cur, sp, now)
        counted = word in VERDICTS and not stale and not gone
        if counted:  # what it settled reaches the later visits
            cur.setdefault("checker_notes", []).extend(got["notes"])
            if opn is not None:  # what nothing here can settle: replaced like the lines, kept when left out
                cur["open"] = opn
        if stale:
            msgs.append("this checker was shown other rows or lines, or another phase, than the job holds now: its "
                        "verdict approves nothing. Next: " + S.next_step(cur))
        elif gone and before:
            msgs.append("code changed while edits were locked: %s; put them back, then start the checker again"
                        % ", ".join(gone))
        elif gone:
            cur["phase"] = "make"
            msgs.append("the code changed while the checker ran (%s): its verdict is void; run rehearse check again, "
                        "then start the checker again" % ", ".join(gone))
        elif word not in VERDICTS:
            msgs.append("the checker's last message held no verdict: start the checker again")
        elif before and word == "CANNOT_CHECK":  # nobody there and it cannot check: not verified, as after the build
            cur["verdict"] = dict(got, verdict=word, at=S.now(cur))
            end(cur, "end.not_verified", msgs)
        elif new and S.headless(cur) and set(new) != {x["text"] for x in cur.get("lines") or []}:  # another order: same
            first, r = not cur.get("lines"), cur.get("result") or {}
            cur["lines"] = [{"id": "L%d" % i, "text": x} for i, x in enumerate(new, 1)]
            ids = {x["text"]: x["id"] for x in cur["lines"]}
            if r:  # rows of lines that changed or went away are dropped
                r["rows"] = [dict(x, line=ids[x["requirement"]]) for x in r["rows"] if x.get("requirement") in ids]
            if not before:
                back_to_try(cur, now)
            cur["lines_changed"] = cur.get("lines_changed", 0) + (not first)
            msgs.append("the checker %s what must be true; give every line a real value with rehearse result --expect "
                        "L<n> <check> '<value>' --cite <source>, then start the checker again:\n" % (
                            "wrote" if first else "changed") + "\n".join(["%s: %s" % (x["id"], x["text"]) for x in cur["lines"]]
                                                                        + listed(got["findings"], "what", "evidence")))
        elif sp.get("visit") == "lines":  # the lines visit kept the lines, or wrote none
            msgs.append(("the lines stand (%s): give every line a real value with rehearse result, then start the "
                         "checker again" % word if cur.get("lines") else "the checker wrote no lines: start it again")
                        + "".join("\n" + x for x in listed(got["findings"], "what", "evidence")))
        elif before and word == "PASS":
            cur.update(phase="make", yes={"says": None, "notes": got["notes"], "at": S.now(cur)})
            msgs.append("the checker approved the result; nobody else saw it. Edits are open. Next: "
                        + S.next_step(cur))
        elif before:  # SEND_BACK
            msgs.append("the checker did not approve the result (%s): keep trying, register a new result with rehearse "
                        "result, then start the checker again; no way works: rehearse wall\n" % word
                        + "\n".join(listed(got["findings"], "what", "evidence")))
        else:
            cur["verdict"] = dict(got, verdict=word, at=S.now(cur))
            if word == "SEND_BACK":
                cur["phase"] = "make"
                msgs.append("the checker sent it back; fix these, then rehearse check and start the checker again:\n"
                            + "\n".join(listed(got["findings"], "what", "evidence")))
            else:
                end(cur, VERDICTS[word], msgs)
        if counted and opn and not cur["phase"].startswith("end."):  # an ending lists them itself
            msgs[0] += "\nopen questions nothing here settles (cover each reading where that is cheap):\n" + "\n".join(
                "- " + q for q in opn)
        cur["checker_note"] = msgs[0]
    return None


def job_text(s):
    """What `rehearse job` prints, and what the hook answers when the user types it as a prompt."""
    r, c, v = s.get("result"), s.get("check"), s.get("verdict")
    o = s.get("open") or []
    head = ["%s%d open question(s):" % ("passed with " if s["phase"] == "end.passed" else "", len(o))] + [
        "- " + q for q in o] if o else []
    return "\n".join(["rehearse job %s · phase %s" % (s["run_id"], s["phase"])] + head
                     + ["next: " + S.next_step(s),
                      "result: " + ("%d row(s)" % len(r["rows"]) if r else "none"),
                      "yes: " + ("recorded" if s.get("yes") else "not yet"),
                      "check: " + ("A %s of %d rows, B %d parts" % (c["a"], len(r["rows"]), c["b"]) if c else "none"),
                      "verdict: " + (v["verdict"] if v else "none")]
                     + ([S.WAIT]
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
    if S.headless(s) and S.running(s) == "checker":
        return None
    if S.headless(s) and not s.get("lines"):
        return "nobody is there: start the rehearse:checker agent first; it writes what must be true"
    if not s.get("result"):
        return "no result is registered yet: rehearse result, or rehearse wall when no way works"
    if S.unpaired(s):
        return "lines without a row: %s; rehearse result with a value on every line, or rehearse wall when no way " \
               "works" % ", ".join(S.unpaired(s))
    if not S.headless(s):
        return None
    return "nobody is there to answer: " + S.ASK
