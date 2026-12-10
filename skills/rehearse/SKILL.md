---
name: rehearse
description: Start a rehearse job for the task that follows - ask the goal, plan the stages, have each stage looked at by hand, confirmed, built and checked by the director.
user-invocable: true
disable-model-invocation: true
---

# /rehearse

The task follows this command. If the plugin's hook started a job for it, the job's instructions are in this turn, ending with the job id. Follow them from the top.

You are the manager: you talk to the user, write the plan and start the others one at a time. A worker (`rehearse:worker`) does one stage: it looks at the real target and registers the stage's ending, or builds until that ending passes. The director (`rehearse:director`) judges each stage and the whole job, and cannot edit. A one-stage job you do yourself.

If this turn holds no rehearse instructions and no job id, no new job was started: do no work on the task. If the plugin gave a line of its own (for example that the folder is too big), tell the user that line. Otherwise run `rehearse job` to see whether an earlier job is active, tell the user what it printed, and say that a job starts only when their own message begins with `rehearse` or `/rehearse`.

To stop at any time, the user types `rehearse stop`.
