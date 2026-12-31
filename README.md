# Scene simulator · v0.7.1

Try several versions of a scene before saving one. Track who knows a fact, where they learned it and whether a later action depends on it. Review prose across scene boundaries.

Python 3.10+ with the standard library is enough. Run from the project directory.

## RF-21 editorial check

Review flags familiar phrases that assign human feelings to objects or sounds. Each RF-21 warning identifies the line and phrase. Check what the viewpoint character can hear, see or feel before rewriting. Figurative language may be deliberate. The detector recognises a limited set of English phrases and never rewrites a draft.

## Prose check

`python3 style.py story.md` checks any prose file and changes nothing. The same checks run in every review. Speech is set apart first, so short replies and deliberate phrasing in dialogue do not count against the narration.

| Code | Looks for |
| --- | --- |
| RF-01, RF-02 | Three narration sentences in a row that open alike or are very short |
| RF-15, RF-16 | Stacked short narration paragraphs, or eight or more clipped lines of dialogue in a row |
| RF-19 | Contrast phrasing, in one sentence or two |
| RF-22 | Echo fragments |
| RF-23 | Vague similes |
| RF-24 | Lists of three |
| RF-25 | Stock words |
| RF-26, RF-29 | Stock breaths, and emotion shown as a body sensation |
| RF-27 | "The kind of X that" |
| RF-28 | More than one em dash per 150 words |
| RF-30 | A curt line closing the text or a chapter |
| RF-31 | A description reused word for word |

These are English patterns, and good writers use all of them sometimes. Speech must be in double quotation marks. Lists of three are found only with a comma before the last item. The check cannot judge plot, theme, pacing or whether a line is good.

## Rule sweep

`python3 sweep.py` tries every order of events in a small invented setting under every set of rules, then lists the bad endings and the shortest way to each. Use the paths as what-if events for a story.

The report says how many rule sets give different results and which rules caused the difference. Tests check hand-worked answers, replay every reported path, compare with a random search and fail if a rule never matters. The sweep only finds problems its rules describe. It does not measure how anything feels.

## Continue a private serial

[Serial chapter guide](SERIAL.md) · Plan a chapter, write the scenes yourself or with a chat assistant, check the assembled text and carry state into the next chapter. A portable save includes the story so far. Keep it private. This workflow needs no external writer program.

## Build a chapter in one command

[Chapter guide](PIPELINE.md) · [Read the example chapter](examples/harbour/chapter.md) · [View its scenarios](examples/harbour/book.json)

Run this offline demonstration with the prepared example writer. For original prose, supply a trusted writer executable.

```sh
python3 pipeline.py build examples/harbour/book.json private/harbour-run --db private/harbour.sqlite --memory off --writer python3 examples/harbour/fixture.py
```

Open private/harbour-run/chapter.md for the manuscript. The report and alternatives stay separate. Saving a chapter to story history requires an explicit commit.

## Carry feedback into future scenes

[Editorial memory guide](MEMORY.md) · Compare draft pairs, import rated experiments or record which edits helped. Future prompts use up to three reminders for the scene kind. Run `python3 memory.py tips` to inspect the available advice or `python3 memory.py show dialogue` to see the evidence behind the current selection.

## Compare writing methods

[Experiment guide and pilot results](EXPERIMENTS.md) · [Sample drafts and revisions](examples/ferry)

Run `python3 experiment.py report examples/ferry` to compare 200-, 400- and 800-word bursts offline. Use the guide to collect blind reader ratings and track recurring issues across experiments.

```sh
python3 engine.py preview example.json --db :memory:
python3 -m unittest -v
```

## Try two timelines

Run from the checkout using a new destination directory. The demo uses invented characters and a local SQLite file. Both workers start at the same saved revision.

```sh
mkdir -p private
python3 lab.py --db private/story.sqlite explore choices.json private/routes
python3 workshop.py prompt private/routes/option-2.json --db private/story.sqlite
```

Sela can board a launch now or inspect a lock. The first route earns 8 immediately. The second earns 2 plus a discounted 20 for opening the lock next turn. Inspect the outcomes on screen and the forecasts in each JSON packet. Set depth to 1 in a copy of choices.json to see why the immediate decision changes. Each packet constrains its first choice, so its forecast list omits competing first moves. Use workshop.py plan for the full forecast list.

Explore runs one branch for each feasible first action of the viewpoint character (1–12), using two processes by default. Change concurrency with --workers 1 through 4. Other actors keep deciding independently. No history is committed. A destination must be new to protect earlier plans. Choosing a packet for commit invalidates its siblings against the updated story.

### Compare and revise

```sh
echo "Sela waited. Sela stood. Sela stared." > private/a.txt
echo "Sela fitted the spare pin and watched the lock swing open." > private/b.txt
python3 lab.py --db private/story.sqlite compare private/routes/option-2.json private/a.txt private/b.txt --keep Sela
python3 workshop.py commit private/routes/option-2.json --db private/story.sqlite --prose private/b.txt
python3 lab.py --db private/story.sqlite patterns
```

Compare accepts up to 12 drafts. Lower penalty wins, with one point per warning or distinct repeated opening from another chapter plus fractional distance from the word target. Ties favour earlier drafts. Each --keep phrase must appear as a case-insensitive substring. If none qualify, selected is null. Scores measure surface patterns only. Read the prose for meaning, continuity and voice before committing.

To request automatic revisions, add **--rounds 2 --writer my-writer** to compare before committing. The executable receives the viewpoint prompt, current best draft, required phrases and diagnostics on stdin. Use a trusted writer and check its data policy. The program accepts up to three rounds and stops after a failed improvement. Returned JSON includes every revision, a one-based selection across originals then revisions, and the winning prose. No source text is overwritten. Save any chosen revision as plain text before committing.

Assign a chapter string to each scenario. Patterns groups committed bursts by chapter, reports review flags and shows identical six-word sentence openings across chapters. Earlier unlabelled scenes share one group.

### Decision model

Depth defaults to 1 for existing stories. At depths 2–4, each feasible first action gets a bounded search over the actor’s own supplied options. Up to six paths survive each step. Follow-ups exclude messages since future listeners may leave. Future rewards are discounted by 15% per step. At the last tick, immediate goal matching takes precedence. This models planning with known outcomes, so avoid declaring a secret discovery as a guaranteed reward if the actor cannot anticipate it.

Profiles can carry traits and directional trust maps with integers from -10 to 10. Actions change the acting character’s scores by named deltas within those bounds, clamped on application. Trust keys must name another character. A message gains the speaker’s trust in its listener. Affinity adds each named trait multiplied by its weight. Scenario authors choose these effects. Forecasts, raw outcomes and packets contain private information. Share only the reviewed prompt with a writer.

## What-If Fiction Workshop

Start with a fresh story database. The following example plans an encounter and prints a writing prompt. Keep the full plan local because it includes offstage facts.

```sh
mkdir -p private
python3 workshop.py plan scenario.json --db private/demo.sqlite > private/plan.json
python3 workshop.py prompt private/plan.json --db private/demo.sqlite
```

Give only the printed prompt to the workshop. Save your edited passage in private/burst.txt. Alternatively, run a trusted local writer that reads a prompt from standard input and returns plain prose on standard output. Replace my-writer with your installed executable. No model is bundled. The writer receives the prompt and controls whether data leaves your device. Only use a command you trust. It has a 180 second timeout.

```sh
python3 workshop.py draft private/plan.json --db private/demo.sqlite --writer my-writer > private/burst.txt
```

Review the prose against the events before committing. Preview and commit use the exact same plan. An older plan is rejected when the saved revision or cast state changes.

```sh
python3 workshop.py preview private/plan.json --db private/demo.sqlite --prose private/burst.txt
python3 workshop.py commit private/plan.json --db private/demo.sqlite --prose private/burst.txt
python3 engine.py chapter --db private/demo.sqlite
```

For the next burst, copy scenario.json into private/, remove existing cast entries and supply fresh options. Each run considers up to 100 one-use options over up to 100 ticks. The unselected list uses one-based option numbers. Change Mara’s skills to an empty list in the original scenario and plan against a fresh database. The warning disappears and Ellis checks tickets instead of holding the ferry.

### How choices work

All actors decide from the same start-of-tick state. A feasible option needs a matching place, required facts and skills, and a present listener for messages. Any known fact listed in unless blocks the option. At depth 1 an exact goal match wins, followed by adjusted priority and then earlier list position. Messages resolve before movements. New facts can guide choices on the next tick. Planning ends when no one can act or the tick budget expires. Writers supply the options and consequences. The planner does not invent motives or model physical collisions.

The prompt includes only the viewpoint profile, that character’s actions and facts explicitly told to them. Encode witnessed discoveries with learns. Check free-text action descriptions for spoilers. Passage length varies with visible actions and information density. The kind field selects the range.

| Kind | Target range in words |
| --- | --- |
| discovery | 150–250 |
| combat | 200–350 |
| emotion | 250–400 |
| dialogue | 300–500 |
| exploration | 400–600 |
| setting | 300–500 |
| transition | 500–800 |

The review also flags repeated six-word openings, stock group reactions, redundant dialogue cues and stacks of short paragraphs. These heuristics can miss issues and flag intentional choices. They do not detect authorship.

## Try a broken scene

Copy example.json into a local private/ folder. Delete the warning event at time 5. Preview the copy. RF-07 identifies the fact Ellis needed. Restore the warning and remove the trip at time 4 instead. This time the warning fails because Ellis is still in the loft.

## Draft in short passes

Use one file per candidate. Give the writer the current state, ask for a scene of roughly 400 words, then describe the consequential actions in the events list. Preview alternatives against the same database. Commit only the chosen version. Use a fresh database for each story.

```sh
python3 engine.py preview example.json --db demo.sqlite
python3 engine.py commit example.json --db demo.sqlite
python3 engine.py show --db demo.sqlite
python3 engine.py chapter --db demo.sqlite
```

Run the example commit once per fresh database. Later scenes can omit cast or introduce new names. Preview can initialize an empty database but saves no story changes. Commit validates the entire scene before storing its draft, events and resulting state in SQLite. Chapter joins saved drafts and checks for patterns across breaks. Copy the database while the program is closed to branch a story.

## Event rules

Each event has a nondecreasing integer time, actor, starting location (at) and action description. Choose any consistent time unit. Entries at the same time resolve in file order.

| Optional field | Meaning |
| --- | --- |
| requires | Facts the actor must already know |
| uses | Skills the actor must possess |
| tells and fact | Pass a known fact to a present listener |
| learns | New observations assigned to the actor after speaking |
| move | Destination after the action |

Facts and names match exactly. Goals are context for the writer. The rule engine accepts declared observations and moves, so check their plausibility yourself. It cannot infer events from prose or verify canon. Fiction generation requires a writer. Prose warnings flag repeated openings, short sentence runs, number density and contrast phrasing. They are rough prompts for review and never block saving.

## Privacy and automation

Keep real drafts under private/ or outside the checkout. Git exclusions help prevent accidental commits. They provide no access control. Database files contain plaintext. Keep private output out of public issues and workflow logs.

The Simulator checks workflow runs tests and previews only the synthetic example on relevant pushes or manual runs. It needs no model credentials or paid API. Local commands work offline.
