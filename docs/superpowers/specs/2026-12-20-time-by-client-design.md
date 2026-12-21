# Time by client: an estimate of your hours, and your answer in Wrap my day

## Goal

- TodoHub estimates the hours of work on each ticket, day by day.
- Wrap my day shows the estimate of the day by client. You change the hours that are wrong.
- A new **Time** tab in Insights reports the hours by client for a week or a month.

## Scope

In:

- The estimate from your prompts in Claude Code, and a default for a closed ticket with no trace.
- The hours step in Wrap my day, and the same step for a day of the past.
- The Time tab: tiles, the By client table with its tickets, and a copy for a report.
- One switch in Settings → You. It is off until you turn it on.
- The README, `DESIGN.md`, the guide and the CHANGELOG.

Out:

- Hours for each ticket in the step. The step asks by client; the hours of a ticket stay an estimate.
- Meetings by client. An agenda event has no client today. The step shows the day's outside meetings as a reminder only.
- Prompts in other tools (Cursor, Antigravity, Claude Desktop).
- A CSV file, an invoice, rates and money.
- The hours of a teammate. Each Mac holds its own hours.
- A setting for the two 15-minute values.

## Definitions

A day is a day in the Mac's time zone, as in `stats.py`.

- **Prompt:** a message that you typed in Claude Code. TodoHub reads it from the session files in `~/.claude/projects`. It skips the messages of subagents, tool results, commands, and the sessions that TodoHub starts itself (`entrypoint` is `sdk-cli`).
- **Measured:** each prompt claims the time to your next prompt in any session, 15 minutes at most. Two sessions at the same time do not count twice.
- **The ticket of a prompt:** the issue ID in the session's branch name. Without one, the last issue ID that you named in that session before the prompt. When you named none before it, the first one that you named after it. An issue ID has the key of your team or of one of your other teams.
- **Assumed:** a ticket that you closed on that day, with no measured time on any day, gets 15 minutes.
- **Client:** the client of the ticket, as in the rest of the app. A ticket with no client is **Internal**. A prompt with no ticket is **No ticket**, under the name of its folder.
- **Answer:** the hours that you save for one day and one client in the step.
- **Confirmed:** hours of a day and a client that have an answer. **Estimate only:** hours that have none.

## The estimate of a day

1. Read the prompts of the day and give each one its claim and its ticket.
2. Add the claims by ticket, and by folder for the prompts with no ticket.
3. Add each ticket that you closed that day and that has no measured time: 15 minutes.
4. Read from Linear the client, the project and the title of each ticket.
5. Store the result.

TodoHub stores each day because Claude Code deletes old session files. A day is read again on each request until one read happens after the day is over. After that, the stored day does not change.

You can give a folder a client once ("Belongs to…"). The choice also covers the folders in it, and the nearest choice wins; so one choice for a worktrees folder covers each worktree. From then on, each estimate puts those hours on that client. Stored days change too.

## Your answer

- An answer replaces the estimate of that day for that client.
- The tickets of the client keep their shares of the estimate. With an estimate of 2.0 hours on two tickets (1.5 and 0.5) and an answer of 4, the tickets get 3.0 and 1.0.
- An answer for a client with no estimate that day makes one line, **Other work**.
- An answer of 0 removes the client from that day.
- A day with no answer stays in every report with its estimate.

## The hours step

**Wrap my day** (the button and **w**) opens the step before the sunset, when the switch is on.

- Title: "How did you spend today?". One line gives the day and the total of the estimate.
- One row for each client with an estimate, then Internal, then No ticket. Each row has its sources ("2 tickets · 18 prompts · 1 with no trace") and an hours field in steps of 0.25, filled with the estimate.
- A click on a row shows its tickets, with the hours and the source of each one. They are read-only.
- **Add a client…** adds a row for one of your client labels with no estimate that day.
- When the agenda of the day has meetings with people from outside, one line names them and their total time. It changes no number.
- The total row adds the fields as you type.
- **Save and wrap my day** (↵) saves an answer for every row, then the day wraps as today.
- **Skip** (esc, ×, a click outside) saves nothing, then the day wraps as today.
- A row that TodoHub cannot estimate (Linear or the session files cannot be read) says why. The fields stay empty and Save still works.

After the wrap, the dusk view has an **Hours** button next to Weekly check-in. It opens the same step for today, with **Save** in place of the two buttons. ⌘Z on the wrap does not remove the answers.

## The Time tab

A third tab of Insights, after Weekly digest, when the switch is on.

- **Week · Month**, and arrows to go earlier and later. A week is Monday to Sunday.
- Tiles: **Hours** (and the period before), **Client work** (and its share), **Confirmed** (and its share), **No ticket**.
- A lead sentence: "About 41.2 hours this week: 14.5 for 4 clients. Globex has the most: 8.6. You answered 4 of 5 days in Wrap my day."
- **By client**: a row for each client, then Internal, then No ticket, with Hours, a bar (confirmed, estimate only), Confirmed, Estimate only and Tickets.
- A click on a row shows its tickets: the ID, the title, the hours and the source ("29 prompts on 2 days", "No trace: the default, 15 min"). A No ticket row shows its folders, each with **Belongs to…**: for this folder, or for every folder in the folder around it. A client shows its first eight tickets and folders, then "+ N more".
- In the week view, a line of days ("Mon ✓ · Tue ✓ · Wed – · Thu ✓ · Fri ✓") shows which days have an answer. A click on a day opens the hours step for that day.
- **Copy for the report** copies one line for each client: "Globex: 8.6 h".
- A panel, **How the hours are estimated**, gives the rules of this document in five lines.

The prototype (`.impeccable/mocks/time/`, look Now) shows the step and the tab. This document differs from it in two places: no hours field on a ticket, and no CSV button.

## Backend

- `hours.py` (new): the prompts of a day, the claim, the ticket of a prompt, the estimate of a day, and the answer applied to an estimate. The functions take the lines of the session files and shaped issues, so the tests need no file and no network.
- `db.py`: `work_hours` (a day's estimate: day, identifier or folder, client, project, title, measured or assumed, hours, prompts), `work_days` (when each day was last estimated) and `hours_answers` (day, client, hours). The folder choices go in `meta`.
- `linear.py`: one read of issues by number for your team keys. The other reads exist.
- `config.py`: `hours = false` under Settings → You.
- Routes:
  - `GET /api/hours/day?day=`: the step's rows for one day, its outside meetings, and its answers.
  - `PUT /api/hours/day`: the answers of one day.
  - `GET /api/hours?start=&end=`: the days of a period, by client and ticket, with the answers applied. It estimates each day of the period that is not final. A day with no session file gets only the defaults of its closed tickets.
  - `PUT /api/hours/folder`: the client of a folder and the folders in it. `GET /api/hours` returns these choices.

With the switch off, the routes answer 404 and TodoHub reads no session file.

## Parts

1. Backend: the estimate, its storage and the routes.
2. The switch, and the hours step in Wrap my day.
3. The Time tab. It starts after the Insights filter and range change is merged, because both change the Insights page head.

## Assumptions

- A prompt measures attention in Claude Code. Calls, email, Slack and reading leave no trace. The step is where you add them.
- The two 15-minute values come from one dry run on one person's 8 weeks. With a 5-minute claim, the weeks came to about 30 hours; with 15 minutes, to 40 to 60.
- In that dry run, 83% of the measured hours got a ticket, and most closed tickets had no prompt.
- The fields of a session file (`timestamp`, `gitBranch`, `cwd`, `entrypoint`, `sessionId`, `isSidechain`, `isMeta`) are not a documented format. TodoHub skips a line without a timezone-aware `timestamp`, `cwd`, or `sessionId`; optional fields (`gitBranch`, `entrypoint`, `isSidechain`, `isMeta`) default to empty/false.
- `entrypoint: sdk-cli` marks the sessions that TodoHub starts. This was checked on one Mac.
- Claude Code deletes session files after 30 days by default. This was not checked: one Mac still had files from two months before.
- A person who does not use Claude Code gets the defaults and their answers only.

## Tests

- Backend: the prompt filter, the claim (a gap longer than 15 minutes, two sessions at once, the last prompt of a day), the ticket of a prompt (branch, named in the session, none), the default for a closed ticket, a day that is over, an answer with shares, an added client, an answer of 0, a folder with a client, the routes with the switch off.
- Front end: the period of a week and of a month, and the total of the step.
- Browser check with the fake backend, in Chromium and WebKit at 1120 and 760 px: the step (answer, add a client, Save, Skip, **w**, a source that cannot be read), the Time tab (week, month, arrows, a client's tickets, a folder's client, a day of the past, the copy), Dark.
