# Scene simulator · v0.2

Try several versions of a scene before saving one. Track who knows a fact, where they learned it and whether a later action depends on it. Review prose across scene boundaries.

Python 3.10+ with the standard library is enough. Run from the project directory.

```sh
python3 engine.py preview example.json --db :memory:
python3 -m unittest -v
```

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

All actors decide from the same start-of-tick state. A feasible option needs a matching place, required facts and skills, and a present listener for messages. Any known fact listed in unless blocks the option. An exact goal match wins, then higher integer priority, then earlier list position. Messages resolve before movements. New facts can guide choices on the next tick. Planning ends when no one can act or the tick budget expires. Writers supply the options and consequences. The planner does not invent motives or model physical collisions.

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
