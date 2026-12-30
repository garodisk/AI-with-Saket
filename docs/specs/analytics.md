# Analytics

Once a day the program reads the results of recent posts. Every Sunday it writes a private report, and every two weeks it proposes one experiment. Nothing about future content changes until the owner accepts it.

## Collecting

- `saket analytics collect` asks Buffer for posts of the last days (`follow_days`). It needs no model.
- Each post is measured at two **ages**: about 24 hours and about seven days. The program keeps the numbers read closest to each age, with the real age. Numbers outside an age's window are ignored. Numbers entered by hand replace earlier ones for that age, so a mistake can be corrected.
- Videos that went straight to YouTube are read from YouTube, with views, likes and comments, only on the Mac: the daily run in the cloud doesn't get the key that can upload. It names how many it left out. A 0 there is a real 0, and a hidden number is left out.
- Buffer sends 0 both for "none" and for "the site didn't say". So its zeros are shown as "0 or not reported" and never compared. A 0 entered by hand is a real 0.
- Buffer refreshes numbers once a day, so the age is counted to Buffer's refresh, not to our reading.
- A post made by this program carries its labels: audience, format, language and presenter. One with a visual also has its topic, kind of opening, arc, number of slides and look. A post made directly in Buffer has none, and is counted but not compared by label.
- LinkedIn and Substack are entered by hand: `saket analytics add <post> impressions=900 reactions=12`. The post must be marked with `saket publish done` first.

## The report

`analytics/<Monday>/report.md`, made on Sunday from `report_time` on in New York, or by the next run if that one was dropped. `saket analytics report` prints the current week at any time, and writes nothing.

1. **Rhythm:** pieces published this week against the target for each place.
2. **New results:** each post that reached an age this week.
3. **Comparisons:** for each place, the middle result by each label, at seven days.
4. **Missing:** posts without numbers or labels, a reading that failed, and the numbers to enter by hand before the next report, each with the days on which it counts.
5. **Experiment.**

**Rules for comparing:**

- Only posts of the same age, in the same place, by the same number (`main_number`). A LinkedIn newsletter and a LinkedIn post are different places, and so are Reels and Instagram's carousels and pictures.
- The middle value (median), so that one lucky post doesn't decide.
- Every group shows how many posts it has. One with fewer than `fewest_posts` is marked as too few.
- The report never says why something did better. It can't know.

## Experiments

- A model proposes one change to try, for one place, with a reason from the report. Code checks that its figures are in the report.
- There is at most one new proposal every `experiment_every_days`, none when no post in the report has results, and a model is asked at most once for each week's report.
- `saket analytics accept <id>` makes it a decision that the next editions' ideas are told to follow, as part of the instructions. The prompt also asks to keep a third of the ideas outside the decisions. No code checks that share. `saket analytics stop <id>` ends it, or declines it.

## Watching the schedule

GitHub can drop scheduled runs. If last week had an edition and this week's hasn't arrived by Tuesday noon, the daily run sends one alert.

## Safety

- Every file has one writer, because Drive has no locks: the daily run writes `results.json`, `experiments.json`, `alerts.json` and the reports. The Mac writes `by_hand.json` and `decisions.json`. So once the cloud schedule is on, `run` and `collect` belong to the cloud.
- If one part fails, such as Buffer, the others still run, the report says what is missing, and the run ends as failed.
- At most one email for each report, without any numbers in it. If it was refused, the next run sends it without making the report again.
