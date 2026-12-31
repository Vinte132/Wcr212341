# Comparing writing methods

The question is whether shorter drafting passes help someone reading the **finished passage**. Every condition gets the same visible events, overall word budget and one revision. Shorter passes receive their own next events and all prose written so far. The writer never receives the hidden world state from the simulator.

## A first pilot

[Read the fictional ferry samples](examples/ferry). One assistant wrote and manually edited all three versions in a shared conversation, with no independent readers. They differ in incidental details, including a wedding and a painted door. This was a workflow trial. It cannot isolate a burst-size effect.

| Words requested per burst | Sample | Actual bursts | Revised words | Warnings before → after |
| --- | --- | --- | --- | --- |
| 200 | 002 | 189 + 188 + 182 + 184 | 801 | 0 → 0 |
| 400 | 001 | 386 + 370 | 763 | 2 → 0 |
| 800 | 003 | 803 | 822 | 0 → 1 |

The 400-word revision broke up a stack of short dialogue paragraphs. Two overlapping windows in that single exchange had triggered both flags. In the 800-word revision, clarifying a family relationship triggered a warning for short sentences across two speakers. Since v0.9.0 the short-sentence and repeated-opening checks skip dialogue, so that warning no longer appears. The 200-word version added a payoff to the flower petals without changing its warning count. Read the endings before deciding which edits to keep.

Run the following commands from the repository root. The pilot is complete and needs no model, network or account.

```sh
python3 experiment.py report examples/ferry
python3 experiment.py blind examples/ferry private/reading
```

## Run a fresh experiment

Use Python 3.10 or newer. Create a new folder for every run. Use a v0.4 packet with at least as many direct viewpoint events as the largest number of bursts. With the default budget that means four events. Each event is assigned once in order. A simultaneous group may span a burst boundary.

```sh
mkdir -p private
python3 workshop.py plan scenario.json --db :memory: > private/packet.json
python3 experiment.py init private/packet.json private/run1 --keep Ellis --keep Mara
python3 experiment.py next private/run1
```

The last command prints the next filename and prompt. Write the prose alone to that filename inside private/run1 and repeat next until complete. A default run needs seven drafting passes and three whole-passage revisions. Required phrases are checked in both versions and supplied to the revision prompt. Use phrases that belong in all versions. Keep the design and prior responses unchanged during a run.

Alternatively use a trusted text-in, text-out executable. Replace my-writer with the executable and its arguments. Review its data handling and cost before starting. The tool passes the prompt on standard input, allows 180 seconds per call, and skips completed responses on restart. No writer is included. Run only one writer process per folder.

```sh
python3 experiment.py run private/run1 --writer my-writer
python3 experiment.py report private/run1
python3 experiment.py track examples/ferry private/run1
```

To compare writing approaches, use repeated --approach flags. The command below sets up 12 pairs and 40 calls. Init itself never calls a model.

```sh
python3 experiment.py init private/packet.json private/run2 --sizes 200 400 800 --words 800 --repeats 2 --seed 17 --approach "Lead with dialogue" --approach "Lead with physical action"
```

Each repeat shuffles every size and approach combination once. The seed controls order and reader labels. It cannot control a writer's sampling. Keep the same writer settings and use independent contexts where possible. Choose burst sizes of at least 50 that divide the total exactly. Runs allow up to 240 calls.

## Reader evaluation

Send a reader only the folder created by blind. It contains shuffled, numbered passages and a ratings.json file. Preserve the digest fields. Fill every null with an integer from 1 to 5. Use 1 for distracting problems, 3 for adequate and 5 for especially effective. Judge each passage independently before reading the experiment report.

| Criterion | Reader question |
| --- | --- |
| Flow | Could you follow the action without rereading or sensing joins? |
| Voice | Could you distinguish speakers through their choices and language? |
| Continuity | Did actions follow from what the characters could know at the time? |
| Competence | Did the characters make convincing use of their opportunities? |

```sh
python3 experiment.py report examples/ferry --ratings private/reading/ratings.json
```

A changed source passage invalidates the matching score sheet. Labels conceal method and stage for casual review. Similar prose may still reveal pairs. Use a new destination for each reader.

## Interpreting results

The report shows every pair. A pair enters the averages only when each burst and both full versions are within 20% of their respective targets and contain all required phrases in the assembled versions. A missing phrase or a length miss remains visible. An eligible count of zero means no estimate. Word counts split on whitespace.

Changes are revision minus original. Lower warning density means fewer flags per 1,000 words. Higher reader changes mean stronger ratings on that dimension. Inspect both separately. RF codes are heuristics, some trigger only once per passage, and one issue can trigger several flags. Recurrence counts all pairs, including excluded ones. A code can persist even if it moves to a different passage. Track counts how many experiment folders exhibited the code and whether it cleared, persisted or appeared during editing.

Experiments never commit a story. Keep private runs under private/ and never post prompts or reader files to public logs. The public samples and automated checks use invented material.
