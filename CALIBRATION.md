# Scene calibration

In Actions, choose **Scene calibration** and **Run workflow**. Select 1–20 worker jobs and a total trial count. GitHub schedules the jobs as capacity permits. A separate preparation job sets the matrix and a final job combines the results. The public workflow only uses the synthetic calibration.json. Download the calibration artifact from the completed run. Keep original manuscripts and character data private.

Run the same experiment locally with Python 3.10+ in a fresh output directory.

~~~sh
python3 brain.py run calibration.json private/demo --workers 4 --trials 400
python3 workshop.py prompt private/demo/report/route-1.json --db private/demo/story.sqlite
~~~

Local run processes shards sequentially. To distribute privately, provide identical code, book and database snapshots to workers. Replace run with shard and add --index N, once for each zero-based index. Collect part-*.json into one fresh directory and use merge with the same arguments as run. Use trusted workers. Counts are checked for completeness and the leading routes replayed, but the reducer cannot verify every reported count independently.

## Interpretation

Start with calibration.json. Each scenario follows workshop.py plan. Supply one inclusive integer priority range per option in order. An experiment draws priorities using seed plus trial index. The planner enforces location, knowledge and skill constraints. Up to ten routes are ranked by frequency with earliest sample breaking ties. Different offscreen events count as different routes, even if the viewpoint sees identical events.

The optional focus map groups existing actions under any of the twenty labels in brain.ROLES. Each group measures how many trials included at least one listed action. These are counters, not language models. All workers evaluate every configured group. An absent perspective requires authored actions and rules before it can influence decisions.

The report checks supplied samples for stock phrases, watchlisted names, quoted speech, previous openings and existing review flags. Assess short fragments by ear. Scene length penalties have little meaning for fragments. No quality score selects a canonical draft.

Use --db private/project/story.sqlite across all commands for a continuing project. Follow workshop.py preview and commit only after reading the chosen route and prose. A commit invalidates old packets. Use --memory private/project/editorial.sqlite with workshop.py prompt and memory.py to isolate reader feedback. See MEMORY.md for feedback commands. No external writer or model credentials are required for simulation.
