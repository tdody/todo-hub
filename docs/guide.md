# TodoHub guide

This guide is for people who use TodoHub. It needs no code. The [README](../README.md) is for developers.

To see where your data goes, read [Where your data goes](data-flow.md).

## What TodoHub does

TodoHub reads Slack, Gmail, Grain, Google Calendar, HubSpot, Linear and GitHub for you, a few times each workday. It finds the tasks in them: asks, your promises, meeting action items, deadlines and review requests. Each task waits in the **Inbox** as a card. A card goes to Linear only when you click **Approve**.

## Before you start

You need:

- A Mac with Apple Silicon.
- A Claude account. TodoHub runs Claude Code with it, and the setup installs Claude Code if your Mac does not have it.
- The apps that you want TodoHub to read, connected at [claude.ai/settings/connectors](https://claude.ai/settings/connectors): Slack, Gmail, Grain, Google Calendar and HubSpot. TodoHub reads only the ones you connect.
- A Linear personal API key. Make it in Linear: **Settings → Account → Security & Access → Personal API keys**.
- Optional: `gh`, the GitHub command line, signed in. It adds GitHub review requests and the **Pull requests** tab.

## Install

1. Download the `.dmg` from the [newest release](https://github.com/tdody/todo-hub/releases/latest).
2. Open it, and drag **TodoHub** to **Applications**.
3. Open TodoHub. Apple did not check it, so macOS says that it could not verify TodoHub. Click **Done**, not **Move to Trash**.
4. Open **System Settings → Privacy & Security**, scroll down, and click **Open Anyway** next to TodoHub. Type your Mac password, then click **Open**. You do this one time.

If there is no **Open Anyway** button, or macOS says that TodoHub "is damaged", run this command in Terminal, then open TodoHub again:

```bash
xattr -dr com.apple.quarantine /Applications/TodoHub.app
```

## Set up

1. Open TodoHub. The setup shows one step at a time. Click **Continue** after each step, or **Skip for now** on a step that can wait. To look at TodoHub before you set it up, click **Try with demo data** under the title.
   - **Linear key:** paste your Linear personal API key, then click **Check and save**. TodoHub keeps it in your Mac's Keychain.
   - **Your team:** pick the Linear team where approved tasks go.
   - **Claude Code:** TodoHub checks that it is installed and signed in. **Install Claude Code…** opens Terminal with Anthropic's installer, then the sign-in. **Sign in…** opens only the sign-in.
   - **You:** tick **Client** if you do work for clients, and **Dev tools** if you write code. Say in a few words what you do, and add the Slack groups that include you.
   - **Sources:** untick the apps that you do not use. TodoHub checks that your sweep agent can open the others. If one says **not connected**, connect it in claude.ai, then click **Check again**.
   - **Claude Desktop**, **GitHub CLI**, **Repos** and **Schedule** can wait. The **GitHub CLI** and **Repos** steps show only when Dev tools are on. **Set it up** runs the sweep every 2 hours from 8 am to 4 pm on weekdays.
2. On the last step, click **Open TodoHub**. A tour of 6 short steps shows the parts of the app. Press **→** and **←** to move, and **esc** to end it. To see it again, press **?**, then click **Take the tour**.
3. To capture from your phone, tick the boxes under Slack and Email in **Settings → Sources**: the messages that you save for Later and the emails that you star then become cards. Click **Run now** for a first read. If a teammate sent you a preset, import it in the setup or in **Settings → Team preset**: it sets the team, the schedule and the prompts for you.

After an update, macOS can ask for your Mac password, so that `todohub-backend` can use the Linear key in your Keychain. `todohub-backend` is a part of TodoHub. Type the password and choose **Always Allow**.

### Look at TodoHub with demo data

The demo shows TodoHub on fictional data: cards, issues, pull requests, a plan for the day and half a year of history. It needs no Linear key and no agent. The setup opens it with **Try with demo data**. After the setup, quit TodoHub, then run this in Terminal:

```bash
/Applications/TodoHub.app/Contents/MacOS/todohub-backend cli demo
```

A strip at the top says **Demo data**. Approve, drop and Undo work, and nothing goes to Linear. What needs an agent or another app, such as **Run now**, says that it is not in the demo. **Leave demo** deletes the demo and shows your own data, or the setup if it is not finished.

## A normal day

- **Inbox:** each card shows the task, why it is a task, and a link to its source. The cards of one Grain meeting are together under its title, and **Select all** (**⇧X**) selects them. After a call with people from outside, **Draft recap** on its title (**⇧N**) opens a recap to copy and send. A call with no open tasks has one row, "Send the recap of …".
  - With **Meeting prep cards** on in **Settings → Sources → Calendar**, each meeting with people from outside gets a card the day before. Its brief gives the last call, what you owe, what they owe you, and the renewal date.
  - **Approve** (**a**) makes the Linear issue.
  - **Drop** (**d**) removes the card. Pick a reason, so the next read learns from it.
  - When 2 or more issues look done, a line at the top lists them. Read the list, then click **Close all**.
  - **Undo** (**⌘Z**) reverses the last actions.
- **Today:** your list for the day.
  - The tabs under the title (or **v**), as in Client and Internal, sort each side **By urgency**, **By status**, or **By client or project**. Each row shows its status, and **High** or **Urgent**.
  - The **Waiting** tab lists the work that waits on another person, the oldest first: your issues in the waiting status, the issues that you delegated, and your pull requests that wait on a review. **Copy nudge** (**n**) copies a message for that person. TodoHub does not send it.
  - Add an issue, and your open sub-issues of it come too. Take it off, or move it to the next day, and they go with it. A sub-issue sits under its parent when both are on Today.
  - In the morning, Claude suggests a plan. Tick what you take on, then click **Start my day**.
  - On the first working day of the week, **Week ahead** compares the work due this week with your free time. When it does not fit, it names the issues to move. Click **Set due** to move one. The Calendar page shows the same figures all week.
  - When your Google Calendar has an **Out of office** event for full days, Today suggests the dates. Click **Add days off** to add them in **Settings → Schedule**, or **Not a day off** to refuse them. This needs Claude Code as the sweep agent.
  - During the day, the list shows what is late and due. Claude writes a short note at midday.
  - In the evening, the wrap-up shows what you did and suggests a next step for each open issue. **Wrap my day** moves the rest to the next workday.
  - In the last two weeks of a quarter, **Mission wrap-up** drafts what you delivered for each mission. It shows when **Weekly check-in** is on in Settings, You. You write the other answers, then copy the text.
  - With **Hours** on in **Settings → You**, Wrap my day first asks how you spent the day. Each client has the hours that TodoHub estimates from your Claude Code prompts and the tickets you closed. Change the hours that are wrong, then click **Save and wrap my day**. **Skip** keeps the estimate.
- **Client** and **Internal:** all your open Linear issues. At the end of each list, a folded line holds the ones that you completed this week.
  - Click a client in the sidebar to see only its issues. The header shows the next and the last meeting, the renewal, your open pull requests on its issues and your hours this month. A part with no data is left out.
  - **Blocked by ENG-123** marks an issue that waits for another open issue in Linear. When its last blocker closes, it shows **Unblocked** until you open it. Today shows these marks too.
  - Your sub-issues sit under their parent. Click the count on a parent row, or press **→** and **←**, to show or hide them.
- **Insights → Time** (with **Hours** on): your hours by client for a week or a month. Click a client to see its tickets. Click a day to answer for that day.
- **Reading pane:** click a sub-issue to open it in the same pane. Press **esc**, or click **← parent**, to go back.
- **Run now:** press **r**, then **↵**, to read all your sources now.
- **Find:** press **⌘K** on any page, then type to find an issue, a client, a page or an action. **↑** **↓** and **↵** pick, and **esc** closes.
- **? on a card or an issue** says what it is, and what each of its buttons does.
- **?** in the sidebar, or the **?** key, shows every keyboard shortcut.

TodoHub never sends a message for you. You copy a drafted reply and send it yourself.

## What it costs

Each read is one Claude Code run on your Claude plan. By default, it uses the Sonnet model, with up to 60 steps. Captures, plans, notes, wrap-ups, mission wrap-ups, Block time and session names are runs too. **Insights** shows what all runs cost this week and in the range of weeks you pick, and the cost of each run. The cost is Claude Code's figure at Anthropic's public prices. What you pay depends on your Claude plan. To lower the cost, read less often: change it in **Settings → Schedule**. For a vacation or a public holiday, add **Days off** there: no scheduled read runs on those days, and the first read after them starts where the last one stopped.

To limit the cost, set a **Cap** in **Settings → Schedule**. The week starts on Monday. When this week's runs cost as much as the cap, the reads stop until Monday, and the sidebar says **Sweeps paused**. A capture and the other runs that you start for one item still run.

## When something fails

**Settings → Sources** shows the last result of each source. A failed claude.ai source has **Open claude.ai ↗**, to connect the app again.

If you cannot fix it, click **Report a problem**: in the sources popover (**r**), in **Settings → Updates**, on the setup page, or next to the error. It writes a text with your version, the result of `todohub check`, and the last status and error of each source. Your name, your clients' names, keys and email addresses are taken out. Read the text, then **Copy** it and send it to the person who set you up, or open a [GitHub issue](https://github.com/tdody/todo-hub/issues). TodoHub does not send it. The issues are public: read the errors of your sources first.

When a claude.ai source fails, also send the lines after `--- claude.ai connectors ---` at the end of your newest `sweep-….log`, in `~/Library/Application Support/TodoHub/logs/`. These lines show only how the connectors loaded.

Do not send a whole log. It holds the prompt, with the titles of your Linear issues.
