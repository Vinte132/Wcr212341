# Building a chapter

The v0.6 command turns a sequence of scenarios into a Markdown manuscript and a separate review report. It uses the Python standard library. Run from the checkout root with Python 3.10 or newer.

## Read or reproduce the example

[The Spare Pin](examples/harbour/chapter.md) follows Sela through a lock repair and a conversation on the landing. The [scenario](examples/harbour/book.json) gives her a choice between catching a launch and investigating the gearing. The second scene requires the knowledge and location she gains by completing the repair.

```sh
python3 pipeline.py build examples/harbour/book.json private/harbour-run --db private/harbour.sqlite --memory off --writer python3 examples/harbour/fixture.py
```

The example uses prepared drafts, critiques and revisions for these two scenes. It tests the pipeline offline. Its writer cannot write new stories. Choose a fresh output directory on every run. The same database is safe to preview repeatedly until a chapter is committed.

### What to read

| Output | Purpose |
| --- | --- |
| chapter.md | Finished prose without diagnostics |
| report.json | Scene selections, editorial reminders, warning counts and whole-chapter review |
| routes.json | Private alternatives, predictions, hidden events and expected states |
| NN-draft.txt, NN-critique.txt, NN-revision.txt | Writer responses saved separately |
| NN-checks.json | Required phrases, exclusions, duplicate checks and editorial penalties |
| bundle.json | Selected scenes and expected outcome for an optional commit |

Keep output files private. The story database, full plan and alternatives stay local. A writer receives the selected viewpoint data, previous passage excerpt for that viewpoint, required phrases, active editorial reminders and applicable draft or critique. A writer may transmit its input. Check its data policy first.

## Write an original chapter

Copy the example book into private/ and replace its content. Set a unique title and provide 1–24 ordered scenes. Each scene contains a scenario using the [workshop format](README.md). Introduce each character once. Subsequent scenarios inherit time, location, knowledge, traits and trust. Set the scenario's kind to tune its word target and feedback. The book title supplies the chapter label.

| Scene field | Behaviour |
| --- | --- |
| scenario | Required inline scenario with kind, pov, options and optional cast, ticks and depth |
| choice | auto follows the planner. An integer forces a feasible one-based option index. direct skips branch enumeration. |
| keep | Optional phrases that must occur in the selected text |
| avoid | Optional phrases that disqualify text locally, such as a secret name |

Auto explores up to 12 feasible first actions at each chosen scene state. It follows one path through the chapter. When a listener has no immediate action it plans directly. A later impossible scene stops the build before the first writer call. Adjust the earlier choice or the scenario and retry. The planner does not search every combination of chapter paths.

Replace my-writer with a trusted executable. All arguments following --writer belong to that executable. Use --workers 1 through 4 for parallel branch planning. Use --memory off for a neutral run or supply an editorial SQLite file.

```sh
python3 pipeline.py build private/book.json private/run-01 --db private/story.sqlite --workers 2 --writer my-writer
```

The executable must accept a UTF-8 prompt on standard input and return only its response on standard output. The last prompt line is JSON. The stage field is draft, critique or revision. The command makes three sequential writer calls per scene, each with a 180-second timeout. A 12-scene run can make 36 calls. There are no automatic retries. A failed run can leave diagnostics behind. Only a completed build writes the final bundle.

### Selection and verification

Each scene gets a fresh drafting pass, an editorial critique and one full revision. The next scene receives up to 120 words from the most recent selected scene for the same viewpoint in this build. State carries over from earlier chapters, but their prose is kept out of the writer context.

Phrase checks use case-insensitive substring matching. An exact duplicate of an earlier selected scene in this chapter is ineligible. Among valid versions, fewer warning and repeated-opening penalties plus a smaller fractional deviation from the word target wins. The revision wins a tie. If both fail, the build stops. The whole chapter is checked again for patterns across scene boundaries. Check flagged dialogue in context before changing it.

The simulator replays the structured events against the initial state and compares the result with the chosen outcome. It cannot verify every factual claim in free-form prose. Review the manuscript for continuity, voice and meaning.

## Save a reviewed chapter

Build leaves the story untouched. To accept a reviewed result, use the same story database as the build.

```sh
python3 pipeline.py commit private/run-01 --db private/story.sqlite
```

Commit checks the manuscript against the bundle, checks for changed history while holding a write lock, replays the scenes, verifies the final state and saves them in a single transaction. A failed check rolls back all scene inserts. A second commit of the same run is rejected. Checksums detect accidental changes. Only commit trusted local bundles. A hand-edited Markdown file will not match the original bundle. Keep edited copies separate or rebuild with the desired changes.

Editorial memory has its own opt-in feedback step. Use [memory pair](MEMORY.md) on drafts you have read. An automated selection is never counted as a reader vote.
