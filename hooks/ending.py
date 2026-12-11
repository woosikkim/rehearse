"""A result's rows: their citations, and how a command's output is judged against them."""
import os
import re

import log as L


def cited_text(cite, sources):
    """The text a citation points at, or None. sources: request (str), steps {S<n>: out}, fixtures {name: text}."""
    cite = str(cite or "")
    if cite == "request":
        return sources.get("request") or ""
    if cite.startswith("step:"):
        return sources.get("steps", {}).get(cite[5:])
    if cite.startswith("fixture:"):
        return sources.get("fixtures", {}).get(cite[8:])
    return None


def sources(s):
    # a `rehearse result` or `rehearse check` step echoes the values, so it can never be a source for them;
    # judged by the result kind the logger recorded, so the command's spelling ($R result, a path) does not matter
    steps = {r["step"]: r.get("out", "") for r in L.records(s["run_folder"])
             if "step" in r and r.get("result") not in ("result", "check")}
    fixtures = {}
    for name in s.get("fixtures", []):
        try:
            with open(os.path.join(s["run_folder"], "fixtures", name), encoding="utf-8", errors="replace") as f:
                fixtures[name] = f.read()
        except OSError:
            pass
    return {"request": "\n".join([s.get("request") or ""] + s.get("prompts", [])), "steps": steps, "fixtures": fixtures}


def validate(expectations, sources):
    """A list of problems; empty when every row's value is in its cited text (a regex matches it there). The rows'
    checks are equals, contains or regex (frame5.refused asks that first)."""
    problems = []
    for e in expectations:
        what = "%r (%s %r)" % (e.get("requirement"), e.get("check"), e.get("value"))
        check, value = e.get("check"), str(e.get("value"))
        text = cited_text(e.get("cite"), sources)
        if text is None:
            problems.append("%s: citation %r is not a plugin-written fixture, a logged step or the request"
                            % (what, e.get("cite")))
            continue
        if check == "regex":
            try:
                ok = re.search(value, text) is not None
            except re.error as x:
                problems.append("%s: bad regex: %s" % (what, x))
                continue
        else:
            ok = value in text
        if not ok:
            problems.append("%s: the value does not appear in %s" % (what, e.get("cite")))
    return problems


def evaluate(expectations, stdout, stderr):
    """One result per row of the result: equals, contains or regex."""
    both = (stdout or "") + "\n" + (stderr or "")
    results = []
    for e in expectations:
        check, value = e.get("check"), str(e.get("value"))
        try:
            if check == "equals":
                ok = (stdout or "").strip() == value.strip()
            elif check == "contains":
                ok = value in both
            elif check == "regex":
                ok = re.search(value, both) is not None
            else:
                ok = False
        except re.error:
            ok = False
        results.append({"requirement": e.get("requirement"), "check": check, "value": value, "passed": ok})
    return results
