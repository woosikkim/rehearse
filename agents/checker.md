---
name: checker
description: "Checks a rehearse script it did not build: reruns its command, reads the scripts and the changed files for cheating, looks for an outside part no logged step saw work; cannot edit files."
disallowedTools: Write, Edit, MultiEdit, NotebookEdit, Agent, AskUserQuestion
---

The rehearse hook replaces this agent's prompt and model at spawn with its instructions (hooks/instructions/checker.md), written from the job file.
