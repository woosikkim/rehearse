"""Self-check for the job's pages: every instruction file the hook names exists and nothing else is there, the checker
cannot edit, the skill page describes one kind of job and claims no job
by itself, and the activation text holds the job id and no unfilled placeholder.

    python3 tests/test_roles.py

Drives hooks/rehearse_hook.py as a subprocess, as tests/test_hooks.py does. No model calls.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "hooks", "rehearse_hook.py")
INS = os.path.join(ROOT, "hooks", "instructions")
TMP = os.path.realpath(tempfile.mkdtemp(prefix="rehearse-roles-"))
ENV = {k: v for k, v in os.environ.items()
       if not k.startswith(("CLAUDE_PLUGIN_OPTION_", "REHEARSE_", "EVAL_REHEARSE_"))}
ENV["CLAUDE_PLUGIN_DATA"] = os.path.join(TMP, "plugin-data")


def read(name):
    with open(os.path.join(INS, name), encoding="utf-8") as f:
        return f.read().rstrip()


def hook(payload, env=None):
    r = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), text=True, capture_output=True,
                       env=dict(ENV, **(env or {})))
    assert r.returncode == 0 and not r.stderr, (r.returncode, r.stderr)
    return json.loads(r.stdout) if r.stdout.strip() else None


try:
    # (a) every instruction file the hook names exists, and no other is there
    src = open(HOOK, encoding="utf-8").read() + open(os.path.join(ROOT, "hooks", "frame5.py"), encoding="utf-8").read()
    names = set(re.findall(r'instruction\("([\w.-]+\.md)"\)', src))
    assert names == {"try.md", "checker.md"} == set(os.listdir(INS)), (names, os.listdir(INS))
    print("every instruction file the hook names exists, and only those: ok")

    # (b) the checker cannot edit, ask the user or start agents; it is the only agent
    assert os.listdir(os.path.join(ROOT, "agents")) == ["checker.md"]
    head = open(os.path.join(ROOT, "agents", "checker.md"), encoding="utf-8").read().split("---")[1]
    line = re.search(r"(?m)^disallowedTools:(.*)$", head).group(1)
    assert [x.strip() for x in line.split(",")] == ["Write", "Edit", "MultiEdit", "NotebookEdit", "Agent",
                                                    "AskUserQuestion"], line
    print("the checker is the only agent and cannot edit: ok")

    skill = open(os.path.join(ROOT, "skills", "rehearse", "SKILL.md"), encoding="utf-8").read()
    assert "no new job was started: do no work on the task" in skill and "started a rehearse job" not in skill
    assert "rehearse:checker" in skill and not any(w in skill for w in ("long", "auto", "worker", "director", "stage"))
    print("the skill page describes one kind of job and claims no job by itself: ok")

    # (c) the activation text holds the job id and no unfilled placeholder
    root = tempfile.mkdtemp(dir=TMP)
    a = hook(dict(hook_event_name="UserPromptSubmit", session_id="roles-1", cwd=root, prompt="rehearse make a list"))
    text = a["hookSpecificOutput"]["additionalContext"]
    assert text.startswith(read("try.md")) and re.search(r"\[rehearse\] job \S+ activated", text), text[:300]
    assert "instructions pending" not in text and "${CLAUDE_PLUGIN_ROOT}" not in text  # the hook fills in no placeholder
    print("activation: the try page, the job id, no placeholder: ok")
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("roles: all checks passed")
