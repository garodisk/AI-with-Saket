# Analytics

Once a day the program reads the results of recent posts. Every Sunday it writes a private report, and every two weeks it proposes one experiment. Nothing about future content changes until the owner accepts it.

## Collecting

- `saket analytics collect` asks Buffer for posts of the last days (`follow_days`). It needs no model.
- Each post is measured at two **ages**: about 24 hours and about seven days. The program keeps the numbers read closest to each age, with the real age. Numbers outside an age's window are ignored.
- Buffer refreshes numbers once a day, so the age is counted to Buffer's refresh, not to our reading.
- A post made by this program carries its labels: audience, format, language and presenter. A post made directly in Buffer has none, and is counted but not compared by label.
- LinkedIn and Substack are entered by hand: `saket analytics add <post> impressions=900 reactions=12`. The post must be marked with `saket publish done` first.

## The report

`analytics/<Monday>/report.md`, made on Sunday from `report_time` on in New York, or by the next run if that one was dropped. `saket analytics report` prints the current week at any time, and writes nothing.

1. **Rhythm:** pieces published this week against the target for each place.
2. **New results:** each post that reached an age this week.
3. **Comparisons:** for each place, the middle result by audience, format, language and presenter, at seven days.
4. **Missing:** posts without numbers or labels, and numbers to enter by hand.
5. **Experiment.**

**Rules for comparing:**

- Only posts of the same age, in the same place, by the same number (`main_number`). A LinkedIn newsletter and a LinkedIn post are different places.
- The middle value (median), so that one lucky post doesn't decide.
- Every group shows how many posts it has. One with fewer than `fewest_posts` is marked as too few.
- The report never says why something did better. It can't know.

## Experiments

- A model proposes one change to try, for one place, with a reason from the report. Code checks that its figures are in the report.
- There is at most one new proposal every `experiment_every_days`, and none before there are results.
- `saket analytics accept <id>` makes it a decision that the next editions' ideas follow. A third of the ideas always stay outside the decisions. `saket analytics stop <id>` ends it, or declines it.

## Watching the schedule

GitHub can drop scheduled runs. If last week had an edition and this week's hasn't arrived by Tuesday noon, the daily run sends one alert.

## Safety

- Every file has one writer, because Drive has no locks: the daily run writes `results.json`, `experiments.json`, `alerts.json` and the reports. The Mac writes `by_hand.json` and `decisions.json`.
- If one part fails, such as Buffer, the others still run, the report says what is missing, and the run ends as failed.
- At most one email for each report, without any numbers in it.
