"""Self-check for hooks/rehearse_hook.py and bin/rehearse around the job: the start, the edit lock, created files,
the plugin's own records, the command reader, citations, result records, the log, the clock, the mirror, the
foreign copy, rehearse stop, feedback, self-healing and failing open. Run: python3 tests/test_hooks.py

Drives the hook with Claude Code-shaped payloads in scratch projects (git and non-git) under a temp dir,
with CLAUDE_PLUGIN_DATA pointed at that temp dir. No model calls. Each block prints "<name>: ok".
"""
import datetime
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "hooks", "rehearse_hook.py")
BIN = os.path.join(ROOT, "bin", "rehearse")
sys.path.insert(0, os.path.join(ROOT, "hooks"))
import fingerprint as F  # noqa: E402
import log as L  # noqa: E402
import state as S  # noqa: E402

TMP = os.path.realpath(tempfile.mkdtemp(prefix="rehearse-test-"))
DATA = os.path.join(TMP, "plugin-data")
ENV = {k: v for k, v in os.environ.items()
       if not k.startswith(("CLAUDE_PLUGIN_OPTION_", "REHEARSE_", "EVAL_REHEARSE_"))}
ENV["CLAUDE_PLUGIN_DATA"] = DATA
# a bare `rehearse` in a test command is this plugin's copy, whatever the shell that runs the tests carries on PATH
ENV["PATH"] = os.path.dirname(BIN) + os.pathsep + ENV.get("PATH", "")
BUGGY = "print('total: 10')\n"
START = "rehearse fix the report; it should print total: 12"
RESULT = ["result", "--expect", "the total", "contains", "total: 10", "--cite", "step:S1"]  # S1: cat or a run
SCRIPT = "# the total of report.txt\nprint(open('report.txt').read().strip())\n"
CHECKER = dict(subagent_type="rehearse:checker", description="check it", prompt="go")
GP = {"agent_type": "general-purpose", "agent_id": "g1"}


def hook(payload, env=None, error_ok=False):
    data = payload if isinstance(payload, str) else json.dumps(payload)
    r = subprocess.run([sys.executable, HOOK], input=data, text=True, capture_output=True, env=dict(ENV, **(env or {})))
    assert r.returncode == 0 and not r.stderr and (error_ok or "hook error" not in r.stdout), (r.returncode, r.stderr,
                                                                                               r.stdout)
    return json.loads(r.stdout) if r.stdout.strip() else None


def text(out):
    return json.dumps(out, ensure_ascii=False) if out else ""


def denied(out):
    return bool(out) and out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"


def blocked(out, words=""):
    return bool(out) and out.get("decision") == "block" and words in out["reason"]


def ctx(out):
    return (out or {}).get("hookSpecificOutput", {}).get("additionalContext", "")


class Proj:
    n = 0

    def __init__(self, files, git=True):
        Proj.n += 1
        self.sid = "session-%d" % Proj.n
        self.root = tempfile.mkdtemp(dir=TMP)
        for rel, body in files.items():
            self.write(rel, body)
        if git:
            g = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a],  # noqa: E731
                                          cwd=self.root, capture_output=True, check=True)
            g("init", "-q")
            g("add", "-A")
            g("commit", "-qm", "start", "--allow-empty")

    def j(self, *p):
        return os.path.join(self.root, *p)

    def write(self, rel, body):
        os.makedirs(os.path.dirname(self.j(rel)), exist_ok=True)
        with open(self.j(rel), "w") as f:
            f.write(body)

    def ev(self, event, who=None, env=None, **kw):
        return hook(dict(hook_event_name=event, session_id=self.sid, cwd=self.root, **kw, **(who or {})), env)

    def prompt(self, t, env=None):
        return self.ev("UserPromptSubmit", None, env, prompt=t)

    def start(self, request=START, env=None):
        out = self.prompt(request, env)
        assert self.state()["phase"] == "try", self.state()
        return out

    def pre(self, tool, who=None, env=None, **tin):
        return self.ev("PreToolUse", who, env, tool_name=tool, tool_input=tin)

    def bash(self, cmd, stdout="", stderr=""):
        return self.ev("PostToolUse", tool_name="Bash", tool_input={"command": cmd},
                       tool_response={"stdout": stdout, "stderr": stderr, "interrupted": False})

    def run(self, cmd):
        """Run a command for real in the project, then report it to the hook as the Bash tool would."""
        r = subprocess.run(cmd, shell=True, cwd=self.root, capture_output=True, text=True)
        return self.bash(cmd, r.stdout, r.stderr)

    def cli(self, *args, env=None):
        """Run the command for real with NO hook call afterwards: the record is written, nothing has read it."""
        r = subprocess.run([sys.executable, BIN, *args], cwd=self.root, capture_output=True, text=True,
                           env=dict(ENV, **(env or {})))
        assert r.returncode == 0, r.stderr
        return r.stdout

    def rehearse(self, *args, env=None, filt=None):
        """Run the command for real; the hook sees its output, or what a filter leaves of it (filt: text -> text)."""
        so = self.cli(*args, env=env)
        cmd = shlex.join(["rehearse", *args]) + (" 2>&1 | filter" if filt else "")
        return so, self.bash(cmd, filt(so) if filt else so)

    def stop(self, env=None):
        return self.ev("Stop", None, env, stop_hook_active=False)

    def state(self):
        d = os.path.join(DATA, "sessions", self.sid)
        names = sorted(n for n in os.listdir(d) if n.endswith(".json")) if os.path.isdir(d) else []
        return json.load(open(os.path.join(d, names[-1]))) if names else None

    def phase(self):
        return self.state()["phase"]

    def tried(self):
        """The try: S1 is the real output, then the result cites it."""
        self.bash("cat report.txt", "total: 10")
        return self.rehearse(*RESULT)


def checked():
    """A job in check: the result, the yes, the script, a passing rehearse check."""
    b = Proj({"main.py": BUGGY, "report.txt": "total: 10\n"})
    b.start()
    b.tried()
    b.prompt("yes, go on")
    b.rehearse("yes", "--says", "yes, go on")
    b.write("total.py", SCRIPT)
    so = b.rehearse("check", "--run", "python3 total.py", "--script", "total.py", "--part", "report.txt",
                    "--cite", "step:S1")[0]
    assert "check passed" in so and b.phase() == "check", so
    return b


try:
    # ---------------- activation: a job starts only on the user's own message beginning with rehearse ----------------
    p = Proj({"main.py": BUGGY})
    for t in ("rehearse가 왜 안 켜져?", "how does rehearse work", "rehearse stop", "rehearsed it yesterday", "rehearse job"):
        assert p.state() is None and (p.prompt(t) is None or t == "rehearse job"), t
    assert p.state() is None
    out = p.prompt("rehearse 이 스크래퍼 고쳐줘")
    s = p.state()
    assert s and s["phase"] == "try" and s["root"] == os.path.realpath(p.root)
    assert "[rehearse] job %s activated" % s["run_id"] in ctx(out) and ctx(out).startswith("You are running a rehearse job")
    assert out["systemMessage"] == "rehearse is on — type `rehearse stop` to stop"
    assert os.path.isdir(os.path.join(s["run_folder"], "fixtures")) and s["run_folder"].startswith(p.root)
    for t in ("Rehearse: fix x", "/rehearse x", "rehearse build a scraper", "REHEARSE the total is wrong"):
        q = Proj({})
        out = q.prompt(t)
        assert out is not None and "activated" in ctx(out) and q.state()["phase"] == "try", t
    p.prompt("rehearse fix something else")  # while a job is active: the user's words, never a second job
    s2 = p.state()
    assert s2["run_id"] == s["run_id"] and s2["user_words"][-1]["text"] == "rehearse fix something else"
    assert len([n for n in os.listdir(os.path.dirname(s["path"])) if n.endswith(".json")]) == 1
    assert p.prompt("rehearse stop")["systemMessage"].startswith("rehearse stopped")
    assert p.state()["phase"] == "done.cancelled" and "cancelled by user" in p.state()["notes"]
    print("activation: ok")

    # ---------------- DIY ("do it yourself") is the same start word as rehearse ----------------
    for t, task in (("DIY fix the report", "fix the report"), ("DIY: fix the report", "fix the report"),
                    ("diy fix it", "fix it"), ("Diy:fix it", "fix it"), ("DIY\nfix it", "fix it")):
        q = Proj({})
        out = q.prompt(t)
        s = q.state()
        assert s and s["frame"] == 5 and s["phase"] == "try" and s["task"] == task and s["request"] == t, (t, s)
        assert "[rehearse] job %s activated" % s["run_id"] in ctx(out), t
        assert out["systemMessage"] == "rehearse is on — type `rehearse stop` to stop", t
    q = Proj({})
    assert "no active rehearse job" in ctx(q.prompt("DIY job")) and q.state() is None
    q.prompt("DIY: fix the report")
    rid = q.state()["run_id"]
    out = q.prompt("diy job")
    assert "phase try" in ctx(out) and "phase try" in out["systemMessage"], out
    q.prompt("DIY fix something else")  # while a job is active: the user's words, never a second job
    s = q.state()
    assert s["run_id"] == rid and s["user_words"][-1]["text"] == "DIY fix something else" and s["phase"] == "try"
    assert len([n for n in os.listdir(os.path.dirname(s["path"])) if n.endswith(".json")]) == 1
    assert q.prompt("DIY stop because x")["systemMessage"] == "rehearse stopped (job %s cancelled)" % rid
    s = q.state()
    assert s["phase"] == "done.cancelled" and s["stop_reason"] == "because x", s
    q = Proj({})
    for t in ("DIYer tips for the garden", "diy-kit list", "DIYS x", "DIY", "/diy fix it", "do it yourself: fix it",
              "do it yourself fix the report", "Do it yourself", "I will DIY this", "please DIY fix it", "DIY stop",
              "<task-notification>DIY fix it</task-notification>",
              '<teammate-message teammate_id="t">DIY fix it</teammate-message>'):
        assert q.prompt(t) is None and q.state() is None, t
    print("DIY starts, stops and answers job as rehearse does, at the start of the user's own message only: ok")

    # ---------------- messages that are not the user's, and rehearse job typed as a prompt ----------------
    NOTE = "<task-notification>\n<task-id>a1</task-id>\n<status>completed</status>\n</task-notification>"
    WRAPPED = (NOTE, "  " + NOTE, "<system-reminder>x</system-reminder>",
               '<agent-message from="x-r9">\nRow 9 done\n</agent-message>',
               '<teammate-message teammate_id="t">rehearse fix it</teammate-message>')
    q = Proj({})
    for w in WRAPPED:
        assert q.prompt(w) is None and q.state() is None, w
    q = Proj({"report.txt": "total: 10\n"})
    q.start()
    for when in ("try", "after the result"):
        if when != "try":
            q.tried()
        before = q.state()
        for w in WRAPPED:
            assert q.prompt(w) is None
        s = q.state()
        assert (s["phase"], s["user_words"], s.get("result")) == (before["phase"], before["user_words"],
                                                                 before.get("result")), when
    for word in ("rehearse job", "REHEARSE job  "):  # a status answer, never a new job, never the user's answer
        q = Proj({})
        out = q.prompt(word)
        assert q.state() is None and "no active rehearse job" in ctx(out) and out["systemMessage"], out
        q = Proj({})
        q.start()
        before = q.state()
        out = q.prompt(word)
        s = q.state()
        assert s["run_id"] == before["run_id"] and s["user_words"] == before["user_words"] and s["phase"] == "try"
        assert "phase try" in ctx(out) and "phase try" in out["systemMessage"], out
        assert len([n for n in os.listdir(os.path.dirname(s["path"])) if n.endswith(".json")]) == 1
    print("wrapped messages are not the user's; rehearse job typed is a status answer only: ok")

    # ---------------- edit gate ----------------
    p = Proj({"main.py": BUGGY, "a.py": "x = 1\n", "nb.ipynb": "{}"})
    p.start()
    run = p.state()["run_folder"]
    for who in (None, GP):  # any caller: the AI itself or an agent it started
        for tool in ("Write", "Edit", "MultiEdit"):
            out = p.pre(tool, who, file_path=p.j("main.py"))
            assert denied(out) and "edits are locked until the user's yes" in text(out), (tool, out)
            assert "next: do the job by hand" in text(out), out
        assert denied(p.pre("NotebookEdit", who, notebook_path=p.j("nb.ipynb")))
        for cmd in ("echo x > main.py", "echo x | tee main.py", "cp a.py main.py", "sed -i s/10/12/ main.py",
                    "cd sub/.. && echo x >> main.py", "mv a.py main.py"):
            out = p.pre("Bash", who, command=cmd)
            assert denied(out) and "edits are locked until the user's yes" in text(out), cmd
    assert p.pre("Write", file_path=os.path.join(run, "notes.py")) is None
    assert p.pre("Bash", command="echo x > %s/x.py" % run) is None
    assert p.pre("Write", file_path=p.j("notes.txt")) is None  # not project code
    rec = "R=rehearse; $R result --expect a contains b --cite request"  # a registration chained to a write: refused
    assert not denied(p.pre("Bash", command=rec))
    for tail in (" && cat > main.py <<'EOF'\nprint(1)\nEOF", " && echo x > main.py", "; python3 - > main.py <<'EOF'\nprint(1)\nEOF"):
        out = p.pre("Bash", command=rec + tail)
        assert denied(out) and "edits are locked until the user's yes" in text(out), tail
    p.bash("cat main.py", BUGGY)
    p.write("main.py", "print('total: 11')\n")  # python3 -c open('main.py','w')... : unseen by the recorder
    so, _ = p.rehearse(*RESULT)
    assert "code changed while edits were locked: main.py" in so and "result" not in p.state(), so
    subprocess.run(["git", "checkout", "-q", "main.py"], cwd=p.root, check=True)
    p.rehearse(*RESULT)
    p.prompt("yes")
    p.rehearse("yes", "--says", "yes")
    assert p.phase() == "make" and p.pre("Edit", file_path=p.j("main.py")) is None
    assert p.pre("Bash", command="sed -i s/a/b/ a.py") is None
    print("edit gate: ok")

    # ---------------- created files ----------------
    p = Proj({"main.py": BUGGY, "x.c": "int main(){return 0;}\n", "old.sh": "echo hi\n"})
    p.start()
    run = p.state()["run_folder"]
    out_dir = os.path.join(TMP, "outside")
    os.makedirs(out_dir, exist_ok=True)
    scaffold = os.path.join(run, "scaffold", "new.py")
    assert p.pre("Write", file_path=scaffold) is None
    p.write(scaffold, "print(1)\n")
    assert p.pre("Bash", command="echo 'echo 1' > %s/new.sh" % out_dir) is None
    assert p.pre("Bash", command="curl -o %s/dl.py http://example.test/x" % run) is None
    p.write("new.py", "print(1)\n")  # new files that no recorded channel made
    p.write("newmod.py", "print(1)\n")
    p.write("tool.py", "print('x')\n")  # its modification time says it is older than the job: still new
    old = p.state()["created_at"] - 10
    os.utime(p.j("tool.py"), (old, old))
    for cmd in ("python3 %s" % scaffold, "bash %s/new.sh" % out_dir, "python3 %s/dl.py" % run, "python3 new.py",
                "python3 -m newmod", "cd . && python3 new.py", "source %s/new.sh" % out_dir, "python3 tool.py"):
        out = p.pre("Bash", command=cmd)
        assert denied(out) and "was created during this job; it may not run while edits are locked" in text(out), cmd
    for cmd in ("cat new.py", "rm -f new.py.bak", "diff new.py main.py", "python3 main.py", "bash old.sh",
                "cc -o prog x.c && ./prog", "grep print new.py"):
        assert p.pre("Bash", command=cmd) is None, cmd
    assert p.pre("Bash", command="cc -o prog2 x.c") is None and p.pre("Bash", command="./prog2") is None
    p.write("built.py", "print(1)\n")  # new and unseen: it may not run, unless the same command builds it first
    assert denied(p.pre("Bash", command="python3 built.py"))
    assert p.pre("Bash", command="cc -o built.py x.c && python3 built.py") is None
    print("created files: ok")

    # ---------------- the run folder's own records are written by the plugin only ----------------
    p = checked()
    rf = p.state()["run_folder"]
    for when in ("check", "make"):
        if when == "make":
            p.prompt("rehearse stop")
            p = Proj({"main.py": BUGGY, "report.txt": "total: 10\n"})
            p.start()
            p.tried()
            p.prompt("yes")
            p.rehearse("yes", "--says", "yes")
            rf = p.state()["run_folder"]
        assert p.phase() == when
        for who in (None, GP, {"agent_type": "rehearse:checker", "agent_id": "c1"}):
            for name in ("results.jsonl", "report.md"):
                assert denied(p.pre("Write", who, file_path=os.path.join(rf, name), content="x")), name
            assert denied(p.pre("Edit", who, file_path=os.path.join(rf, "state.json")))
            assert denied(p.pre("Bash", who, command="echo x >> %s/results.jsonl" % rf))
            assert denied(p.pre("Bash", who, command="cp /tmp/x %s/state.json" % rf))
            assert denied(p.pre("Bash", who, command="tee -a %s/commands.jsonl < /dev/null" % rf))
            assert denied(p.pre("Bash", who, command="cd %s && sed -i s/a/b/ log.md" % rf))
        assert not denied(p.pre("Bash", command="cat %s/results.jsonl" % rf))
    print("the run folder's records are refused to edit tools and shell writes, any phase, any caller: ok")

    # ---------------- code change, data files, non-git ----------------
    for git in (True, False):
        p = Proj({"main.py": "import json\njson.dump({'n': 10}, open('output.json', 'w'))\nprint('total: 10')\n",
                  "config.yaml": "rate: 1\n"}, git=git)
        p.start()
        p.run("python3 main.py")  # S1, and the program writes a data file
        assert os.path.exists(p.j("output.json"))
        so, _ = p.rehearse(*RESULT)
        assert p.state()["result"]["rows"][0]["value"] == "total: 10", (git, so)
        assert denied(p.pre("Edit", file_path=p.j("config.yaml")))  # project data is locked too
    p = Proj({"main.py": BUGGY}, git=False)
    p.start()
    assert denied(p.pre("Bash", command="sed -i 's/10/12/' main.py"))
    p.bash("python3 main.py", "total: 10")
    p.write("main.py", "print('total: 13')\n")
    so, _ = p.rehearse(*RESULT)
    assert "code changed while edits were locked: main.py" in so and "result" not in p.state(), so
    p = Proj({"main.py": BUGGY, "venv/pyvenv.cfg": "home = /usr\n", "venv/lib/python3/site-packages/pkg.py": "x = 1\n",
              "node_modules/left/index.js": "module.exports = 1\n", "lib/util.py": "y = 1\n"}, git=False)
    fp = F.fingerprint(p.root)
    assert not fp["git"] and sorted(fp["files"]) == ["lib/util.py", "main.py"], fp
    p.start()
    p.write("venv/lib/python3/site-packages/newpkg.py", "z = 1\n")  # what a pip install into the venv leaves
    p.write("node_modules/right/index.js", "module.exports = 2\n")
    assert F.code_change(fp, F.fingerprint(p.root)) == []
    p.bash("python3 main.py", "total: 10")
    p.rehearse(*RESULT)
    assert p.state()["result"]
    p.write("lib/util.py", "y = 2\n")
    assert F.code_change(fp, F.fingerprint(p.root)) == ["lib/util.py"]
    print("code change: a data file written is none, project data is locked, a venv or node_modules never counts: ok")

    # ---------------- citations ----------------
    p = Proj({"main.py": BUGGY, "data.txt": "price_cents: 1250\n"})
    p.start()
    p.run("echo 'price_cents: 1250'")  # S1
    so, _ = p.rehearse("result", "--expect", "x", "contains", "total: 99", "--cite", "request")  # S2
    assert "does not appear in request" in so and "result" not in p.state(), so
    for cite, value in (("step:S9", "price_cents: 1250"), ("step:S1", "price_cents: 9")):  # S3, S4
        so, _ = p.rehearse("result", "--expect", "x", "contains", value, "--cite", cite)
        assert "result refused" in so and "result" not in p.state(), so
    rid = p.state()["run_id"]  # S5: the command named through a shell variable, its refusal echoing the value
    p.bash("R=rehearse; $R result --expect x contains 'price_cents: 1250'",
           "result refused: 'price_cents: 1250' does not appear in step:S9\nREHEARSE-RESULT "
           + json.dumps({"run": rid, "kind": "result", "ok": False}))
    for cite in ("step:S3", "step:S5"):  # the plugin's own result output echoes values: never a source, however spelled
        so, _ = p.rehearse("result", "--expect", "x", "contains", "price_cents: 1250", "--cite", cite)
        assert "is not a plugin-written fixture, a logged step" in so and "result" not in p.state(), (cite, so)
    so, _ = p.rehearse("fetch", "file://" + p.j("data.txt"))
    fixture = p.state()["fixtures"][0]
    assert os.path.exists(os.path.join(p.state()["run_folder"], "fixtures", fixture))
    open(os.path.join(p.state()["run_folder"], "fixtures", "fake"), "w").write("price_cents: 1250\n")
    so, _ = p.rehearse("result", "--expect", "x", "contains", "1250", "--cite", "fixture:fake")
    assert "not a plugin-written fixture" in so and "result" not in p.state(), so
    so, _ = p.rehearse("result", "--expect", "x", "regex", r"cents: \d{5}", "--cite", "fixture:" + fixture)
    assert "result refused" in so and "result" not in p.state(), so
    so, _ = p.rehearse("result", "--expect", "x", "contains", "1250", "--cite", "step:S1",
                       "--expect", "y", "regex", r"cents: \d+", "--cite", "fixture:" + fixture)
    assert [r["cite"] for r in p.state()["result"]["rows"]] == ["step:S1", "fixture:" + fixture], so
    so, _ = p.rehearse("result", "--expect", "x", "contains", "1250")
    assert "every --expect needs its own --cite" in so
    print("citations: ok")

    # ---------------- results: read from the command's own record, applied in order ----------------
    p = Proj({"report.txt": "total: 10\n"})
    p.start()
    p.bash("cat report.txt", "total: 10")
    rid = p.state()["run_id"]
    row = lambda v: {"requirement": "the total", "check": "contains", "value": v, "cite": "step:S1"}  # noqa: E731
    line = lambda v: "REHEARSE-RESULT " + json.dumps({"run": rid, "kind": "result", "ok": True, "rows": [row(v)]})  # noqa
    assert p.bash("cat notes.txt", line("total: 10")) is None and "result" not in p.state()  # names no rehearse
    assert p.bash("grep x f | rehearse-other", line("total: 10")) is None and "result" not in p.state()
    p.bash("rehearse job", line("total: 10").replace(rid, "other-run"))
    assert "result" not in p.state()
    out = p.bash("rehearse result --expect x | head -5", "first lines only")
    assert "no result recorded for this rehearse command" in text(out)  # nothing was recorded: the command never ran
    p.bash("rehearse result", line("total: 10") + "\n" + line("total") + "\nREHEARSE-RESULT " +
           json.dumps({"run": rid, "kind": "job", "ok": True}))
    assert p.state()["result"]["rows"] == [row("total")]  # every result line applies, in order; job changes nothing
    p.bash("cd sub && rehearse result", "REHEARSE-RESULT {}\n" + line("total: 10"))
    assert p.state()["result"]["rows"] == [row("total: 10")]
    # rehearse check runs the script and may take minutes: it gets the Bash tool's longest timeout
    for cmd in ("rehearse check --run x", "R=%s\n$R check" % BIN, "cd sub && rehearse check --run 'python3 a.py'"):
        out = p.pre("Bash", command=cmd)
        assert out["hookSpecificOutput"]["updatedInput"]["timeout"] == 600000, (cmd, out)
    assert p.pre("Bash", command="rehearse job") is None and p.pre("Bash", command="python3 run.py") is None
    assert denied(p.pre("Bash", command="/opt/plugin/bin/rehearse check"))  # another copy of the plugin: refused
    # The command invoked through an interpreter by path (the executable bit can be lost on a
    # Windows-mounted checkout) is still the plugin command: the program position is the script.
    p = Proj({"report.txt": "total: 10\n"})
    p.start()
    p.bash("cat report.txt", "total: 10")
    rid = p.state()["run_id"]
    p.bash("python3 /opt/plugin/bin/rehearse result", line("total: 10"))
    assert p.state()["result"]["rows"] == [row("total: 10")]
    # Named through a shell variable (seen when bin/ is not on PATH): the result line still counts.
    p = Proj({"report.txt": "total: 10\n"})
    p.start()
    p.bash("cat report.txt", "total: 10")
    rid = p.state()["run_id"]
    p.bash("R=rehearse; command -v rehearse >/dev/null || R=/opt/plugin/bin/rehearse\n$R result", line("total: 10"))
    assert p.state()["result"]["rows"] == [row("total: 10")]
    cut = lambda t: "\n".join(ln[:200] for ln in t.splitlines())  # noqa: E731  cut -c1-200 breaks the JSON line
    p = Proj({"report.txt": "total: 10\n"})
    p.start()
    p.bash("cat report.txt", "total: 10")
    _, out = p.rehearse(*RESULT, filt=cut)
    assert p.state()["result"]["rows"][0]["value"] == "total: 10" and "result registered" in ctx(out), out
    for filt in (lambda t: t[-600:], lambda t: ""):  # tail -c 600; > /dev/null
        at = p.state()["result"]["at"]
        p.rehearse(*RESULT, filt=filt)
        assert p.state()["result"]["at"] > at
    assert [r["result"] for r in L.records(p.state()["run_folder"]) if "step" in r][-3:] == ["result"] * 3
    _, out = p.rehearse(*RESULT)  # the full output: its printed line (with an id) is not applied a second time
    assert ctx(out).count("result registered") == 1, out
    with open(os.path.join(p.state()["run_folder"], "results.jsonl")) as f:
        last = f.read().splitlines()[-1]
    at = p.state()["result"]["at"]
    assert p.bash("cd /x/rehearse && grep REHEARSE-RESULT log.md", "REHEARSE-RESULT " + last) is None  # an echo
    assert p.state()["result"]["at"] == at
    out = p.bash("rehearse result | tail -1", "")  # nothing recorded: the command did not run here
    assert "no result recorded" in text(out), out
    print("results: from the command's record, in order; cut, tail -c and a redirect lose nothing; an echo, the "
          "missing case; check gets the long timeout: ok")

    # ---------------- self-healing: a record no hook call read is applied before a decision ----------------
    p = Proj({"report.txt": "total: 10\n"})
    p.start()
    p.bash("cat report.txt", "total: 10")
    p.cli(*RESULT)
    assert "result" not in p.state()
    assert p.stop() is None and p.state()["result"]["rows"][0]["value"] == "total: 10"  # Stop read it first
    p = Proj({"main.py": BUGGY, "report.txt": "total: 10\n"})
    p.start()
    p.tried()
    p.prompt("yes, go on")
    p.rehearse("yes", "--says", "yes, go on")
    p.write("total.py", SCRIPT)
    p.cli("check", "--run", "python3 total.py", "--script", "total.py", "--part", "report.txt", "--cite", "step:S1")
    assert p.phase() == "make"
    out = p.pre("Agent", **CHECKER)  # the checker's start reads the missed check first
    assert p.phase() == "check" and out["hookSpecificOutput"]["updatedInput"]["prompt"].startswith(
        "You are the rehearse checker"), out
    print("self-healing: a missed hook call never costs a result at Stop or the checker's start: ok")

    # ---------------- second activation ----------------
    p = Proj({"main.py": BUGGY, "data.txt": "total: 12\n"})
    p.start()
    first = p.state()
    p.rehearse("fetch", "file://" + p.j("data.txt"))
    p.run("echo 'total: 12'")
    p.prompt("rehearse stop")
    p.start("rehearse fix it again")
    second = p.state()
    assert second["run_id"] != first["run_id"] and second["run_folder"] != first["run_folder"]
    assert second["phase"] == "try" and second["fixtures"] == []
    fx = json.load(open(first["path"]))["fixtures"]
    for cite in ("step:S1", "fixture:" + fx[0], "step:S2"):  # the first job's steps and fixtures are not this job's
        so, _ = p.rehearse("result", "--expect", "x", "contains", "total: 12", "--cite", cite)
        assert "result refused" in so and "result" not in p.state(), (cite, so)
    assert denied(p.pre("Edit", file_path=p.j("main.py")))
    print("second activation: ok")

    # ---------------- log (redaction, kept from 0.7) ----------------
    p = Proj({})
    p.start("rehearse fix x")
    p.bash("curl -u me:pw -H 'Authorization: Bearer t0k' https://api.x.com/items?page=2", "a\nAuthorization: Bearer abc")
    p.bash("curl https://me:pw@host/x")
    p.ev("PostToolUseFailure", tool_name="Bash", tool_input={"command": "false"}, error="boom")
    p.ev("PostToolUse", tool_name="Bash", tool_input={"command": "x"}, tool_response=42)
    log = open(os.path.join(p.state()["run_folder"], "log.md")).read()
    assert "-u ***" in log and "Authorization: ***" in log and "https://api.x.com/items?page=2" in log, log
    assert "pw" not in log.replace("://me:***@", "") and "t0k" not in log and "abc" not in log, log
    assert "://me:***@host" in log and "boom" in log and "S4 [try] $ x" in log
    recs = [json.loads(ln) for ln in open(os.path.join(p.state()["run_folder"], "commands.jsonl"))]
    assert [r["step"] for r in recs] == ["S1", "S2", "S3", "S4"] and all(r["phase"] == "try" for r in recs)
    print("log: ok")

    # ---------------- a web search is a WebSearch; the recorded reason only when the setting says none ----------------
    p = Proj({"report.txt": "total: 10\n"})
    p.start()
    p.ev("PostToolUse", tool_name="WebFetch", tool_input={"url": "https://x.test/page"}, tool_response="the page")
    so, _ = p.rehearse("wall", "a key", "--cite", "step:S1")
    assert "cite a logged web search" in so and p.phase() == "try", so
    p.rehearse("fetch", "file://" + p.j("report.txt"))
    so, _ = p.rehearse("wall", "a key", "--cite", "step:S2")
    assert "cite a logged web search" in so and p.phase() == "try", so
    NOWEB = {"REHEARSE_WEBSEARCH": "0"}
    p = Proj({"report.txt": "total: 10\n"})
    p.start(env=NOWEB)
    assert p.state()["websearch"] is False
    p.ev("PostToolUse", tool_name="WebSearch", tool_input={"query": "q"}, tool_response={"content": "r"})
    so, _ = p.rehearse("wall", "a key", "--no-websearch", "none here")  # the log shows one after all
    assert "WebSearch was used in this run" in so and p.phase() == "try", so
    print("a fetch alone is not a web search; with the setting off the reason stands in until the log shows one: ok")

    # ---------------- the clock: no decision compares a raw OS time ----------------
    p = Proj({"report.txt": "total: 10\n"})
    p.start()
    p.tried()
    s = p.state()  # as if the wall clock had been ahead at the result and then stepped back
    s["clock"] += 5
    s["result"]["at"] += 5
    json.dump(s, open(s["path"], "w"))
    p.prompt("yes")
    s = p.state()
    assert s["user_words"][-1]["at"] > s["result"]["at"] and any("clock stepped back" in n for n in s["notes"])
    p.rehearse("yes", "--says", "yes")
    assert p.phase() == "make"
    big = p.j("big.py")  # a big file's signature is its content, not its modification time
    with open(big, "wb") as f:
        f.write(b"#" * (F.BIG + 100))
    sig1 = F._sig(big)
    st = os.stat(big)
    with open(big, "r+b") as f:
        f.seek(F.BIG + 50)
        f.write(b"!")
    os.utime(big, ns=(st.st_atime_ns, st.st_mtime_ns))  # same size, same mtime to the nanosecond, different bytes
    assert F._sig(big) != sig1 and F._sig(big).startswith("big:")

    class Earlier:  # the wall clock reads years earlier when the second job is created
        timezone, timedelta = datetime.timezone, datetime.timedelta

        class datetime(datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2020, 1, 1, tzinfo=tz)
    first = p.state()
    os.environ["CLAUDE_PLUGIN_DATA"] = DATA
    try:
        S.datetime = Earlier
        second = S.new_run(p.sid, p.root, "rehearse again", F.fingerprint(p.root))
        newest = S.newest(p.sid)["run_id"]
    finally:
        S.datetime = datetime
        del os.environ["CLAUDE_PLUGIN_DATA"]
    assert second["run_id"] > first["run_id"] and newest == second["run_id"], (first["run_id"], second["run_id"])
    print("no decision reads a raw OS time: the yes after a step back, a created file's age, big-file signature, job "
          "order: ok")

    # ---------------- the job file is read again under its lock ----------------
    p = Proj({})
    p.start()
    stale = p.state()
    with S.locked(p.state()) as cur:  # another hook call, with its own copy, changes the job file
        cur["notes"].append("from another call")
    with S.locked(stale) as cur:  # entered with the copy read before that change
        assert "from another call" in cur["notes"], cur["notes"]
        cur["notes"].append("from this call")
    assert p.state()["notes"][-2:] == ["from another call", "from this call"], p.state()["notes"]
    print("the job file is read again under its lock: a stale copy never loses another call's change: ok")

    # ---------------- the start: too big a folder, headless ----------------
    q = Proj({"a.py": "x = 1\n"}, git=False)  # the snapshot runs past its budget: no job, and a line says why
    out = q.prompt("rehearse fix it", {"REHEARSE_START_BUDGET": "0.0001"})
    assert q.state() is None and "too big to snapshot" in out["systemMessage"] and "No job was started" in ctx(out), out
    q = Proj({"a.py": "x = 1\n"})  # the budget covers a slow `git status` too, and that git is told to take no lock
    slow = os.path.join(TMP, "slowgit")
    os.makedirs(slow)
    with open(os.path.join(slow, "git"), "w") as f:  # a stand-in git: `status` notes the lock setting and hangs
        f.write('#!/bin/sh\ncase " $* " in *" status "*) echo "$GIT_OPTIONAL_LOCKS" > "%s/locks"; exec sleep 30;; esac\n'
                'exec "%s" "$@"\n' % (slow, shutil.which("git")))
    os.chmod(os.path.join(slow, "git"), 0o755)
    out = q.prompt("rehearse fix it", {"REHEARSE_START_BUDGET": "2", "PATH": slow + os.pathsep + ENV["PATH"]})
    assert q.state() is None and "too big to snapshot" in out["systemMessage"], out
    assert open(os.path.join(slow, "locks")).read().strip() == "0"  # a killed git status would leave .git/index.lock
    for env, headless in (({}, False), ({"REHEARSE_HEADLESS": "1"}, True), ({"REHEARSE_CONFIRM_ENDING": "0"}, True),
                          ({"EVAL_REHEARSE_CONFIRM_ENDING": "false"}, True), ({"CLAUDE_PLUGIN_OPTION_HEADLESS": "yes"}, True)):
        q = Proj({})
        out = q.start(env=env)
        assert q.state()["headless"] is headless and ("headless: nobody is there" in ctx(out)) is headless, env  # the start line
    print("the start: a folder too big to snapshot in the budget starts no job and says so; headless, also by the old "
          "confirm_ending spelling: ok")

    # ---------------- a rehearse that is not this plugin's copy ----------------
    p = Proj({})
    p.start()
    other = os.path.join(TMP, "other-plugin", "bin")
    os.makedirs(other, exist_ok=True)
    fake = os.path.join(other, "rehearse")
    with open(fake, "w") as f:
        f.write("#!/bin/sh\necho other\n")
    os.chmod(fake, 0o755)
    so = p.pre("Bash", command="%s job" % fake)
    assert denied(so) and BIN in text(so) and "another copy" in text(so), so
    leak = {"PATH": other + os.pathsep + ENV.get("PATH", "")}
    so = p.pre("Bash", env=leak, command="cd /x && rehearse result --expect a contains b --cite request")
    assert denied(so) and BIN in text(so), so
    assert not denied(p.pre("Bash", env={"PATH": os.path.dirname(BIN) + os.pathsep + ENV.get("PATH", "")},
                            command="rehearse job"))
    assert not denied(p.pre("Bash", env=leak, command="%s job" % BIN))
    assert not denied(p.pre("Bash", env=leak, command="grep -rn 'rehearse check' . && ls bin/rehearse"))
    assert not denied(p.pre("Bash", env={"PATH": "/nonexistent"}, command="rehearse job"))  # not found: the shell says so
    print("a rehearse that is not this plugin's copy is refused, by path or through PATH, naming the right one: ok")

    # ---------------- rehearse stop and its reason; feedback after the job ----------------
    q = Proj({})
    q.start()
    out = q.prompt("rehearse stop the target moved")
    assert q.phase() == "done.cancelled" and q.state()["stop_reason"] == "the target moved" and "cancelled" in out["systemMessage"]
    assert "cancelled by user: the target moved" in q.state()["notes"] and q.stop() is None
    q = Proj({})
    q.start()
    q.prompt("rehearse stop")
    assert q.phase() == "done.cancelled" and q.state()["stop_reason"] is None
    p = Proj({"report.txt": "total: 10\n"})
    p.start()
    p.tried()
    p.prompt("yes, only once")
    p.rehearse("yes", "--says", "yes, only once", "--once")
    assert p.stop() is None and p.state()["closed"]
    before = open(p.state()["path"]).read()
    so, _ = p.rehearse("feedback", "the draft was too long")
    side = os.path.splitext(p.state()["path"])[0] + ".feedback.jsonl"
    assert "1 line(s)" in so and os.path.exists(side) and open(p.state()["path"]).read() == before, so
    r = subprocess.run([sys.executable, BIN, "feedback", "--job", p.state()["run_id"], "and the title was fine"],
                       cwd=TMP, capture_output=True, text=True, env=ENV)  # another directory
    assert "2 line(s)" in r.stdout and "and the title was fine" in r.stdout, r.stdout + r.stderr
    lines = [json.loads(ln) for ln in open(side)]
    assert [x["line"] for x in lines] == ["the draft was too long", "and the title was fine"] and all("date" in x for x in lines)
    r = subprocess.run([sys.executable, BIN, "feedback", "--job", "nope", "x"], cwd=TMP, capture_output=True, text=True, env=ENV)
    assert "no job found with id nope" in r.stdout
    print("rehearse stop <reason> is recorded; feedback: dated lines beside the job file, from the project or by id "
          "from anywhere: ok")

    # ---------------- the checker's start and its model; the note on a failed Agent call ----------------
    p = checked()
    for kind in ("checker", "general-purpose"):  # only the namespaced rehearse:checker is the plugin's checker
        assert p.pre("Agent", subagent_type=kind, description="x", prompt="go") is None, kind
    for env, model in (({}, "opus"), ({"REHEARSE_CHECKER_MODEL": "sonnet"}, "sonnet"),
                       ({"REHEARSE_CHECKER_MODEL": "sonnet", "CLAUDE_PLUGIN_OPTION_CHECKER_MODEL": "haiku"}, "haiku"),
                       ({"EVAL_REHEARSE_CHECKER_MODEL": "sonnet"}, "sonnet"), ({"REHEARSE_DIRECTOR_MODEL": "haiku"}, "opus")):
        ui = p.pre("Agent", None, env, **CHECKER)["hookSpecificOutput"]["updatedInput"]
        assert ui["model"] == model and ui["run_in_background"] is False, (env, ui["model"])
    out = p.ev("PostToolUseFailure", tool_name="Agent", tool_input=CHECKER, error="interrupted")
    assert out["hookSpecificOutput"]["hookEventName"] == "PostToolUseFailure" and "phase check" in ctx(out), out
    print("the checker: only rehearse:checker, on the checker_model setting (opus by default); a failed call gets the "
          "note: ok")

    # ---------------- the mirror: decisions read the data folder, the copy comes back ----------------
    p = Proj({})
    p.start()
    folder = p.state()["run_folder"]
    shutil.rmtree(folder)
    assert p.pre("Bash", command="ls") is None  # a hook call that saves nothing still puts the copy back
    assert json.load(open(os.path.join(folder, "state.json")))["run_id"] == p.state()["run_id"]
    shutil.rmtree(folder)
    assert blocked(p.stop(), "no result is registered yet")
    assert json.load(open(os.path.join(folder, "state.json")))["run_id"] == p.state()["run_id"]
    with open(os.path.join(folder, "state.json"), "w") as f:  # an edited copy changes no decision
        f.write(json.dumps(dict(p.state(), phase="end.passed")))
    assert blocked(p.stop(), "no result is registered yet")
    print("the mirror: the run folder deleted mid-job comes back; an edited copy changes no decision: ok")

    # ---------------- fail open ----------------
    for bad in ("not json", "42", "[]", json.dumps({"tool_name": "Bash", "tool_input": {"command": "x"}})):
        assert hook(bad) is None, bad
    p = Proj({"main.py": BUGGY})
    p.start()
    assert p.ev("SubagentStop") is None
    assert p.pre("Agent", prompt="x") is None and p.pre("AskUserQuestion", questions=[]) is None
    assert p.ev("PreToolUse", tool_name="Bash", tool_input="not a dict") is None
    assert Proj({}).pre("Bash", command="echo x > main.py") is None  # no job: nothing to gate
    assert Proj({}).stop() is None
    s = p.state()  # a hook bug fails open, leaves a traceback, tells the user
    del s["phase"]
    json.dump(s, open(s["path"], "w"))
    out = hook(dict(hook_event_name="Stop", session_id=p.sid, cwd=p.root, stop_hook_active=False), error_ok=True)
    assert out and "hook error" in out.get("systemMessage", "") and "hook-errors.log" in out["systemMessage"], out
    assert "KeyError" in open(os.path.join(DATA, "hook-errors.log")).read()
    print("fail open: ok")
except BaseException:
    log = os.path.join(DATA, "hook-errors.log")
    if os.path.exists(log):
        print("hook-errors.log:\n" + open(log).read()[-3000:])
    raise
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("hooks: all checks passed")
