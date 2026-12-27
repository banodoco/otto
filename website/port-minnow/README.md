# Port Minnow

A small exercise for you and your agents. The harbor, measurements, issue and pull request are fictional.

Start with [the vision](vision.md). Follow [Nell’s report](issue.md) through [intake](ingest.md) and [triage](digest.md) to [the gap](gaps/mast.md). Read [the plan](projects/span/plan.md), [the drawings](projects/span/inputs.md) and [the task](projects/span/tasks.md). See what changed for [the next reviewer](review.md).

[This harbor’s rules](otto.toml) require every project to name one gap.

Run `otto check` in this folder. In a copy, change `gap:mast` to `gap:fog` in the plan and run it again. Otto catches the missing gap. The reviewer still has to see whether the boat fits.

Tested with Otto 0.5.0 and 0.6.0. Use `otto --version` to check your install.

For CI, run the same check in the folder containing `otto.toml`. The GitHub Actions example in the guide uses Otto Dev’s own paths and install steps.
