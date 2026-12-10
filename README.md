# rehearse

**A Claude Code plugin that makes the AI do the job by hand first and show you the real result. Only then may it write a script, and only from steps it saw work.**

[![tests](https://github.com/woosikkim/rehearse/actions/workflows/tests.yml/badge.svg)](https://github.com/woosikkim/rehearse/actions/workflows/tests.yml) [![release](https://img.shields.io/github/v/release/woosikkim/rehearse)](https://github.com/woosikkim/rehearse/releases) [![license](https://img.shields.io/github/license/woosikkim/rehearse)](LICENSE)

## Why

Coding agents guess. They write a script from memory, run it, read the error and guess again. They do not look at the thing that holds the answer: the real response of the website, or the actual data in the file. One direct look usually finds the answer at once.

rehearse makes that direct look the rule. Use it to build a small program that talks to the outside world, such as a scraper, an API client, an automation or a file converter, or to fix a program that gives a wrong result.

## How the work differs

| # | An AI on its own | With rehearse |
|---|---|---|
| 1 | It writes a script and hopes it works. | It tries each step itself with a direct command first. |
| 2 | It trusts what it remembers, or what it says worked. | Only what the machine logged counts. |
| 3 | After a failed try it guesses again from memory. | After a failed try it reads the real answer, the manual or a web search before it tries again. |
| 4 | It fakes a result, or gives up early. | It retries until it works or every way it found was tried. Then it stops and says what is needed. |
| 5 | Its script holds parts nobody tested. | Its script may hold only steps that were seen to work. |

Around these five, rehearse adds two things. You see the real result and say yes before anything is built. And an independent checker, not the AI that built the script, decides whether it is done.

```mermaid
flowchart LR
    T[Try by hand] --> R[Real result] --> Q{You are asked once}
    Q -- "not right" --> T
    Q -- "yes" --> B[Build the script] --> C[Two automatic checks] --> K[Checker]
    C -- "fails" --> B
    K -- "sent back" --> B
    K -- "pass" --> P[Report]
    Q -- "only needed once" --> P
    T -. "nothing works" .-> P
```

## What you'll see

A real run, on a ten-row file of orders. The request was `rehearse write a script top_orders.py that prints the three largest orders in orders.csv: order id, customer and amount`.

The AI does the job with a direct command first. Then it shows what it got and asks once: is this the result you want? The last column is the logged step each value came from.

| what | check | value | source |
|---|---|---|---|
| largest order: order id, customer and amount | contains | A107 Sora Labs 9999.99 | step:S3 |
| second largest order: order id, customer and amount | contains | A103 Blue Harbor 4300.50 | step:S3 |
| third largest order: order id, customer and amount | contains | A105 Daon Trading 4300.05 | step:S3 |

After the yes it writes the script. The plugin checks it, the checker judges it, and the plugin writes the report. From this run's report:

```
passed

## The check
command: python3 top_orders.py
A 3 of 3 rows, B 4 parts

## The checker's verdict
PASS
notes:
- An amount that is not a number makes the script stop with an error. I ran it on a test file with amount 'abc' and got decimal.InvalidOperation, exit code 1.
  risk: One bad row stops the whole report. It fails loudly, so nothing is hidden.
```

`A 3 of 3 rows` means the script printed every row of the agreed result. `B 4 parts` means each of its four outside parts, such as the file name and the column names, was seen to work in a logged step. This run was started by a script with nobody there to answer, so its report says `no person saw the result` where your yes would be quoted.

## Quick start

Install it in Claude Code:

```
/plugin marketplace add woosikkim/rehearse
/plugin install rehearse@rehearse
```

Claude Code does not update plugins from third-party marketplaces on its own by default. To get a new version, run `claude plugin update rehearse@rehearse` in your shell, or turn on **Enable auto-update** for this marketplace under `/plugin` → **Marketplaces**. A session that is already running keeps the version it loaded until you restart it or run `/reload-plugins`.

Start a prompt with the word `rehearse` and say what you want:

```
rehearse a script that saves every product name and price from https://example.com/shop to products.csv
rehearse the March total in the monthly report is wrong
rehearse long collect the data, process it, write a draft, stop before upload
```

A job starts only when your own message begins with `rehearse` or `/rehearse`. You'll see a line saying that rehearse is on. To end a job at any time, type `rehearse stop`. The words `long` and `auto` are read only right after `rehearse`. For a task that begins with such a word, write `rehearse: <task>`. (`max` is reserved for a later release.) Start in the project's own folder: in a folder too big to snapshot in 20 seconds, rehearse says so and starts no job.

Demo projects are in [`demos/`](demos/), each with its own README. **Needs:** Claude Code, Python 3 and `curl`.

## How it works

- **Try.** Your project files are locked. The AI does the whole job by hand, on a small amount, and writes down the real result. Every value in it must appear word for word in a logged step, a saved web answer or your own request. A step that costs money or cannot be undone is never tried for real without your yes.
- **One question.** You see the result as a table and are asked once. Your answer is recorded word for word, and a question from you is not taken as a yes. Say yes and the build starts. Say what is wrong and the AI keeps trying. Say you only needed the result once and the job ends there, with no script.
- **Build and two automatic checks.** The AI writes the script. The first check runs it and compares what it prints with the result you agreed to. The second takes each outside part of the script that the AI lists (an address, a header, a field name, a command) and finds it in a logged step that tried it.
- **The checker.** A second AI that cannot edit files reruns the script, reads it, and looks for cheating and for parts no step saw work. It passes the work, sends it back with what it found, or says it cannot check it.
- **Report.** The plugin writes it from its own record. The first line is `passed`, `done by hand`, `not verified` or `not fixed`. Below it are your request, your yes, the result, the check counts and the checker's verdict with its notes.

**When nothing works.** A count is never failure, and there is no limit on tries. After a web search for other ways, the AI may stop and say what is needed, such as a login or a key. The job then ends as `not fixed`, with what is needed in the first line of the report. A result is never padded or faked.

## Long jobs

`rehearse long <task>` and `rehearse auto <task>` start the staged job of version 4, which works as it did. Use it for a job in several steps, where each step's checked output feeds the next. `long` asks you to confirm the goal, the plan and each stage; `auto` asks everything up front and nothing after. Three AIs share the work, and you only ever talk to the first: the **manager** (your own session) plans and reports, a **worker** does one stage, and the **director** judges each stage and the whole job and cannot edit files. How it runs, step by step, with its limits: [docs/long-jobs.md](docs/long-jobs.md).

## Settings

<details>
<summary><b>The defaults work without any setup. Open for all settings.</b></summary>

| Setting | Default | What it does |
|---|---|---|
| `frame` | `5` | Which job a plain `rehearse <task>` starts. `5`: the try-first job. `4`: the staged job of version 4, for every job. |
| `mode` | `ask` | Long jobs. `ask`: you confirm the goal, the plan and each ending. `auto`: everything is asked up front, then nothing; later endings are accepted as registered, marked "not confirmed by a person", and the report lists what was chosen on your behalf. `rehearse auto <task>` picks it for one job. |
| `loop_breaker_rounds` | `2` | Long jobs. Failing runs in a row before edits lock again. |
| `worker_model` | `sonnet` | Long jobs. The model the workers run on. |
| `director_model` | `opus` | The model the director and the checker run on. Keep the default unless you accept a lighter judge; it is the correctness gate. |
| `reviewer_model` | the director's | Long jobs. The model the reviewer runs on: fresh eyes on a stopped worker's log. |
| `websearch` | `true` | Whether the WebSearch tool is available. Giving up must cite a logged WebSearch; only when this is off may a record say why none could be made. |

Change them in your Claude Code settings file, for example `"pluginConfigs": { "rehearse@rehearse": { "options": { "frame": "4" } } }`. Each one can also be set with an environment variable: `REHEARSE_FRAME`, `REHEARSE_MODE`, `REHEARSE_WEBSEARCH`, `REHEARSE_LOOP_BREAKER_ROUNDS`, `REHEARSE_WORKER_MODEL`, `REHEARSE_DIRECTOR_MODEL`, `REHEARSE_REVIEWER_MODEL`. In plugin evals, the same names with an `EVAL_` prefix work too. For scripts and evals, where nobody can answer, set `REHEARSE_HEADLESS=1`: the yes is recorded as "no person saw the result", and a long job assumes missing goal items and ends as `not fixed` wherever it would wait. The old `confirm_ending: false` and `REHEARSE_CONFIRM_ENDING=0` still mean auto plus headless.

</details>

## Limits

- **Claude Code only.** claude.ai and Cowork do not install plugins that ship a `bin/` folder.
- **The automatic checks catch slips, not tricks.** A script that fakes its output can pass them. The checker is there for that: it reruns the script and reads it.
- **Only commands are logged.** What the AI reads through a connector, such as mail or a drive, is not a logged step and cannot be used as evidence.
- **The script is checked by running the script itself.** A test runner, a pipe or a second command in its place is refused, and the refusal says why.
- **What your yes means is not judged by the plugin.** It records your whole message and prints it in the report, so you see what was taken as a yes.
- **Live sources change.** Prices and feeds will not match a result exactly, so the AI tries on items that stay the same and checks only the shape of a value that still changes.
- **Some things cannot be verified in one run.** This covers anything that needs time, credentials you have not given, or a step that cannot be undone.
- **A job costs more than a plain request.** The checker, the workers and the director are extra AIs, and the judge runs on the strong model (Opus) by default. A real two-stage long job cost about $5.
- **It never changes your files on its own.** If code changed while edits were locked, it names the files and asks for them to be put back.
- **No report means not fixed.** A job can end without a report: when you press Esc, when Claude Code hits a login or usage error, or when Claude Code stops holding the agent back. Treat any job without a report as not fixed.
- **Works alongside other tools.** rehearse needs no other plugin. It runs next to orchestration plugins such as oh-my-claudecode.

<details>
<summary><b>Design notes: how this came to be</b></summary>

### The problem

I kept watching coding agents work on programs that talk to a server. They would change the code, rerun it and change it again. When an agent finally looked at the server's actual response, the fix took one step. I wanted that direct look to be the rule, not luck.

The second idea came from the same place. A program is often a chain of files. The agent can stand in for the failing file: take its real input, do its job by hand, hand the result to the next file, and see where the chain really breaks.

### Version 0.7: rules that checked activity

The first versions grew one rule at a time. Whenever an agent found a shortcut, I added a wall that refused it. I ran 132 practice runs on public coding-benchmark tasks, and over those runs the guard refused 451 of 3,361 tool calls:

- 281 refusals were about how a command was written.
- 157 were about the guard's own marker file.
- 13 came from the edit gate, the rule that actually mattered.

The two walls that stopped the agent from finishing fired 23 times. The code changed afterwards only twice. A trivial command such as `python3 --version` counted as running the program. Every blocked shortcut produced a new one, and the guard grew to almost 900 lines.

Three lessons:

- A rule that checks activity is satisfied by the least activity. A rule that checks the outcome can only be satisfied by doing the work.
- A rule that exists only in words gets ignored. If the right path is not the easiest one, agents route around it.
- "Not fixed, here is what we learned" is an acceptable outcome. "Fixed" when it is not is the worst one.

### Version 2: check outcomes

- **Two locks instead of many walls.** No edits until an ending is confirmed, and no finishing until an independent director passes the work.
- **The ending must fail first.** An ending that already passes proves nothing.
- **Make the right path the easiest.** The stage keeps the direct look cheap, so the agent no longer retypes its setup into one-off scripts. `fetch` saves real responses as evidence.
- **Defend against the easy path, not against forgery.** Agents take the shortest route that seems to satisfy a rule, but they do not forge records; none of the practice runs tried to. So there are no hashes or tokens, only checks on what agents actually do.
- **A complexity rule.** A mechanism goes in only if it serves a stated requirement or blocks an observed shortcut. Everything else waits on a list, along with the evidence that would bring it in.

### Version 3: roles and stages

Version 2 handled one program at a time, with one AI doing everything. Version 3 adds larger jobs split into stages, where each stage's checked output feeds the next, and splits the work into roles: a manager that talks to you, workers that look and build, and the director that judges. No one judges their own work.

Several version 2 mechanisms only stood in for a missing manager, so they are gone:

- **The director's review of the ending in auto and headless runs.** Such endings are now accepted when written down, marked as not confirmed by a person, and stated in plain words in the report.
- **The guess at whether the agent looked.** The loop breaker now counts failing runs and logged look steps, the same way for every kind of ending.
- **The `fix` and `build` mode words.** The manager decides each stage's kind.
- **Voiding a pass, and the hook's own refusal of director edits.** The director simply has no editing tools.

### Version 5: do it first, then write it down

Version 4 made the direct look one stage of a larger process, and the AI could still write a script where one plain command would have shown the answer. Version 5 turns the order around: the AI does the job itself, you see the real result, and the script is only the written-down form of steps that already worked. It is a new, shorter order built from the old parts (the lock, the log, the independent judge), with a size limit set before the build, so it could not grow one rule at a time again. The staged job of version 4 stays as it was, under `rehearse long`.

### Trade-offs

- **A stage that replays steps instead of keeping a live process.** A live process needs sockets and background processes, which sandboxed shells refuse. A second transport would mean two behaviours to test. Replay is one mechanism. Its cost, repeated side effects, is handled with `fetch` and a network warning. A live process comes back if a real run shows harm.
- **State outside the project, with a copy inside.** Agents delete `.rehearsal/` as cleanup, so the real state lives in the plugin's data folder. The copy in the project is for the sandboxed command, and deleting it changes no decision.
- **Direct reruns count as failed rounds.** The plugin cannot judge an arbitrary command's output, so only its own run can count as a pass. That makes the plugin's run the easiest way out of a lock.

### How it is tested, and what that shows

- Deterministic tests of every rule, with no AI involved (`tests/`).
- Eval cases on small demo projects, three runs each, with and without the plugin (`evals/`), including one multi-stage job. The first five all pass at 2.0.0.
- Demos run by hand outside the eval sandbox, including the mock server whose documentation is wrong. In that run the director rejected the agent's first ending. That ending only checked the exit code, so a hard-coded script would have passed it.

This shows that the plugin behaves as designed on small cases. It is not a performance claim. The practice runs are kept on the [`practice-runs`](https://github.com/woosikkim/rehearse/tree/practice-runs) branch: 176 in all, with plugin versions and models mixed, of which the 132 above are the ones counted. They were used to find failure modes, and the guard was tuned on those same tasks. A proper measurement on tasks never used in development is planned.

### How it was built

I set the goals, made the design decisions and reviewed each revision. Claude Code, with oh-my-claudecode, wrote the code. The design went through ten plan revisions, with outside reviews, before any code was written. The design briefs are in [`docs/rehearse-v2-brief.md`](docs/rehearse-v2-brief.md), [`docs/rehearse-v3-brief.md`](docs/rehearse-v3-brief.md) and [`docs/rehearse-v4-brief.md`](docs/rehearse-v4-brief.md).

</details>

<details>
<summary><b>For developers</b></summary>

### Hooks

All of them run [`hooks/rehearse_hook.py`](hooks/rehearse_hook.py), which uses the Python 3 standard library only. The job file lives outside the project, in the plugin's data folder. Each save also writes a copy to `.rehearsal/<job id>/state.json` for the plugin's own command. The readable evidence (log, fixtures, report) lives in `.rehearsal/<job id>/`, one folder per job.

A try-first job is handled by [`hooks/frame5.py`](hooks/frame5.py), which the same hooks call. `PreToolUse` locks project files during the try and after an ending, and writes the checker's prompt from the job file. `PostToolUse` logs every command and checks each `result`, `yes`, `check` and `wall` record itself. `SubagentStop` reads the checker's verdict: only the one JSON object that ends its last message counts, and a verdict is void if code changed while it ran. `Stop` refuses to finish until the next step is done. The hooks of a long job are listed in [docs/long-jobs.md](docs/long-jobs.md).

### Plugin commands

These are on the agent's path while the plugin is enabled ([`bin/rehearse`](bin/rehearse)). A try-first job uses these; the commands of a long job are in [docs/long-jobs.md](docs/long-jobs.md):

```
rehearse result --expect '<what>' <check> '<value>' --cite <source> ...
rehearse yes --says '<the user's whole message>' [--once]
rehearse check --run '<cmd>' --script <file> ... [--part '<text>' --cite step:S<n> ...]
rehearse wall '<what is needed>' --cite step:S<n> | --no-websearch '<why none>'
rehearse fetch <url> [curl args]
rehearse job
```

### Tests

```
python3 tests/run_all.py
claude plugin eval . --scaffold --allow-tools Bash Write Edit Agent --trust-plugin --runs 3
```

The first command runs the deterministic hook, job, stage and director tests, and prints nothing on success. The second runs the cases in `evals/`, with and without the plugin; they exercise the long job.

### More limits

- Inside other interpreters (node, ruby and so on), nothing checks what a one-line program does; only the files it writes are seen afterwards.
- Files written outside the project are recorded, not refused.
- Text a hook adds never reaches a plugin eval's trace, so graders can only read what the agent itself printed.
- A loop inside one command runs to the end before any check sees it.
- Claude Code stops honouring a Stop hook after eight blocks in a row with no tool call in between (Claude Code 2.1.300, probe P7). An agent that only keeps trying to finish can therefore end without a report. Interrupts and authentication errors skip the Stop hook by design.
- Taking a fingerprint of the project is slow on Windows folders mounted under WSL, about 1 to 2 seconds per check.

</details>

## License

MIT
