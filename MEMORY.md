# Editorial memory

The simulator keeps editorial evidence in a separate local SQLite file, private/editorial.sqlite by default. Workshop prompts, writer calls and lab revisions read it when present. No evidence is added merely by drafting a scene. Commands below run from the repository root.

## Try it without changing your preferences

Use a separate demonstration file. The ferry import has two overlapping warnings in one draft. They count as one observation for that code. Reimporting the same texts adds no votes.

```sh
python3 memory.py --memory private/demo-editor.sqlite import examples/ferry
python3 memory.py --memory private/demo-editor.sqlite show dialogue
python3 memory.py --memory private/demo-editor.sqlite vote test-a dialogue agency helped
python3 memory.py --memory private/demo-editor.sqlite vote test-b dialogue agency helped
python3 workshop.py plan scenario.json --db :memory: > private/demo-plan.json
python3 workshop.py prompt private/demo-plan.json --db :memory: --memory private/demo-editor.sqlite
```

The resulting prompt asks supporting characters to pursue their own goals and use their expertise. Change the last option to **--memory off** to see the original. This comparison has no effect on the story.

## Record evidence from your own work

Use a pair of passages that cover the same events. For a whole experiment, import its folder instead. The ratings argument is optional and accepts a completed blind score sheet from the same experiment.

```sh
python3 memory.py pair dialogue private/before.txt private/after.txt
python3 memory.py import private/run1 --ratings private/reading/ratings.json
python3 memory.py show dialogue
```

A pair stores counts of warning codes before and after revision. Imported experiments exclude pairs that failed their word count or required phrase checks. Standalone pairs have no length or phrase gate. Identical text pairs in the same scene kind share one entry. A new rated import replaces earlier scores for that pair. Importing without ratings preserves prior scores. Use a separate memory file for each reader or project if their preferences differ.

A cleared warning means the check stopped firing. It cannot establish that the edit improved the story. For paired ratings, rated_up, rated_down and rated_tied describe the direction of the sum of the four reader score changes when a warning cleared. Other changes to the prose may account for the result.

## Record which edits helped

Run **python3 memory.py tips** to see the available reminders. For each real editing decision, choose a stable case label and a tip. Use helped when that tip improved the passage and hurt when following it made the passage worse.

```sh
python3 memory.py vote scene-7 dialogue voice helped
python3 memory.py vote scene-9 dialogue voice helped
python3 memory.py vote scene-9 dialogue RF-02 hurt
python3 memory.py show dialogue
```

Reusing the same case, scope and tip changes the existing vote. Use all for feedback that applies across kinds. The other scopes are dialogue, discovery, combat, emotion, exploration, setting and transition. Avoid recording the same judgment in both all and a specific kind.

### Selection rules

1. For a tip with direct feedback, helped votes must exceed hurt votes by at least two. This rule overrides automated evidence. One objection can suppress a detector reminder until there is sufficient positive feedback.
2. With no direct feedback, a code must occur in at least two distinct pairs in the same scene kind. One reader downgrade accompanying its removal blocks the automated reminder. Two reader upgrades give it priority over unrated patterns.
3. The simulator selects up to three reminders. Direct feedback ranks first, then reader-supported corrections, then repeated warnings. Within each tier the stronger vote balance or larger pair count wins, with ties broken by tip ID.

The thresholds are conservative defaults. A warning can be intentional. Review the evidence before drawing conclusions.

## Inspect, isolate or remove

```sh
python3 memory.py list
python3 memory.py forget EVIDENCE_ID
python3 workshop.py prompt private/plan.json --memory off
```

Replace EVIDENCE_ID with the full ID printed by list. Forget removes that row from future selections. Existing generated drafts, exported prompts and experiment designs remain unchanged. Reimporting the same material restores the evidence. Only forget individual entries you want to remove.

Workshop plan packets remain neutral. Use workshop.py prompt or draft to apply current feedback. Lab compare applies it to writer revisions. Put --memory before --writer. Older packets without a view field need to be planned again. Use --memory with the same path on feedback and writing commands if you keep more than one database.

Experiments default to memory off so earlier results cannot change the baseline. To test one fixed set of reminders, use **experiment.py init** with **--memory private/editorial.sqlite**. The selected reminders are saved with the design for every condition and remain fixed across retries.

Only built-in reminder text goes into the editorial section. The database holds fingerprints, scene kinds, warning counts, vote choices and score differences. It contains no raw draft, case label or prompt. The file is local and unencrypted. Keep it out of public commits. Writers still receive the ordinary story prompt and, during revision, the draft. Check the writer's data policy before use. This feature affects prompts produced by the simulator. It does not train a model or change a chat account.
