# Long jobs: the staged job

`rehearse long <task>` and `rehearse auto <task>` start this job. It is the job of version 4 and works as it did. The plain `rehearse <task>` job is described in the [README](../README.md).

Three AIs share the work, and you only ever talk to the first:

- **The manager** is your own Claude Code session. It asks what you want, writes the plan, asks you to confirm, starts the others one at a time and writes the report.
- **A worker** does one stage. One worker looks at the real thing and writes down what the right result is; a fresh worker then builds until that result shows.
- **The director** judges each stage and the whole job. It did not do the work and cannot edit files.

## How it runs

```mermaid
flowchart LR
    G[Goal and plan] --> J[You confirm the job]
    J --> A[Look] --> B[Write the ending] --> C[You confirm] --> D[Fix or build] --> E[Director checks]
    E -- "next stage" --> A
    E -- "sent back" --> D
    D -. "two failing runs" .-> A
    E -- "last stage passed" --> Z[Whole-job check] --> F[Report]
```

1. **Goal.** The manager needs four things: what the job is for, what you get at the end, what counts as done, and what is out of scope. It asks once, in one set of up to four questions, for whatever your request did not say. Anything it did not ask is written down as an assumption.
2. **Plan.** The manager takes a read-only look at each stage's target, such as a login, a paid service or the upload page at the end, so that what only you can give is asked once, at the start. Then it splits the job into stages. A stage ends only where the result must be checked before the next step can rely on it, or before a step that cannot be undone. Judgment calls it foresees and the step that cannot be undone go into the plan and are put to you, word for word, before you confirm the job.
3. **You confirm the job.** For two or more stages you see the goal, the assumptions, anything blocking, the stages, the models and the whole-job check, in one question. A one-stage job skips this; its single confirmation also shows the goal and assumptions.
4. **Each stage: look, ending, your yes, build.** A worker does the stage by hand against the real thing while edits are locked. It writes the *ending*: the command to run and the result it must show, with every expected value taken from something it saw or from your words. The ending must fail right now. You confirm it in one plain sentence, and a fresh worker changes the code until it passes.
5. **The director checks.** It reruns the ending, tries inputs the worker did not use, compares the tests with how they stood before, and looks for shortcuts. It passes the stage or sends it back. After the last stage it runs the whole-job check and every stage's ending again.
6. **Report.** The first line is `fixed`, `built, not verified against the real target`, or `not fixed`. Below it is one row per stage, then a **Process** section the plugin computes from the job file: commands run, strikes, send-backs, refusals, waits, routes tried, what was chosen on your behalf, and tokens and time per stage and role. `rehearse job` shows the same lines at any time.

If your request already lists steps, those steps become the stages. A one-stage job the manager does itself, and the director still checks it. In an interactive session the worker and the director run in the background, and their result wakes the manager by itself.

**When work goes in circles.** Two failing runs in a row lock edits again, and the stage goes back to looking. One new look reopens it. Ten code edits with no run at all bring a reminder, not a lock. Each relock, each send-back and each stop without a pass is a *strike*; strikes are shown in the report and never decide anything.

**When a worker cannot reach the result.** A count is never failure. A worker may stop without the result only after it has searched for other methods (a logged web search as well as its own knowledge), tried each by hand and recorded each as a tried route with the logged steps that tried it; at least one tried route must cite a logged `WebSearch` step, and a fetch alone does not count (if web search is unavailable, the reason is recorded and refused when the log shows a search). Then the manager reviews the log with fresh eyes (in a one-stage job only a read-only review worker may), searches too, and records the candidates the worker missed; a new worker gets them as candidates. The next worker is refused until a review exists, and a stage is marked failed only when every candidate of the latest review has been tried or dropped as a variant, and at least one tried route cites a search. A wall such as a login, a key or a paid plan is recorded as a tried route the moment it is hit, and reported as a blocker only when no route works without you; while one does, the work continues with it and the report says what the better route would need.

**When a stage waits for you.** A stage waits only after a recorded failure, a check the real target cannot meet (a worker records it with `rehearse wrong`, with the evidence step and a proposed correction, instead of retrying against it), or an irreversible step without your OK; never because of a count. The manager gives a solution-ready report, names the checks that fail, and asks you once: **give what is needed** (the stage resumes with your answer), **these checks are wrong** (the work stays; only the checks change to match your answer, then the director judges), **redo this stage**, or **stop here**, which ends the whole rehearse job, not just the stage. It says what each one does and costs, and which applies. It records your answer with a command of its own, never by reading your words, and a change is confirmed with you a second time, since it redoes the stage from the look. Headless runs end as `not fixed` wherever they would wait. A blocked step is never faked.

**Steps that cannot be undone.** Publishing, uploading, sending or deleting never runs without your explicit OK. The plan names the step and its exact command; you are asked for the OK up front, as a yes-or-no question, and your words are recorded. With a yes, the step runs once, through the plugin's own command, only after the final pass; the plugin refuses it before that, a second time, inside an ending, and through any other command. The live invocation is declared so that it differs from its dry run (`publish --live` against `publish --dry-run`), the stage that builds it names both in its plan line, the endings exercise the dry run, and the final director checks that the program exists and the dry run passes before its pass. Without a yes, the manager simulates it or leaves it for you. Everything chosen without you, such as an assumed goal item, a judgment call taken as registered or an ending accepted without a person, is listed by the plugin right after the report's first line, so you can undo just those.

The plugin enforces two locks. There are no edits before you confirm the ending, and no finishing before the director passes the work or the manager writes an honest `not fixed` report. Files a stage is meant to produce, such as a CSV or a draft, are locked like code. While it is looking, a worker also cannot run a file it has just written; it uses the plugin's own tools instead. Everything else is a reminder.

Limits of long jobs: the stage session is Python only, and it replays earlier steps in a fresh process, so a request that changes data on a server is made once with `fetch` instead. A late problem cannot undo a passed stage: the only way out is to stop, and the report names the stage that found it.

## For developers

### Hooks in a long job

| Hook | What it does |
|---|---|
| `UserPromptSubmit` | Starts a job on `/rehearse` or a prompt that starts with the word `rehearse`, and injects the manager instructions. `rehearse stop` cancels the job. While a job waits for the user, the next prompt is the answer. |
| `PreToolUse` | While the current stage is looking or waiting for confirmation, refuses Write, Edit, MultiEdit and NotebookEdit on project code and declared outputs, and shell commands that write them. Refuses running a file created during the stage. Refuses every write to the run folder's own records (`results.jsonl`, `state.json`, `commands.jsonl`, `log.md`) in every phase. Refuses a `rehearse` command that is another copy of the plugin (by path, or found first on PATH) and names this one's. On a `rehearse:worker` or `rehearse:director` spawn, writes its prompt from the job file, sets its model and keeps it in the foreground; refuses a worker outside look and build, and the director outside build and judge. |
| `PostToolUse` | Logs every command and its output to `log.md` and `commands.jsonl`. Reads each `rehearse` command's result from the record the command itself writes in the run folder (`results.jsonl`), so a filter on its output loses nothing. Every later decision (a worker's or the director's stop, a spawn, finishing) first applies any record no hook call has read yet, so a missed or timed-out hook call never costs a strike or a verdict. Counts failing runs and look steps, locks edits again after two failing runs, and reminds after ten code edits with no run. Records the answers to the goal and confirmation questions; the answer while a stage waits is recorded by `rehearse wait`. Adds a note with the next step when a worker or the director returns. |
| `PostToolUseFailure` | Handles failed shell commands and agent calls the same way. |
| `SubagentStop` | Records the director's verdict and moves the job to the next stage on a pass. A verdict is void if code or a declared output changed while the director worked. Records how a worker's turn ended. A worker that stops without the result is held until a tried record cites a logged search; then the stop marks a review due and counts a strike (counts only). Records a reviewer's outcome. |
| `Stop` | Refuses to finish until the next step is done, except while waiting for the user: write the plan, register an ending, start a worker or the director, or write `report.md` with an allowed first line and a not-verified section. When the job ends, appends the Process section to `report.md`. |

### Commands of a long job

```
rehearse plan --goal <item> request|answer|assumed '<text>' ... --stage-def <name> fix|build '<plan line>' <inputs> <outputs> ... [--call '<question>' '<answer taken when nobody can answer>' ...] [--irreversible '<what>' '<command>']
rehearse ending [--job] --cmd '<cmd>' [--tests '<cmd>'] --expect '<requirement>' <check> <value> --cite <source> ... [--unchecked '<item>'] [--call '<requirement>' '<question>']
rehearse run [--as-director] [--stage <n>]
rehearse fetch <url> [curl args]
rehearse job
rehearse tried --route '<name>' --steps S<n>,... --outcome '<what happened>' [--no-websearch '<why none>']
rehearse review --searched S<n>,... --candidate '<name>' '<how it differs>' ... [--drop '<name>' '<why>' ...] [--no-websearch '<why none>']
rehearse failed --needs '<the one thing>' | --exhausted [--summary '<text>']
rehearse wrong --check '<requirement>' --evidence S<n>,... --propose '<value>'
rehearse wait --resume --says '<words>' | --correct --says '<words>' | --change --confirmed | --stop-here
rehearse irreversible
rehearse feedback '<line>' [--job <run id>]
rehearse stage start [--python <path>] | step '<code>' | stop
```

### More limits

- A direct run is recognised only when the program is named by its path or is a known test runner. `./prog` from another folder, `python3 -m pkg` and wrapper scripts get the reminder, not the lock.
- On a one-stage job the manager looks itself, with no worker; if it cannot write an ending, the only way on is through you.
- Shell commands that edit a copy in place outside the project are not counted toward the ten-edit reminder.
- A stage ending may also be registered while the stage waits for confirmation.
- Declared outputs are locked against edit tools and parsed shell writes only. A program that writes the file itself, a check script that reads an undeclared file, and scratch scripts outside the project are not refused; the fail-first rule and the director are the checks then.
- If you edit project code yourself while edits are locked, the ending cannot be registered until those files are restored.
