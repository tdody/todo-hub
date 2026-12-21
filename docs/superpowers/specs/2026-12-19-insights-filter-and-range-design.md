# Insights: a filter by side, a date range, and By client

## Goal

- One filter for the Overview shows all work, client work or internal work.
- A range menu replaces the fixed 8 weeks: the last 4, 8 or 13 weeks, this quarter or last quarter, with arrows to go earlier and later.
- A new **By client** panel lists each client, and Internal, with its counts.

## Scope

In:

- The filter, the range menu, tiles that count the range, the By client panel.
- Lead sentences that compare the range with the weeks before it.
- The current week drawn as "so far", and a click on a week that opens its Weekly digest.
- A range end on the stats routes, counts for each list, and the cost of a range.
- The README, `DESIGN.md`, the guide and the CHANGELOG.

Out:

- A filter for one client. A By client row opens that client in the Client tab.
- A free date picker and monthly bars. A range is 13 weeks or shorter, so every chart stays weekly.
- Pull requests by client: GitHub knows no client.
- The Weekly digest's own layout.

## Definitions

A week is Monday to Sunday in the Mac's time zone, as in the rest of `stats.py`.

- **Range:** a number of whole weeks (1 to 13) and the week it ends in. "Last 8 weeks" ends in this week.
- **Quarter:** the whole weeks that start in the calendar quarter. Q3 2026 is Jul 6 to Oct 4. This quarter ends in this week.
- **Step:** the arrows move the range by its own length; for a quarter, by one quarter.
- **List:** an issue's list is `client` when it has a client label and the Client side is on, else `dev` (shown as Internal). This is the `list` that `shape_issue` already sets.
- **A candidate's list:** `client` when the card has a client label, also a new one, else `dev`.
- **The weeks before:** the same number of weeks that end where the range starts.

## The page

The tab line of Overview holds the two controls on the right. On a narrow page they go to a second line.

- **Filter:** All · Client · Internal, keys `1` `2` `3`. Hidden when the Client side is off.
- **Range:** a menu button that shows the name and the dates ("Last 8 weeks · Oct 26 – Dec 20"), between two arrows, keys `[` `]`. The later arrow is off when the range ends in this week.
- The app remembers the filter and the range length on this Mac. A quarter and a step are not remembered.

Tiles, for the range and the filter:

| Tile | Figure | Under it |
|---|---|---|
| Closed | issues completed | the count in the weeks before |
| Opened | issues opened | the count in the weeks before |
| Pushed 2+ times | open issues now | "of N open with a due date" |
| Cost | what every run cost | cost a week, and "this week $X of your $Y weekly cap" |

Cost and Pushed 2+ times do not compare. Cost has no list. When the range starts before the first recorded run, the Cost tile says since when runs are recorded.

Panels, in order:

1. **Client vs internal.** Not filtered: it is the split.
2. **By client** (new). A table: Client, Closed, Opened, Open now, Late now, Pushed 2+, and a total row. Closed and Opened count the range. The other three count the open issues now. Not filtered. Under Internal, one row for each project of the Internal issues, the busiest first, then No project; six show, and a link shows the rest. A click on a row opens that client in the Client tab, or that project; Internal opens the Internal tab. Hidden when the Client side is off. A last column, Oldest, gives the age in days of the oldest open issue.
3. **Issues.** Filtered. The toggle has a third view, Days to close: the median days from creation to completion, one bar a week.
4. **Pull requests.** Not filtered; a tag says "All work" when the filter is on. Under the bars, a second chart: a bar a week with the lines added (greens, up) and deleted (reds, down) by the merged pull requests, a shade for each repository, at most five (the smallest ones are Other repos). A week more than twice as tall as the others is cut. No comparison with the weeks before. The lead also gives the median time from the creation of a merged pull request to its merge.
5. **Slipped due dates.** Filtered. A tag says "Open issues now", because the range cannot change it. Its folded By client table goes.
   **On time** (added before the merge, at the user's request). Filtered. The share of the issues closed with a due date that were completed on or before it, per week, with the same share for the weeks before. It sits above Slipped due dates.
6. **Approval rate.** Filtered.

A tag next to a filtered panel's title names the list when the filter is on.

In each chart, the current week has a dashed outline and the legend names it "So far". A click on a week opens the Weekly digest for that week. The digest reaches 26 weeks back.

## Backend

One light read of Linear gives every issue count on the page: the dates, status type, project and labels of my issues.

- `stats.by_list(items, count)` returns `count` for all items and for each list. The issue and approval routes use it, so the filter needs no new read.
- `stats.issue_counts` also counts the issues closed in each week.
- `GET /api/stats/issues` takes `end`, a day in the last week of the range, and up to 28 weeks. It answers `{all, client, dev}` (each `{weeks}`) `clients`: the same weekly counts for each client label, and `projects`: the same counts for each project of the Internal issues. The app asks for twice the range and takes the first half as the weeks before. Client vs internal and By client come from this answer, so Insights does not call `/api/stats/balance`.
- `Linear.my_issue_dates(since, before)` also reads the labels, and leaves out the issues created after the range. A range in the past then costs no more than a current one.
- `GET /api/stats/approval` takes `end` and answers `{all, client, dev}`. The app asks twice, for the range and for the weeks before, because the drop reasons are a total.
- `DB.decisions_since` also returns the card's client label. `stats.approval_rate` leaves out decisions after the last week.
- `GET /api/pulls/weekly` takes `weeks` and `end`, and caches each range. Each week has the lines added and deleted in each repository. `pulls.weekly` makes one query a week, at the same time: one query for the lines of 8 weeks passes GitHub's 10-second limit. Each week also has the hours from creation to merge of each pull request. A week that is over is read once for each run of the backend.
- `GET /api/stats/cost` answers the cost of the range and the day of the first recorded run.
- Each week of `GET /api/stats/issues` also has `close_days` (the days each completed issue took), `due_closed` and `on_time`. The Linear read also takes `dueDate`.
- An open issue has `created_at`, for the Oldest column.
- `GET /api/digest` takes `week` up to 26, and counts the week's runs from the database, not from the latest 200 runs.

## Assumptions

- The sweep sets a client label on enough client cards for the approval split to mean something. On the author's data, 39% of the cards decided in 8 weeks have one.
- The GitHub query stays under its 10-second limit for 13 weeks. On the author's data it took 4 to 7 seconds. Lines are still read for two weeks only.
- `reviewed` reads 100 pull requests at most. A long or old range can count fewer reviews than you did.
- Runs are never deleted, so an old range has its cost. Runs before the first recorded one cost nothing here.

## Tests

- `stats`: `by_list`, closed issues in `issue_counts`, `approval_rate` with decisions after the range.
- Routes: the counts for each list and client, `end` on the issue and approval routes, the cost of a range, the pull request cache for two ranges, a digest 9 weeks back with its runs.
- Front end: the range arithmetic (quarters, steps) with `node --test`.
- Both engines at 1120 and 760 px, with a fake backend.
