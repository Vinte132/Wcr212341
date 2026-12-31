# Serial chapters without a writer executable

Use this path when a human or a chat assistant supplies prose. Planning, editing and persistence work in separate steps. No API key or network connection is needed. Use [the automated pipeline](PIPELINE.md) instead when calling a writer program.

## Start a private run

From the checkout root, use Python 3.10 or newer. Here is a small two-chapter exercise.

```sh
mkdir -p private
python3 - <<'PY'
import json
from pathlib import Path
book = json.loads(Path("examples/harbour/book.json").read_text())
book.update(series="Estuary", threads=["Replace the spare"])
Path("private/one.json").write_text(json.dumps(book))
PY
python3 serial.py plan private/one.json private/run1
echo 'Sela found the pin missing and fitted the spare.' > private/run1/01.txt
echo 'Ivo took the lamp when Sela told him the lock was open.' > private/run1/02.txt
python3 serial.py check private/run1
python3 serial.py finish private/run1
```

Replace those two sentences with your own scenes before finishing. The plan prints selected viewpoint events. Inspect the full local session.json for alternatives and offstage events. Revise the numbered passages and rerun check as often as needed. If the plot changes, update the outline and plan in a fresh folder. List every unresolved matter in threads, in the same words each chapter. When a chapter settles one, move it to resolved. A thread that is in neither list is reported as dropped, with the chapter that opened it, by plan, check and resume. The warning never blocks finishing, and it stays until the thread is listed again or resolved. Required and excluded phrases and exact duplicate scenes are hard checks. Stylistic warnings call for editorial judgment. To check any other prose file, such as a chapter you wrote elsewhere, run `python3 style.py story.md`.

## Continue after closing the session

```sh
previous=private/run1/finished/continuity.json
python3 serial.py resume "$previous"
cat > private/two.json <<'JSON'
{"series":"Estuary","title":"The Ironmonger","threads":[],"resolved":["Replace the spare"],"scenes":[
 {"scenario":{"pov":"Ivo","kind":"dialogue","options":[
  {"actor":"Ivo","at":"landing","action":"Order the spare","requires":["lock open"],"learns":["spare ordered"]}]}}
]}
JSON
python3 serial.py plan private/two.json private/run2 --previous "$previous"
echo 'With the lock open, Ivo could finally order another pin.' > private/run2/01.txt
python3 serial.py check private/run2
python3 serial.py finish private/run2
```

Finish creates a clean chapter.md and a portable continuity.json. The latter includes the full text, declared events, outstanding threads and current cast state across all chapters. Store it privately under a different name per series and chapter. Resume replays the events and checks agreement with the saved state. Choose the parent snapshot explicitly for a rewrite. Nothing is sent to GitHub. Outputs are unencrypted. Checksums help detect accidental edits and do not authenticate the author.

Use the same series identifier across chapters. Separate independent universes even if character names overlap. Each output directory is single-use. There is no database to merge. Check the prose yourself for facts the outline did not encode.
