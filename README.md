# Scene simulator

Try several versions of a scene before saving one. Track who knows a fact, where they learned it and whether a later action depends on it. Review prose across scene boundaries.

Python 3.10+ with the standard library is enough. Run from the project directory.

```sh
python3 engine.py preview example.json --db :memory:
python3 -m unittest -v
```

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

Facts and names match exactly. Goals are context for the writer. The engine accepts declared observations and moves, so check their plausibility yourself. It cannot infer events from prose, verify canon or generate fiction. Prose warnings flag repeated openings, short sentence runs, number density and contrast phrasing. They are rough prompts for review and never block saving.

## Privacy and automation

Keep real drafts under private/ or outside the checkout. Git exclusions help prevent accidental commits. They provide no access control. Database files contain plaintext. Keep private output out of public issues and workflow logs.

The Simulator checks workflow runs tests and previews only the synthetic example on relevant pushes or manual runs. It needs no model credentials or paid API. Local commands work offline.
