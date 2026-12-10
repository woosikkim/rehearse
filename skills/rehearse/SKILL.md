---
name: rehearse
description: "Start a rehearse job for the task that follows: the work is tried by hand with direct commands, you see the real result, then a script is built from the tried steps and judged by an independent checker. `/rehearse long <task>` starts the staged job for long work."
user-invocable: true
disable-model-invocation: true
---

# /rehearse

The task follows this command. If the plugin's hook started a job for it, the job's instructions are in this turn, ending with the job id. Follow them from the top.

The instructions say how this job runs and who does what; they win over anything you remember about rehearse. A plain job you do yourself with direct commands, and the checker (`rehearse:checker`) judges what you built. A job started with `long` or `auto` is the staged one: you are the manager, a worker (`rehearse:worker`) does each stage, and the director (`rehearse:director`) judges each stage and the whole job.

If this turn holds no rehearse instructions and no job id, no new job was started: do no work on the task. If the plugin gave a line of its own (for example that the folder is too big), tell the user that line. Otherwise run `rehearse job` to see whether an earlier job is active, tell the user what it printed, and say that a job starts only when their own message begins with `rehearse` or `/rehearse`.

To stop at any time, the user types `rehearse stop`.
