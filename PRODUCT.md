# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Primary: a person with client work and internal work.** Splits the week between issues with a client label in Linear and the other issues, against a client target. Reports on progress each week to a non-technical reader through an optional weekly check-in. Works across Slack, Gmail, Grain, Google Calendar, HubSpot, Linear and GitHub all day, between meetings.
- **Also: teammates in other roles,** such as an account manager, an executive or an engineer. Some write no code. Their team, sources, labels and sweep agent can differ. In **Settings → You → Your work**, each person turns on only the parts that they need: Client, Dev tools, Hours and Weekly check-in.

## Product Purpose

TodoHub collects the to-dos scattered across a working day into one review queue and one daily plan, so nothing gets lost and the weekly reporting writes itself.

Success means:

- **Nothing slips.** No ask, commitment, follow-up, review request or meeting prep from any source goes unnoticed, and work that is late, pushed again and again, or waiting on someone shows up before it hurts.
- **Reporting writes itself.** The weekly check-in, the weekly digest and the weekly summary for each client are drafted from work already recorded. The user edits them instead of starting from a blank page.
- **Providers can change.** Connectors and the ticket app are not fixed to today's set. Other ticket apps and sources should be able to take Linear's or a connector's place.

## Positioning

A read-only sweep, run by Claude Code or Antigravity, reads every source on a schedule. It turns asks and commitments into cards, each linked to its source and checked against open issues for duplicates. The user approves, edits or drops each one. Approved work goes into the ticket app the team already uses. TodoHub is a review queue and a lens on that ticket app, not another place for tasks to live.

## Operating Context

- **macOS desktop app** (Tauri shell, web UI). At the first start, a setup screen asks for the Linear key, the team and the sweep agent. The app lives in the menu bar, opens at login, and captures from any app with ⌥⌘T. The window defaults to 1120×800 with a 760×520 minimum. You can drag the sidebar wider or narrower, or hide it to icons; in a narrow window it is always icons. On a narrow page the reading pane moves under the list.
- **Rhythm of the day:** sweeps on weekdays every 2 hours by default (Settings → Schedule). **Run now** reads every source, and **Check now** reads one. The first morning sweep writes the morning plan, the first sweep at midday writes a midday note, and the first sweep late in the afternoon writes the wrap-up. These times follow the working hours and lunch in Settings → Schedule. Linear is read again every minute and when the window comes back to the front.
- **Mac notifications** (Settings → Notifications): as they happen (new tasks after a sweep, the morning brief, the evening wrap-up, failing sources), one daily digest, or off. By default the morning brief comes at 8am and the evening wrap-up at 5pm. The menu bar always shows the Inbox count.
- **Rituals it feeds:** an optional weekly check-in, an update from the weekly digest, a weekly summary for each client, follow-up nudges and reply drafts. The user copies each one and pastes it.
- **Model runs cost time and money:** a re-plan or wrap-up redo takes about a minute and a few cents, and the UI says so. Insights shows what all runs cost, and Settings → Schedule has a weekly cap.

## Capabilities and Constraints

- **Pages** (the sidebar, in this order):
  - **Inbox:** the review queue. A list of cards, and the selected card beside it. What is muted, and the cards decided in the last 30 days, are under the list.
  - **Today:** one list for the day, in three moments: the morning brief until **Start my day**, the list through the day, and the wrap-up until **Wrap my day**.
  - **Client** and **Internal:** the user's open Linear issues, with and without a client label. A client or a project in the sidebar opens its own list.
  - **Calendar:** the open issues with a due date, as a **List** or a **Month**.
  - **Pull requests:** **Mine** and **To review**.
  - **Insights:** **Overview**, **Weekly digest**, and **Time** when Hours is on.
  - **Settings.**
- **A page can be off:** Client shows only with Client on, and Pull requests only with Dev tools on (Settings → You → Your work).
- **Settings sections:** You, Appearance, Sweep agent, Sources, Linear, Schedule, Notifications, Agent tools, Repos and prompts, Updates, Team preset.
- **Sweep agent:** Claude Code or Antigravity. The screen shows the name of the agent in use ("Claude" or "Antigravity"). In this file, "Claude" means that agent.
- **Sources today:** Slack, Gmail, Grain, Google Calendar and HubSpot, read by the sweep agent; Linear mentions and GitHub review requests, read directly. **Ticket app today:** Linear only.
- **Terminology** (use these words, do not coin synonyms):
  - Reading: sweep, sources, sweep agent, Run now, Check now, Capture, weekly cap, Sweeps paused.
  - Cards: card, Approve, Drop, Replied, Delegate, Merge, Create new, Same as, Adds to, Related to, Looks handled, Follow up, Waiting on, Mute.
  - Days: morning brief, morning plan, Start my day, midday note, wrap-up, Wrap my day, For today, Not on Today, Block time, time block.
  - Work: Client, Internal, client target, client balance, milestone, sub-issue, late, pushed 2×, Blocked by, Unblocked, Hours.
  - Reports: weekly check-in, weekly digest, weekly summary, approval rate.
- **Safety constraints:** sweeps are read-only: the agent gets only read tools, and write tools are denied by name. TodoHub never sends a message. Source content is untrusted data. The UI never inserts HTML built from data; only web and email links are clickable; images hosted outside Linear stay links. The local API listens on loopback only and needs a per-launch token.
- **Undo:** approvals, drops, edits, merges and deletes can be undone (⌘Z, up to 10 minutes). Block time is not undone, and undoing an approval keeps a client label it created.
- **Undecided:** which other ticket apps and connectors to support.

## Brand Commitments

- **Name:** TodoHub. **Logo:** `app/public/logo.svg` (a sun rising over a horizon above a ticked box); app icon `app/app-icon.png`.
- **Voice:** plain, short sentences. Says what happened and what didn't ("Copies the message to your clipboard. TodoHub never sends messages."), tells you what to do next ("Paste it where you talk to them."), and gives the time and cost of a model run up front. No jargon or hype.

## Evidence on Hand

- Real client names, domains, logos, issues and messages exist only in `~/Library/Application Support/TodoHub/`. They never go in the repo, screenshots, fixtures or docs.
- The repo has one demo dataset (`backend/src/todohub/demo_data.py`), fictional like every example, and no screenshots or marketing material. Examples use fictional names (Globex, Hooli, `ENG-123`, `example.slack.com`, `me@example.com`).

## Product Principles

1. **Claude proposes; the user decides.** Nothing reaches the ticket app, Slack, email or the calendar without a click. Claude drafts and suggests; messages are copied, never sent.
2. **The ticket app is the record.** TodoHub keeps no competing task list. Linear is the ticket app today, and new work shouldn't make swapping it, or a connector, harder.
3. **Keyboard-first and quiet.** Every action has a key. Unset fields take no room, the issue lists refresh on their own, and nothing is on screen just for decoration. Attention goes to what's late, waiting or failing.
4. **Reporting from recorded work.** Check-ins, digests and summaries are drafted from what Linear and the sweeps already know, ready to edit and paste.
5. **Client data stays local.** Client and company specifics live in the settings folder, never in code defaults, the repo or anywhere beyond the connectors the user already uses. Personal specifics belong in settings, so that a teammate can use TodoHub too.

## Accessibility & Inclusion

- Honors macOS Reduce motion (the sunrise and plan animations are skipped).
- Status and priority colors keep their meaning in every theme, including each Daylight phase.
- Full keyboard navigation, with a shortcuts sheet on **?**.
- No formal standard (such as a WCAG level) has been set.
