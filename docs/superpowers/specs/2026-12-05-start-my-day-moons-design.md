# Start my day: where you stopped yesterday (moons on the horizon)

## Goal

The morning cover shows where you stopped on the last working day. Each issue left open stands on the horizon as a moon. The last one you touched is where you stopped, with Claude's next step for it. At Start my day the sun rises behind that moon.

## Background

- The night cover of Wrap my day shows the week's closed work as constellations. The morning cover had no picture of the day before.
- Decisions made with the user (2026-12-05):
  1. Show only the open work left from the last working day, not the work done.
  2. The look is "Moons on the horizon" (prototype B), round 2 (B2).
  3. Write the design from B2.
  4. "Last touched" is your own changes and comments in Linear, not Linear's last update by anyone.
- The prototype is `.impeccable/mocks/start-my-day/b2.html` (local and gitignored). `?play` plays the whole morning with a caption for each step. A code review and a design audit found 22 points; the prototype fixes all of them except the two that this spec decides (the data, and the labels' place).
- The prototype's `check.mjs` is the reference for the build's browser check.

## Scope

In:

1. The data: which issues, their order, and the next step.
2. The moons on the morning cover, and the note "You stopped here".
3. Pointing, keys and screen readers.
4. The moons in the sunrise.
5. Small and short windows.
6. The new sky colors in DESIGN.md.

Out:

- Moons for work that was not on the Today list.
- Moons in the band during the day, or on the night cover.
- A setting to turn the moons off. The cover already has Reduce motion.

## 1. The data

**The issues.** The moons are the issues on the previous working day's Today list (`db.get_today(previous_working_day)`) that are still open now. Wrap my day copies them to today's list and keeps yesterday's list, so the list is there in the morning. After a weekend, the previous working day is Friday.

**When you last touched each one.** `touched_at` is the later of two times: your newest entry in the issue's history (you, the viewer, are the actor), and your newest comment on the issue.

- Only times before the start of today (local time) count. So the morning's own changes, and a fetch again after a restart, do not move a moon.
- A history entry that changes only the due date does not count. It is planning, not work: the "Set due" buttons of Wrap my day and of the morning plan make these entries. An entry that changes the due date and any other field (status, title, description, priority, assignee, project, estimate, cycle, parent or labels) counts.
- Changes by other people and by integrations do not count. Work in GitHub counts only when it changes the Linear issue.
- An issue with no change by you gets `touched_at: null`.

The app already reads issue history with its actor for due-date slips (`linear.due_date_history`). This is one more query of the same kind, for the issues of the list.

**The order.** Left to right by `touched_at`, oldest first. An issue with no time goes first. Issues with the same time, or with no time, keep the Today list's order. The last moon is where you stopped.

**The next step.** The wrap-up's items get an optional `next` field: the first concrete step to take next on the issue, at most 160 characters. The `report_wrapup` tool accepts it (`WrapupItem` in `mcp_server.py`) and clips it (`tools.report_wrapup`). The wrap-up prompt (`wrapup.py`) asks for it for each `carry` and `move` item. The moons read it from the previous working day's wrap-up. An older wrap-up, or an item with no `next`, gives no next step.

**The endpoint.** `GET /api/yesterday` returns `{day, issues: [{issue_id, touched_at, next}], error?}`, with the issues in that order. The app calls it once a day, the first time the morning cover shows, and keeps the answer in `state`. Titles, statuses, clients and projects come from the issues the app already has. If Linear cannot be read, the answer is an empty list with an `error`, and the cover shows no moons, as before this change. After an error answer, the app reads it again, at most once in 5 minutes.

**At most 7 moons.** With more than 7 issues, the 7 most recently touched ones show. The others are still in the checklist.

## 2. The moons

- **The moon.** A 26px moon on the crest of the hills, in even slots across the sky between the cover's side margins.
- **Phase is status.** The moon waxes (lit from the right), as the real moon does. The phase comes from the issue's `state.type`:
  - `triage`, `backlog` or `unstarted`: a new moon, with a thin lit edge and a faint earthshine;
  - `started`, with the name "In Review": gibbous (80% lit);
  - any other `started` status: half lit.
  Only open issues show, so no other type gets to the moons, and the phase scale has no full moon.
- **The labels** sit above the moon: the title (12px, 600, one line, ellipsis) and, under it, the client, else the project, else "No project" (11px). Both are in the moon ink at full strength. They measure 4.8:1 or more on the dawn horizon at the 560px and 708px skies.
- **The entrance.** The moons come up one by one from the left, 170ms apart, starting at 350ms (520ms each, rising 8px as they fade in). The note fades in last. With Reduce motion, they show at once.

## 3. Where you stopped

- **The note.** Above the last moon is a small night panel (55% night, a 20% white hairline, 12px white text). Its heading is **You stopped here · 6:31 PM**, with the last moon's `touched_at`. Under it is **Next** in Sky Amber, then the next step. With no next step, the line is not there; with no `touched_at`, the time is not there.
- **Its place.** The note is centered on the last moon and kept inside the sky. If it would cover Start my day or its key hints, it moves to the right of them.
- **The same time everywhere.** The note and the moon's tooltip both show `touched_at`. The prototype shows the time of Wrap my day in the note; the build does not, so the two times cannot disagree.

## 4. Pointing, keys and screen readers

- **The link both ways.** Pointing at a moon, or focusing it, lights the moon and its checklist row. Pointing at a row lights its moon. When a moon lights a row that is scrolled out of the checklist, the checklist scrolls so the row shows; the page does not scroll.
- **The tooltip.** A moon's tooltip shows the status and "last touched 6:31 PM"; then the ID and the title; then the next step. A time on an earlier day than the last working day has its weekday: "Wed 6:31 PM". (The prototype also showed the pull request; the app's issues do not carry one, so the build leaves it out.) It opens above the moon and above the note, so it never covers the note. Escape closes it, and so does moving the focus out of the cover.
- **A moon's action.** A click, Enter or Space on a moon moves the focus to its row, as the chips in the brief do. An issue with no row (for example one that Wrap my day moved to a later date) opens in Linear, as on the Today band. Enter starts the day only from a row or with nothing focused, as `todayKey()` does today.
- **Focus ring.** On a moon, the ring is 2px of moon ink with a 2px offset. The sky's white ring cannot be seen on the dawn.
- **Accessible name.** It starts with what the moon shows: "Split the invoice job, Billing. You stopped here. In Progress, last touched 6:31 PM. Next: …". Only the last moon says "You stopped here". The tab order is the checklist, Start my day, then the moons from left to right. The moons are a group named "Still open from yesterday"; screen readers skip the note, because the last moon's name already says it.

## 5. The moons in the sunrise

- **The state.** `startDay()` keeps the checked ids in `state.planRiseChecked`, next to `state.planRiseAt`. `coverView(b, true)` draws the moons from that set: checked moons `up`, the others `down`, the dawn glow at the last moon, and `--moon-x` for the sun. The app redraws the cover when the save returns. Every moon animation is offset by `--elapsed`, as the app's sunrise is, so that redraw goes on from where it was. When the sunrise ends, the set is cleared.
- **The timeline** (the app's 2.35s sunrise):
  1. The sun rises behind the last moon. In the last 30%, it moves to its place in the band.
  2. A warm glow spreads from the last moon (to 45%).
  3. Each checked moon fills with light (500ms) when the glow reaches it, at 150ms plus up to 600ms with its distance. It gets a warm edge and a glow, so it stays clear on the pale dawn.
  4. Unchecked moons dim to 35%.
  5. The labels and the note fade with the cover's text (by 13%). All moons fade between 58% and 68%.
- **Reduce motion.** No sunrise, as today: the band shows at once.

## 6. Small and short windows

- **760 wide.** The titles shorten with an ellipsis. The tooltip and the accessible name have the full title.
- **A short sky.** The cover's sky is at least 560px tall, so in a window under about 610px the horizon is below the fold. When the last moon is below the window's bottom edge, the note hides, and the brief gets a third line: **Stopped** (run-in, Sky Amber) "at 6:31 PM on [ENG-123 chip]. Next: …". The moons stay on the horizon; they show when you scroll.
- **Resize.** A `ResizeObserver` on the sky places the moons and the note again when the sky changes size, as the night sky does. It does not run during the sunrise.

## 7. Colors and DESIGN.md

The new colors are fixed, like the rest of the sky. In the code they are custom properties on the moons' layer. DESIGN.md's Sky section gets them:

| Name | Value | Use |
|---|---|---|
| Moon ink | `#140f26` | the labels and the focus ring on the horizon |
| Moon light | `#fff3dc` | the lit part of a moon |
| Moon day | `#fff1d6` | a checked moon's fill at sunrise |
| Earthshine | `#57507f` to `#241d40` | the dark part of a moon |
| Dawn glow | `rgb(255 206 150)` at 85% to 0 | the glow from the last moon |
| Checked edge | `rgb(150 86 60 / .8)` | a checked moon's rim at sunrise |

"The Today Sky" section's morning cover paragraph gets the moons, the note and the short-sky line.

## Edge cases

- No issue left open: no moons, no note and no brief line. Start my day works as today.
- No wrap-up, or no next step for an issue: no Next line in the note, the tooltip, the brief line or the accessible name.
- Linear cannot be read: no moons; the brief's other parts are not affected.
- No change by you on an issue: the moon goes first, and its tooltip has no time.
- More than 7 issues: the 7 most recently touched.

## Testing

- **Backend** (`test_api.py`, `test_tools.py`):
  - `/api/yesterday` takes the previous working day's list, drops closed issues and orders by `touched_at`.
  - `touched_at` counts only your history entries and comments, only before today, and not a change of the due date only.
  - It reads `next` from the wrap-up, caps the list at 7, and returns an empty list with an error when Linear fails.
  - `report_wrapup` accepts and clips `next`.
- **App:** a Playwright check on fake data, as for the night sky, in Chromium and WebKit at 1120×800, 760×800 and 760×520. It covers what the prototype's `check.mjs` covers:
  - the order and the note;
  - the link both ways and the checklist scroll;
  - Escape and Enter on a moon;
  - the short-sky line;
  - the sunrise across the redraw (dim and fill);
  - the band, the empty and no-wrap-up cases, Reduce motion, and no overlaps after a resize.
- Not covered: the real app with real data. The build's check runs on fake data.

## Assumptions to review

- TodoHub writes to Linear with your key, so its writes count as yours, except a change of the due date only. These count: a comment merged from To review, the comment of a Claude session start, a status change in the app.
- Yesterday's open work is the previous working day's Today list, still open. An issue you worked on but did not put on Today does not show.
- The wrap-up runs from 3 PM. Work after it gets a next step only after a Redo of the wrap-up.
- At most 7 moons fit the narrowest sky with readable labels.
- The gibbous phase uses the status name "In Review", as the start prompts do. A team with another name gets a half moon.
- A full moon shows only during the sunrise, as "checked for today". No other screen uses the moon phases.
