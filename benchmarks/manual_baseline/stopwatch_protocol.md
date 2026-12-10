# Manual Baseline Stopwatch Protocol

Measures the manual teardown and setup time required to switch from Workspace A to Workspace B without `wcg`.

## Task

Using the **`typical`** scenario (3 terminals, 2 Git repositories, 3 containers, editor files, and browser tabs):

1. Start with Workspace A fully active.
2. Start the stopwatch when beginning manual teardown of Workspace A.
3. Close/pause Workspace A services, switch directories and branches, start Workspace B containers, open terminals at Workspace B directories, reopen editor files, and open browser tabs.
4. Stop the stopwatch when **"Ready to Work"** is true:
   - All 3 terminals open in the right directories
   - Both Git repositories on the target branch
   - All 3 containers running and healthy
   - Editor files open
   - Browser tabs open

## Runs & Recording

- Each team member performs **at least 3 runs**.
- Record each run in `stopwatch_template.csv` (or a copy `stopwatch_results.csv`).
- Report mean, median, min/max range, participant count, and total run count in Chapters 1 and 4.
