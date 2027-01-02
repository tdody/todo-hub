# Changelog

What changed in each TodoHub release, newest first. The app's update panel shows the newest section, and anyone can read this file.

## v0.35.1

- **Recap of a call with no open tasks:** it is now a normal row in the Inbox, "Send the recap of …". Before, it was a heading with nothing under it, so the next cards looked like they belonged to the call. Click the row to read the draft. **j** and **k** stop on it too, and after **Copy** or **Dismiss** the next row is selected.
- **Dismiss a recap:** **Dismiss** is now next to **Copy**, under the draft. It also works for a call that still has cards, and the cards stay.

## v0.35.0

- **Days off from your calendar:** when your Google Calendar has an **Out of office** event for full days, Today suggests the dates. Click **Add days off** to add them in **Settings → Schedule**, or **Not a day off** to refuse them. Nothing changes before your click. TodoHub looks 30 days ahead, in the first sweep of each workday. An ordinary event with the title "Vacation" does not count, and this needs Claude Code as your sweep agent.
- **A steady morning page:** the page with **Start my day** no longer jumps up and down when its text is long.

## v0.34.1

- **Even spacing:** the space around and between things now follows one scale in the whole app. The sidebar and the pull request rows are a little tighter, and the buttons are a little narrower.
- **The first of a month:** in Calendar → **Month**, today's date stays on one line, for example "Jan 1". Before, it could break onto two lines.

## v0.34.0

- **Load today's calendar:** when Today does not have your meetings yet, click **Load it now**. Your sweep agent reads only today's calendar, without a new plan. Before, you had to wait for the first sweep of the day or ask for a plan.
- **Click a notification:** a click on the morning brief's or the wrap-up's notification opens **Today**. Both notifications also have an **Open Today** button.
- **Meeting links:** a meeting title on Today opens the event in Google Calendar. Before, the titles had no link. The links come in the next time TodoHub reads the calendar.

## v0.33.1

- **Demo data after the setup:** the Terminal command in the guide now opens the demo with a working backend. Quit TodoHub first. Before, the app said "The backend didn't start".
- **Team preset import:** **Import…** now works each time after you pick a file. Before, it could do nothing and show no error.
- **Team preset has its own section:** it is now the last section in **Settings**, not a part of Linear.
- **No connection:** when TodoHub cannot reach Linear, it says so in plain words and asks you to check your internet connection.

## v0.33.0

- **A start moves the issue to In Progress:** when you start an agent on your issue from its **⋯** menu, TodoHub also moves the issue to In Progress in Linear. **⌘Z** moves it back. An issue that is already started or closed keeps its status, and so does a teammate's issue.
- **Pick the agent for a start in periscope:** the start popover has an **Agent** row, with **Antigravity** and **Claude Code**. It selects the last agent that you picked, or your Sweep agent before a first pick. A pick does not change the Sweep agent. The row is also in **Review** and in **Open in periscope**. It shows when periscope finds both agents on your Mac.
- **Start in Antigravity CLI:** when `agy` is installed and **Settings → Repos and prompts** lists a repo, an issue's **⋯** menu has **Antigravity CLI**. Pick the repo, the branch and the prompt. TodoHub uses or adds the worktree, and starts `agy` there in a terminal.
- **Start in Antigravity Desktop:** when the app is installed, the **⋯** menu has **Antigravity Desktop**. TodoHub copies the chat prompt, in place of what is on your clipboard, and opens the app. Pick the project there, paste the prompt and send it.
- **Loading, not an error:** when TodoHub opens, each page says "Loading…" until its data is ready. Before, a page could show an error such as "Couldn't load Today", and Today kept it for some minutes.
- **Back to the ⋯ menu:** when the start popover closes, the focus goes back to **⋯**, so **↵** opens that menu. Before, **↵** opened the **?** help.
- **The full ⋯ menu:** on a short issue, the pane grows when you open the menu, so **Delete…** at the bottom stays in view.

## v0.32.0

- **Demo data:** look at TodoHub before you set it up. On the setup, click **Try with demo data**. Each name and task in the demo is fictional, and nothing goes to Linear. **Leave demo**, at the top right, brings you back. After the setup, run `todohub demo` in a terminal to open it.
- **What is this?** Each card in the Inbox, and each issue, has a **?** button. It says what the card is, and what each of its buttons does.

## v0.31.0

- **A short tour:** after the setup, six steps show the parts of TodoHub in the order of a normal day. It shows one time. To see it now, press **?**, then click **Take the tour**.

## v0.30.0

- **Setup, complete:** the first-run setup now asks what you do, whether you work for clients or write code, your Slack groups, your sources and your repos. Each of these steps can wait.
- **Connector check:** the **Sources** step asks your sweep agent which sources it can open, before the first sweep. If one says **not connected**, the step says where to connect it.
- **Install Claude Code from the setup:** if your Mac does not have it, **Install Claude Code…** opens Terminal with Anthropic's installer, then the sign-in.
- **The Keychain question:** after an update, macOS can ask for your Mac password, so that `todohub-backend` (a part of TodoHub) can use your Linear key. Type it and choose **Always Allow**. The update panel now says this each time.
- **First open:** the guide shows how to open TodoHub with **Open Anyway** in System Settings, without Terminal.

## v0.29.0

- **Waiting:** a new tab on Today for the work that waits on another person, the oldest first: your issues in the waiting status, the issues that you delegated, and your pull requests that wait on a review. **n** copies a nudge. TodoHub sends nothing.
- **Week ahead:** on the first working day of the week, the morning cover compares the work due this week with your free time. When it does not fit, it names the issues to move, each with **Set due**. The Calendar shows the same figures all week.
- **Meeting briefs:** each meeting prep card says what the last call was about, what you owe, what they owe you, and the renewal date. The briefs of a day are one more small run, with its own cost in **Sweep history**.
- **Draft recap:** after a call with people from outside, the call has a heading in the Inbox. **Draft recap** (**⇧N**) opens a recap to edit and copy.
- **Cards of one meeting together:** the Inbox puts the cards of a Grain call under its title. **Select all** (**⇧X**) ticks them, to approve or drop them in one step.
- **One client:** click a client in the sidebar to see only its issues, with its meetings, call notes, deal, renewal, open pull requests and your hours this month.
- **Capture from your phone:** in **Settings → Sources**, tick a box to get a card for each Slack message that you save for Later, or each email that you star. Both are off by default.
- **Days off:** add your vacation and public holidays in **Settings → Schedule**. On those days there is no scheduled sweep, no plan and no reminder, and your dates skip them. **Run now** still works.
- **Mission wrap-up:** in the last two weeks of a quarter, a button next to **Weekly check-in** drafts what you delivered for each mission. The other answers are yours to write. It shows when the weekly check-in is on.
- **Team preset:** **Settings → Linear → Team preset** exports the settings that a team shares to one file. A teammate imports it in the setup or in Settings, sees each change first, and can undo it.
- **Report a problem:** a text with the versions, the checks and the last errors, to read, edit and copy. Names, keys and email addresses are taken out. Nothing is sent.
- **Learning from missed tasks:** when you capture something that a sweep had read, the next sweeps learn from it. Insights counts these misses for each source.
- **Tasks that someone else took:** the sweep skips a task when another person in the thread took it on.
- **Easier to read:** the smallest text is 11px, and font sizes, corners and weights are the same on every page.

## v0.28.0

- **Command palette:** press **⌘K** on any page to find an open issue, a client, a project, a pull request, an Inbox card, a page or a Settings section. It also runs the actions of the selected issue, and **Run now**, **Re-plan** and **Capture a task**. It searches what the app holds in memory, so it sends no request while you type.
- **Done this week:** Client, Internal and each project page end with a folded line, such as "3 done this week". It holds the issues that you completed since Monday. Open one again with its status menu. The counts still use open issues only.
- **Looks done already:** before the sweep adds a card, it looks for a later message that shows the work is done. If it finds one, the card says so, with a link to the message. You choose **Drop as already done** or **Keep**.
- **New keys:** each key that changes something now has one meaning on every page.
  - Today: **⇧M** moves a task to the next day (was **m**), and **⇧D** sets the due date (was **d**).
  - Client and Internal: **g** opens Display (was **d**).
  - Pull requests: **h** hides one (was **x**).
  - Insights: **,** and **.** step the date range (were **[** and **]**).
- **Copy a draft reply:** press **n** on an Inbox card.
- **Daylight theme:** type a city in Settings → Appearance, such as "Burlington, VT", and TodoHub finds its latitude and longitude. The city list is in the app, from GeoNames (CC BY 4.0).
- **Client and project pickers:** a whole word comes first, so ENG-1 is above ENG-10.

## v0.27.0

- **Close all:** when 2 or more issues look done, a line at the top of the Inbox lists them, and **Close all** closes them in one step. One **Undo** (**⌘Z**) reopens them and puts the cards back. Read the list first: a proposed close can be wrong.
- **Blocked issues:** an issue that waits for another open issue in Linear shows **Blocked by ENG-123** in Client, Internal, Today, the Calendar list and the reading pane. When its last blocker closes, it shows **Unblocked** until you open it.
- **Run now from the keyboard:** press **r**, then **↵**, on any page to sweep all your sources. The action has one name everywhere: **Run now** for all sources, **Check now** for one.
- **Keep your place with the keyboard:** a refresh no longer takes the focus away, and after you decide a card, the next one has it. **↑**, **↓** and **↵** work in open menus, list rows show a clear focus ring, and the theme menu stays open until you pick. An error message now stays until you close it.
- **o opens the issue in Linear** in Client, Internal and Calendar too, not only in Today.
- **No lost tasks after a sweep that stops:** when a sweep ends as an error in the middle of a message, the next sweep reads that message again and adds the tasks that have no card yet.
- **Prompts for the sources you use:** the sweep, plan, note, wrap-up and capture prompts name only the sources that are on, with examples for any kind of work. "Add feature flag" and "Fix the query in the metrics endpoint" now count as code. If you saved your own prompt for a source, Settings can say that the default changed.
- **Clear page states:** when Linear does not answer, each page says why and has **Try again**. An empty Inbox says if no sweep ran yet, if a sweep runs now, or when the next one comes.
- **Linear statuses in Settings:** **Settings → Linear** now has the status of an approved task, of a waiting item and of a done issue, the follow-up days, and the default priority. A team with no Pending status can pick its own.
- **Times as your Mac writes them:** times and numbers follow the region and the 24-hour setting of the Mac, so 4:05 PM can become 16:05.
- **More in Settings, no file to edit:** the Claude Code path, the Periscope URL, the label types, and a switch for the comment that a start adds to the Linear issue. When the usual folders have no Claude Code, TodoHub looks for it on the PATH of your login shell. A failed run has **Show log**.
- **Late dates say "late":** a late date has the word with it in the Calendar's Month view, the reading pane, the Inbox list, the sidebar's milestones and the weekly digest, not only the color red. Green text is a little darker in the light themes, so it is easier to read.
- **Plainer words:** Today says "3 tasks with no time block" in place of "unblocked", and the weekly digest's button says **Copy digest**. The cost notes, the Slack groups warning and the Antigravity hint are written for people who write no code.
- **Morning cover:** a title that the cover cuts shows in full on hover. The plan is asked to pick an issue or its sub-issue, not both.
- **The View menu is gone** from the released app, and **⇧⌘R** with it. If a page does not answer, quit TodoHub and open it again.

## v0.26.0

- **Drop with the keyboard:** **d** in the Inbox opens the **Drop ▾** menu again, and **1**–**6** picks the reason. It opened the task type menu, so the digit changed the type.
- **Snooze is gone:** the **Snooze ▾** menu, the **s** key and the Snoozed list are removed from the Inbox. A card that you snoozed is back in the Inbox.
- **Save as Gmail draft is gone:** a drafted reply or follow-up on an email card now has **Copy** only; paste it in Gmail and send it yourself. TodoHub now has no way to write to Gmail. The `gmail_draft_tool` key in `config.toml` has no effect, and you can delete it.
- **The Dead Man's Snitch ping is gone:** the `snitch_url` key in `config.toml` has no effect, and you can delete it. If you used it, no outside service now tells you when the sweeps stop.
- **Usage counts, on your Mac only:** TodoHub counts how many times you use its pages, actions and keys: a day, a name from a fixed list and a number, with no task text, person or client. Nothing is sent anywhere. To see the last 30 days, run `/Applications/TodoHub.app/Contents/MacOS/todohub-backend cli usage` in Terminal.

## v0.25.0

- **Drafted follow-ups for overdue waiting-ons:** when a Slack or Gmail waiting-on issue is due or overdue and its thread still has no reply, the sweep proposes a follow-up card in the Inbox with a drafted nudge ready to copy, open in Slack, or save as a Gmail draft (addressed to the original recipient even on emails you sent). Approving moves the Linear due date forward by your follow-up window, with full Undo.
- **Weekly stale-issue sweep in Inbox:** once a week (at zero LLM cost), TodoHub flags open Linear issues that have gone quiet, slipped due dates repeatedly, or stayed overdue in Waiting on, with one-click Close, Re-date, Lower priority, or Copy nudge actions and Undo.
- **Weekly check-in opt-in & for any role:** **Weekly check-in** is now off by default under **Settings → You → Your work**, with a Linear **Initiative** picker (or **None** to group by project) replacing the hardcoded initiative. Accomplishment rules adapt to your configured sides (**Client**, **Dev tools**, and **Internal**) so account managers, executives, and engineers alike get relevant weekly drafts.
- **Approval rate by signal in Insights:** **Insights → Approval rate → By source, signal, and why you dropped** now includes a full-range **By signal** table showing approved, dropped, rate, and top drop reason (with full breakdown on hover) for every sweep signal, ordered noisiest-first.
- **Capture box shorthand:** type `!1`–`!4` (or `!urgent`/`!high`/`!med`/`!low`), `#client` (matching your Linear client labels), and `today`, `tomorrow`, a weekday (`mon`–`sun`), or `YYYY-MM-DD` directly in the Capture box to set priority, client, and due date at zero LLM cost.
- **New client label from the dropdown:** Inbox cards and issue client menus now include **New client label…** to create a client label in Linear right from the picker (and Undo handles newly created labels safely).
- **Optional note on Drop → Other:** dropping a card as **Other** lets you add an optional one-line note that feeds back into future sweeps.
- **Client logos without web lookup by default:** **Settings → Appearance → Client logos** is now off by default, using only icons already cached on your Mac until you opt in to web lookups.

## v0.24.0

- **Working hours and lunch in Settings → Schedule:** set your workday start and end (default 8:30 AM–6:00 PM) and lunch length and start (default 1 h at 12:00 PM, or No lunch). Your morning plan, midday note, wrap-up, dusk view, weekday reminder notifications, Today's free time, and **Block time** defaults all follow these hours, and the schedule grid now marks the midday note sweep alongside the morning plan and wrap-up.
- **Fit Today to free calendar time & Block free slots:** Today's daytime band shows the free time left before the end of your workday (without double-subtracting meetings that overlap lunch), and both the morning cover and daytime queue warn when estimated tasks exceed remaining free time. **Block time ▾** defaults to the next free gap long enough for the chosen duration (respecting meetings, lunch, working hours, and existing focus blocks), and **Block free slots…** lets you preview, adjust, re-pack, and place several unblocked Today tasks into free calendar slots at once (nothing is created until you click). Linear issue estimates are now passed to the morning planner too.
- **Notification settings:** **Settings → Notifications** lets you choose **As they happen** (with separate toggles for **New tasks after a sweep**, **Morning brief**, **Evening wrap-up**, and **Failing sources**), **One daily digest** at a chosen hour, or **Off**. The menu bar always shows your Inbox count.
- **HubSpot deals, renewals, and tasks:** sweeps now surface HubSpot deals and renewals closing in the next 30 days (including stage changes and closes on watched deals) and HubSpot tasks you own, alongside tickets and notes.
- **Insights → Time:** refresh errors now stay visible in a warning banner even when cached rows are already shown.

## v0.23.0

- **Time in Insights:** with **Hours** on, Insights has a **Time** tab: your hours by client for a week or a month, with tiles, the tickets and folders of each client, and what you confirmed in Wrap my day. **Belongs to…** gives the prompts of a folder, or of every folder around it, to a client. Click a day of the week to answer for that day. **Copy for the report** copies one line for each client.
- **Hours by client, in Wrap my day:** turn on **Hours** in **Settings → You → Your work**, and Wrap my day asks how you spent the day before the sunset. Each client has the hours that TodoHub estimates from the prompts you typed in Claude Code and the tickets you closed. Change the hours that are wrong, or skip. TodoHub reads Claude Code's session files on your Mac for this; only matched Linear issue IDs are looked up in Linear, and prompt text stays on the Mac.
- **Insights by side, with a date range:** Overview has a filter, **All · Client · Internal** (keys **1 2 3**), and a range menu: the last 4, 8 or 13 weeks, this quarter or last quarter, with arrows (**[** and **]**) to go earlier and later. The tiles count the range: issues closed and opened (each against the same number of weeks before), open issues pushed 2+ times, and the cost of the range with this week against your cap. 
- **By client in Insights:** a new table with a row for each client, and Internal: issues closed and opened in the range, and your open, late and pushed issues now. Under Internal, a row for each of its projects. Click a row to open that client or project. It replaces the folded table under Slipped due dates.
- **Lines by repository in Insights:** the Pull requests panel has a second chart: the lines your merged pull requests added (greens) and deleted (reds) each week, a shade for each repository. It replaces the Lines merged tile.
- **More in Insights:** a new **On time** panel (the share of the issues closed with a due date that met it), a **Days to close** view in Issues (the median days from creation to completion), an **Oldest** column in By client, the cost for each approved card in the Cost tile, and the time to merge in the Pull requests sentence.
- **Insights with the keyboard:** Tab goes to the last week of a chart, the arrows go to the other weeks, and Enter opens the week's digest. The range arrows are faster: a week of pull requests that is over is read from GitHub once.
- **Insights charts:** each sentence compares the range with the weeks before it, the week that is not over is drawn dashed ("So far"), and a click on a week opens its Weekly digest. The digest now goes back 26 weeks, and its sweep count is right for weeks older than the latest 200 runs.
- **Display options in Client, Internal and projects:** a **Display** button (**d**) on each list sets the grouping (status, priority, client, project, milestone or due date), a sub-grouping, the order and its direction, and the properties that a row shows. It also has **Show backlog**, **Sub-issues** (Nested, Flat, Hide), **Show empty groups** and **Compact rows**. The app remembers the choices for each list on this Mac. **Save as default** and **Reset** are in the popover.
- **Start in periscope uses your Sweep agent:** **Start** asks periscope to start the agent of **Settings → Sweep agent** (Claude Code or Antigravity), not always Claude Code. An Antigravity start records its Antigravity session on the issue; **Resume** offers only Claude sessions. A periscope that does not know the agent starts Claude Code, and a toast says so.

## v0.22.1

- **Antigravity remote MCP servers work out of the box:** Slack, Grain, and HubSpot MCP servers configured in Antigravity (`agy mcp` / `~/.gemini/config/mcp_config.json`) no longer require listing tools in `config.toml`. TodoHub reads Antigravity's cached MCP tool schemas (`~/.gemini/antigravity-cli/mcp/`) to allow read-only tools and explicitly deny write tools, and falls back to its built-in read-only allowlists before the first run.
- **Settings → Sources:** stopped repeating the same error message twice when a source's last sweep error matches its current setup notice.

## v0.22.0

- **Pick your sweep agent (Claude Code or Antigravity):** **Settings → Sweep agent** lets you switch sweeps, daily plans, midday notes, wrap-ups, link capture, Block time, Gmail drafts and session naming between **Claude Code** and **Antigravity (`agy`)**.
  - Antigravity runs read-only during sweeps using its native `gmail` and `gcalendar` plugins alongside read-only Antigravity MCP servers in `~/.gemini/config/mcp_config.json`.
  - The card shows live install/sign-in status, how many enabled sources are ready for each agent, a grouped **Model** picker (with **Recommended** Balanced / Fast / Deep options when using Antigravity), and one-click **Sign in…** (opening Terminal with `agy login` or `claude auth login`) or **Switch back** recovery when an agent isn't ready.
  - First-run Setup also lets you choose between Claude Code and Antigravity, and **Settings → Sources → Prompt** warns when a custom prompt was saved for the other agent.
- **Unified reading pane & quieter Inbox:**
  - Client, Internal and Calendar reading panes now match Today: **Mark done** (`⌘↵`) works in all of them, **Open in Linear** (`o`) sits in the header, set due dates stay plain text until hovered or focused, and inline title/description edits support keyboard activation with a `Saving…` indicator.
  - Active Inbox cards keep empty optional fields out of the way (with a **+ More fields** toggle) and tuck **Replied** and **Delegate…** under **⋯** so every decision row stays focused.
- **Polish across Today, Calendar, Pull requests, Insights and keyboard navigation:**
  - **Today** hides the **Sort by** tabs on full-bleed Morning and Night covers, adds a **Morning brief** pill on the daytime band to revisit your morning moons after **Start my day**, and recovers cleanly with **Try again** if Linear can't be reached.
  - **Calendar** lets you click weekend days with due issues to inspect them, adds a **← Back to day** link inside Month popovers, and lets you browse two weeks earlier.
  - **Pull requests** keeps titles readable on narrow `760px` windows (hiding **Comments** at `≤780px` and showing Client / project inline below `1120px`), makes selected-row **Review** and **Hide** buttons reachable by keyboard, and adds **Try again** on GitHub errors.
  - **Insights** marks **Cost this week** with a **History ↗** cue, wraps wide tables cleanly, and explains `–` cost rows for Antigravity runs.
  - **Shortcuts (`?`)** are now grouped into a two-column sheet with the current view first; modals trap keyboard focus; page tabs support `←`/`→`; and contrast, `760×520` minimum-window layouts, and macOS Reduce motion have been tightened across Light, Dark and all Daylight phases.

## v0.21.3

- **Replies in your Slack threads:** the sweep now reads the replies in channel threads that you started or joined, also when a reply does not @-mention you. This includes shared channels with clients. A Slack prompt of your own in **Settings → Sources → Prompt** does not get this change.

## v0.21.2

- **A source that cannot be read says why:** before each sweep, TodoHub checks which claude.ai connectors Claude Code loads. A source whose connector did not load fails with what to do: log in to Claude Code with the claude.ai account where the connector is connected, reconnect the connector in claude.ai, or update TodoHub when the connector's tools changed names. The sweep skips that source and reads the others. When Claude Code stops before it reads anything, each source shows its error, and a Claude Code that is too old says to run `claude update`. `todohub set-linear-key` now saves a key before a team is set, and lists the teams to pick from.
- **Start from Mine with no worktree on the branch:** **Start** no longer asks you to check out the branch first. TodoHub gets the pull request's branch from GitHub, and periscope makes the worktree on it, so Claude has the latest commits.

## v0.21.1

- **Today's sort uses tabs, as Client and Internal do:** **By urgency**, **By status** and **By client or project** sit under the title, in place of the Sort buttons at the top right, and **v** steps through them. A keyboard user on a page tab, in Today, Client or Internal, keeps the focus when the page refreshes.

## v0.21.0

- **Sub-issues, easier to reach:**
  - **In the reading pane,** the sub-issues show as a tree, two levels deep. Click a sub-issue, or press ↵ on it, to read and edit it in the same pane, a teammate's too. **esc** or **← parent** goes back. The list keeps the parent selected.
  - **In Client and Internal,** your open sub-issues sit under their parent at every level, so a sub-issue of a sub-issue now shows. A parent row has a count of the rows under it: click it, or press → and ←, to show or hide them. TodoHub remembers the hidden rows on this Mac.
  - **On Today,** an issue you add brings your open sub-issues with it, and they go with it when it comes off Today or moves to the next day. **For today** on an Inbox card brings the subtasks it adds. A sub-issue sits under its parent, and the parent moves up to where its most urgent sub-issue would be.
- **Today shows each row's status, and High or Urgent.** **Sort**, at the top right, orders each side by urgency (as before), by status, or by client or project. TodoHub remembers your choice on this Mac.
- **Set up in the app, with no Terminal:** when TodoHub has no working Linear key or no team, it opens on a setup screen, one step at a time. Paste a Linear API key (TodoHub checks it with Linear and keeps it in the Keychain), pick your team, and check that Claude Code is installed and signed in: **Sign in…** opens Terminal with `claude auth login`. Claude Desktop, the GitHub CLI (with Dev tools on) and the schedule can wait. **Ready** lists every step, and **Open TodoHub** starts the app. If your key and team already work, TodoHub opens as before.

## v0.20.0

- **Milestones from Linear:** a project with milestones has **By milestone** and **By status** tabs. By milestone shows each milestone in Linear's order, with its target date, your issues and Linear's progress, and marks the next one. In the sidebar, each project shows its next milestone and its date. The reading pane and the Inbox cards have a **Milestone** field, and the sweep suggests a milestone for a card with a project. The morning plan also looks at the issues in each project's next milestone and in late milestones, after the issues that are due, urgent or in progress.
- **Other teams is hidden** in **Settings → Linear** while its list is empty, because most people cannot make a private team in Linear. A team that you already added stays, and so do the Team field on cards and the sweep's recommendation. To show the list, put a team key in `settings.json`: `"linear": {"other_team_keys": ["OPS"]}`.
- **Team rule:** with other teams, **Settings → Linear** has a **Team rule** under **Other teams**. It says when the sweep and the capture box recommend one of your other teams for a card. The default rule sends a task that must not show in your team to the team that the fewest people see. Edit it to name your teams, for example "Hiring and pay go to Leadership. Personal matters go to my own team." Your rule replaces the default, and it shows "default changed" when a later release changes the default.
- **A guide and a data-flow page:** the shortcuts sheet (**?**) links to a **Guide** for setup and daily use, and to **Where your data goes**: what TodoHub reads from each source, what stays on your Mac, and what goes to Linear and to other services. The shortcuts list now scrolls inside the sheet, so its last rows stay in view on a short window.
- **Weekly cost cap:** **Settings → Schedule** has a **Cap**. When this week's runs (from Monday) cost that much, scheduled sweeps and **Run now** pause until Monday, and the sidebar says **Sweeps paused**. A capture, a reply draft, Block time and a re-plan still run. No cap is the default. Gmail drafts, Block time and session names now count their cost, so the **Cost this week** tile in **Insights** and the sweep history show every run, each with its own name.
- **Find a client or a project by typing:** the **Client** and **Project** fields in the reading pane and on Inbox cards open a menu with a filter box. Type any part of a name and press Enter. Names that start with your text come first, and the groups stay (Open work, Own project, Client projects). **⇧L** opens the client menu and **⇧P** the project menu. In the menu, ↑↓ move, Esc closes, and 1–9 pick from the top while the box is empty. **New project…** starts with the name that you typed.

## v0.19.0

- **A team for each card:** **Settings → Linear** has an **Other teams** list in place of the one Private team. It holds the teams that a card can also go to, such as a private team that you share with a few people and a private team of your own. Each row shows who sees the team. Your Private team of v0.18 is the first team in the list.
  - **Team** on an Inbox card replaces the **Private** box. It shows when the list has a team.
  - **The sweep recommends a team** from who may see the task. A task that names a person's review, or a decision that is not announced, comes with a private team selected. When Claude is not sure, it picks the more private team. You can change the team.
  - A card for another team has a **Team** box above the fields: who sees the issue there, a switch between your teams (a dot marks Claude's pick), and Claude's reason. The button names the team ("Approve in Leadership"), and the card's row in the list has a chip with the team.
  - An issue in another team has no project. In a private team other than yours, it also has no excerpt and no new client label, as a Private approve had. A client label goes on an issue in another team only when your client labels belong to the whole workspace.
  - Bulk **Approve** uses the team that each card shows, and its bar says how many issues go to each team ("3 to Engineering · 1 to Leadership").
  - A card that Claude recommended for a team that you removed from the list says so, and bulk **Approve** leaves it out.
  - A link in the capture box gets a team recommendation too.
- **Close a card without an issue of your own:**
  - **Replied** (the button, or ⇧R): you answered the message. TodoHub approves the card with no Linear issue, and the card counts as kept. For a week, the sweep reads the Slack or Gmail thread that you answered, and a new ask there becomes a card. ⌘Z undoes it.
  - **Delegate…** (on a task card): pick a teammate. TodoHub makes the issue in the card's team, assigned to them, with you as a subscriber, so Linear tells you about each change. For a private team, the list holds only its members. The issue is not on your lists.
  - **Drop → Delegated** (6): you handed the task to someone outside TodoHub. The sweep reads it as a real task, and it never counts toward a mute suggestion.
  - **Recently decided** shows "Replied" and "Delegated to" with the teammate's name. A Replied card has **Restore**.
- **Your work has sides:** **Settings → You → Your work** has two boxes. An account manager can turn off the developer tools, and a developer can turn off the client side.
  - **Client:** the Client tab, the clients in the sidebar, the client balance and meeting prep. Off, every issue shows in Internal, and the plan, the wrap-up, the digest and Insights leave out the balance.
  - **Client target** (with Client on): No target, or 25% to 75% of what you close. With No target, nothing says that a side fell behind.
  - **Dev tools:** Pull requests, GitHub review cards, and Start in periscope, Claude Code and Cursor. Off, TodoHub does not run `gh`, and the pull request lines and panels are hidden.
  - **"Dev" is now "Internal"** in the app.
- **Fewer cards for work that is tracked somewhere else:**
  - **Review cards:** a new install has GitHub review cards off, because the Pull requests tab lists those reviews. Your install keeps them until you remove GitHub in **Settings → Sources**.
  - **Meeting prep cards:** a new box in **Settings → Sources → Calendar**. A new install has it off, and your install keeps it on. Off, the sweep still reads the agenda for the morning brief and the wrap-up.
  - **Slack groups:** an ask to a group is no task when the thread shows that it is resolved.
  - **Linear mentions:** only a mention on one of your own open issues becomes a proposed update, because Linear already tracks the others. The default Linear prompt changes with this, so a Linear prompt of your own now shows "default changed".
  - **Card limit:** a sweep adds at most 15 new cards (`max_cards` in config.toml). The sources that it did not finish say "Stopped at the card limit", and the next sweep reads them again, so no task is lost.
- **Client and project labels:** in the reading pane, the client and project dropdowns now have a "Client" or "Project" label before them, and both always show. Before, the client's own project stayed hidden until you pointed at the row, so the same name appeared twice with no label.
- **The morning plan always comes:** when a sweep ends before it saves the plan, the plan now runs on its own right after it. The midday note and the wrap-up do the same.

## v0.18.0

- **Settings → Linear:** a new card for where **Approve** puts a task, and what the issue shows.
  - **Team:** the team that gets your new issues, assigned to you. Its statuses, projects and client labels come with it. This choice wins over `team_key` in config.toml.
  - **Private team:** each Inbox card then gets a **Private** box. A warning shows when that team is not private in Linear, because its members see the issues.
  - **Quote the excerpt** (on by default): the excerpt is the message text on the card. Untick it, and a new issue, a close comment and a merge comment only link to the message, email or meeting.
  - **A task with no date:** due the day you approve it (as before), or no due date. The card's date field follows this choice.
- **Private tasks:** tick **Private** on a card, and the issue goes to your private team, with no excerpt, no new client label and no project. A client label that the card already has stays, unless its label group belongs to your team only (a message then says so). Use it for personal or confidential tasks that must stay off the shared team board.
- **No client label without a click:** bulk **Approve** now leaves out cards that would create a client label, as it does for linked cards. On one card, the button still says **Approve, add label**.
- **Issues in another team:** a status change, **Mark done** and a sub-issue tick now use the status of the issue's own team, with the same name or else the same kind. Sub-issues in another team now have a box to mark them done.
- **A team with no Todo or Pending status:** **Approve** now uses the team's first not-started status, and a message says so. Before, it stopped with an error.

## v0.17.0

- **Updates keep your window:** after **Update and restart**, TodoHub opens on the tab that you had open, with the window at the same size and position. The window also keeps its size and position when you quit TodoHub and open it again. The update to v0.17.0 itself still opens on Inbox at the default size, because it runs the old code. The updates after it keep the window and the tab.
- **The client's own project follows the client:** in the reading pane, an issue can be in its client's own project (the project with the client's name). There, the project dropdown stays hidden until you point at the row or move to it with Tab. When you change the client, the project changes to the new client's own project too, or to no project. The toast names both changes, and ⌘Z undoes both.
- **Client and project dropdowns:** the clients with open work come first, in the sidebar's order, then the other clients, then **Dev / internal** at the end. The project list starts with the client's own project, then the projects with open work. A client issue no longer lists the own projects of other clients. A letter key on a closed dropdown no longer changes its value, so a page key such as **j** cannot change an issue's client by mistake. Point at a dropdown to read a long name.

## v0.16.0

- **Slack groups:** **Settings → You** has a new field, **Slack groups**: the Slack user groups that include you, such as `@data-team, @analytics`. The sweep then also reads the messages that @-mention those groups. An ask to a group becomes a task for you, unless someone else in the thread took it on. A Slack prompt of your own can use the new placeholder `{slack_groups}`, and **Settings → You** tells you when it does not.
- **Prompts for the whole team:** the prompts no longer say "he", "his" or "him". They use your name from **Settings → You** (the name on your Linear account), so TodoHub fits anyone. All six source defaults change with this. So a source with your own prompt now shows "default changed": open its **Prompt** and click **Show the new default** to compare.

## v0.15.0

- **Your own sweep prompt for each source:** in **Settings → Sources**, a **Prompt** link (on hover) in each source row opens what the sweep tells Claude about that source. Change it to fit how you work: for example, add the Slack group handles that you belong to, or send one kind of task to a private project. Your text replaces the default. GitHub has no prompt, because Claude does not read it.
  - **Edit** shows the full text with its placeholders, such as `{first_name}` and `{since}`, each with its value now. Click a placeholder to put it at the cursor. **What Claude gets now** shows the text with the values filled in.
  - **Save** or **⌘↵** keeps your text, and the row then says "custom prompt". **Reset to default** goes back to the default.
  - A warning shows when your text drops a placeholder of the default, such as `{since}`. The Linear mentions always come after your Linear prompt.
  - Esc keeps what you typed for the next time you open the prompt. **Cancel** drops it.
  - When a release changes a default that you replaced, the row also says "default changed", and the prompt has **Show the new default**. Save again to remove the note.
- **Rules for every source:** **Every source**, under the list, holds rules that Claude reads after the prompts of all sources, for example "Anything about the board goes in the Exec project". It is empty at first: **Add rules** opens it.
- **Dialogs:** when a dialog closes, the focus goes back to the button that opened it.

## v0.14.0

- **Where you stopped yesterday:** the morning cover now shows the work left open on your last working day. Each issue from that day's Today list that is still open stands on the horizon as a moon, left to right in the order you last worked on it. A moon's phase is its status: new until work starts, half in progress, nearly full in review. Over the last moon, a small note says **You stopped here** with the time, then Claude's next step for it.
  - Point at a moon to see its status, when you last touched it and the next step. A moon and its row on the checklist light together. Click a moon to go to its row, or to open the issue in Linear when it is not on the checklist.
  - "Last touched" counts only your own changes and comments in Linear, before today. A change of the due date alone does not count: that is planning.
  - At **Start my day**, the sun rises behind the last moon, and the moons that you checked fill with light.
  - In a short window, where the horizon is below the fold, the brief gets a line instead: "Stopped at 6:31 PM on ENG-123. Next: …".
  - When Linear cannot be read, the cover shows no moons and tries again after 5 minutes.
- **Wrap my day:** Claude's wrap-up now writes a next step for each issue that it carries or moves to the next working day. The next morning's cover shows it.

## v0.13.0

- **Calendar:** a new page in the sidebar (⌘5) shows your open issues that have a due date, Client and Dev together, for the next three working weeks. The **List / Month** switch (or **v**) picks the view, and the app remembers it.
  - **List:** a strip of days, with a dot for each issue and the late ones first. Under the strip, the issues are grouped by due day, beside the reading pane.
  - **Month:** the late issues in a tray, and three weeks on a grid. Click an issue to read it in a popover.
  - **Move a due date:** drag the issue onto a day. Or select it and press **]** or **[** to move it one working day, or **}** or **{** to move it one week. The pane also has quick dates. The date changes in Linear at once, and the toast has **Undo** (**⌘Z**).
- **New shortcuts:** Calendar takes ⌘5, so Pull requests is now ⌘6, Insights is ⌘7 and Settings is ⌘8.
- **Due date toast:** when you change a due date on any page, the toast now also gives the old date: "ENG-123 due Wed, Dec 9 · was Fri, Dec 4".
- **Hide in Mine:** the **×** (or **x**) now also hides a pull request in **Pull requests → Mine**, as in To review. Under the list, "N hidden" now has a **Show** link, as the Inbox's snoozed list does.

## v0.12.0

- **Due today by default:** a task card in the Inbox with no due date now shows today. **Approve**, and bulk approve, make the issue due on the day you approve it. To change that, clear the date or pick another one first. A date from the source stays, a waiting card keeps its follow-up date, and a merge never moves an issue's due date to today.
- **For today:** task and waiting cards have a **For today** box. Tick it, and **Approve** also puts the new issue on today's **Today** list. With **Merge**, the issue that you merge into goes on Today. On the morning cover, the issue starts checked. **⌘Z** takes it off Today again. When Today already has 30 issues, the issue stays off it, and a message says so.
- **Steps, not sub-issues:** when a task has parts of one deliverable, the sweep now puts them on the card as steps. **Approve** writes them in the new issue's description as a checklist under "Steps", and **Merge** puts them in its comment. Only a part with its own deliverable or its own due date becomes a sub-issue. Parts that an open issue already covers go in one card for that issue, with **Merge** advised. A meeting-prep card no longer makes a sub-issue for each item. You can edit, remove and add steps on the card.
- **Hide a pull request:** an **×** at the end of a **To review** row, or the **x** key, hides that pull request. TodoHub does not show it again, and the sweep adds no Inbox card for it. Nothing changes on GitHub. The toast has **Undo**. **N hidden** under the list shows the hidden pull requests, each with **Restore**. A new review request does not bring a hidden pull request back.
- **Show an issue from its pull request:** in **Pull requests → Mine**, an opened pull request has a **Show ENG-123** button under its Linear row, when the issue is one of yours. It opens Client or Dev with the issue selected. This button and the digest's **Show** buttons now pulse the row once, and then the row looks selected. In a narrow window, they scroll to the reading pane.
- **Start prompts keep the status current:** the default code prompt (periscope, Claude Code and Cursor) now tells the agent to set the issue to In Progress when it starts to change code, and to In Review when its pull request is ready for review. The default chat prompt (Claude Desktop) sets In Progress when the work starts. Neither one closes the issue. A prompt that you saved in **Settings** keeps your text: click **Reset to default** to get the new one.

## v0.11.0

- **Wrap my day, under the night sky:** **Wrap my day** now opens a night cover. The sun sets, then "Good evening." shows the day's numbers, the issues that move to the next working day, and **Good night**. This week's constellations fill the sky around the text: one for each client, project or repo, with a star for each issue that you closed and each pull request that you merged. Today's stars come out in the order of the day, and this week's earlier stars are faint. Issues with no project make the Milky Way. Hover a star to see what it was. **Good night** (↵ or Esc) goes back to the wrapped dusk with Claude's wrap-up, and **⌘Z** still undoes the wrap.
- **The sweep looks for your tasks:** each Claude run now looks for tasks for the person the Linear key belongs to, by the name on that Linear account. **Settings** opens with a new section, **You**, that shows this name. Under **About you**, write what you do in a few words: each run reads it after your name. Until Linear has answered once on a Mac, the prompts say "the user".
- **Linear down in the evening:** when TodoHub cannot read Linear, the wrap-up's headline says "Couldn't read today's closed issues from Linear." Before, it said "0 of N planned done". The line under it gives the reason, also before you wrap the day.
- **Message copied:** when you copy a message for an issue on **Today**, the row shows "Message copied" for the rest of the day, also after a restart.
- **Inbox:** the list keeps its place when you click a task or come back to the window. Before, it jumped to the top. The "N selected" bar no longer covers the reading pane. Shift-click ticks every task between two clicks. A task that Claude links to an open issue now has its **Drop** menu too.

## v0.10.0

- **Wrap my day:** the evening wrap-up on **Today** has a **Wrap my day** button, or press **w**. One click puts each open issue that has no step yet on the next working day's Today list. Due dates in Linear do not change. Then the sun sets, and a line under the score shows the issues that you closed and opened today and the pull requests that you reviewed and merged. **⌘Z** puts the issues back. A number that TodoHub cannot read shows "–", and a line under it says why. When macOS's Reduce motion is on, the night comes at once.
- **Move to on the wrap-up:** after **⌘Z**, the row shows at once that it is back on today's list. Before, it could still show "Moved to" for up to 5 minutes.
- The **↵** hint on the morning cover's **Start my day** button is now dark, so you can read it.

## v0.9.3

- **Safety with `restricted = false`:** each Claude run first makes a start-up check, which takes a few seconds and asks the model nothing. The run then also denies every MCP tool that it sees and does not allow. So the tools of a connector that TodoHub does not know are denied too. With `restricted` on, which is the default, nothing changes.

## v0.9.2

- **Block time and Save as Gmail draft:** when `restricted` is on, which is the default, these two features now get your calendar and Gmail. Before, Claude did not get the connectors in these runs, so it could not create the event or the draft. Each run can still call only its own tool.

## v0.9.1

- **Slack canvas links:** when you capture a Slack canvas link, for example huddle notes, you get real tasks. Claude reads the canvas and adds tasks from its action items. Before, Claude could not read a canvas, so the capture added a task with no details. Claude also does not try to read whole Slack files any more, so the run history does not show "Tools denied" for them.
- **GitHub without gh:** when the `gh` command is not installed, the GitHub source shows "Off: gh is not installed", and the sweep does not fail. The sources popover and Settings show an "Off" source with a grey hollow dot and a grey note, and it does not count as an error. A `gh` that is not signed in still shows an error.
- **Email cards with no Gmail account set:** when `gmail_account` in `config.toml` is empty, the sweep now adds email cards. Before, each one failed with "source_url is required for email." The card's link opens the first Google account that is signed in to your browser. With 2 accounts signed in, set `gmail_account`, so that the link opens the correct one.
- **Your time zone:** TodoHub now uses the Mac's time zone. Before, it always used New York time. The morning plan, the midday note, the wrap-up, **Today**, **Block time** and the **Insights** weeks follow your time zone, and the Insights help texts no longer say "ET". When the Mac changes time zone, TodoHub follows it with no restart.

## v0.9.0

- **Approved this morning:** the morning cover on **Today** has a new group, between **Claude suggests** and **Already on Today**. It lists the issues from the cards that you approved today and that Claude did not pick, with each card's reason and the issue's due date. A row starts checked when its due date is today or earlier, so **Start my day** puts it on Today. A later date or no date starts unchecked. You do not need **Re-plan** for issues that you approve after the 8 AM plan, but Claude's plan does not rank them.
- **Recently decided** in the Inbox counts a new approval at once.

## v0.8.1

- **Client projects in the sidebar:** when a client has a Linear project with the same name as its client label, the client shows only under **Clients**. Before, it also showed under **Projects**. A project that also holds Dev issues or other clients' issues still shows under Projects.

## v0.8.0

- **Start in Cursor:** when Cursor is installed and **Settings → Repos and prompts** lists a repo, an issue's ⋯ menu has **Cursor**. Its popover has the repo, the branch and the code prompt. **Open in Cursor** uses or adds the worktree for the branch, opens it in Cursor's Agent window, and puts the prompt in a new chat. Cursor asks you to confirm the prompt: select **Create Chat**. TodoHub also copies the prompt, as a backup. Start in Cursor adds no comment to the Linear issue.
- **Settings → Agent tools:** this new section lists Claude Code, Claude Desktop, Cursor and periscope. A tool that is on has a green check, where you start it, and the prompts it uses. A tool that is off has a grey circle and the reason, for example "Not installed."
- **Settings → Repos and prompts:** this section replaces **Start Claude**, with the same repos and prompts. Each hint says when an agent gets the prompt.
- **The ⋯ menu:** the start items are under one heading, **Start an agent in**, from A to Z: Claude Code, Claude Desktop, Cursor and periscope. **p** still starts periscope. When a start popover closes, the focus goes back to ⋯.
- **A note gets a project:** a note that you add with **+** gets the open project whose name it contains, for example "Todo-hub: show the sprint" gets **TodoHub**. When two names match, the longer one wins. A captured Slack, Gmail or Grain link now gets a project too.
- **New project…:** the project picker on Inbox cards and in the reading pane ends with **New project…**. Type a name, then **Create** adds the project to your team in Linear at once and picks it. Everyone on the team sees it, and Undo does not remove it. A name that an open project already has picks that project.
- **Reply drafts in your style:** before the sweep drafts its first Slack or email reply, it reads your 10 latest Slack messages and your 5 latest sent emails, and matches their tone and length. They are only examples: the reply takes no facts or links from them. A sweep with no ask reads nothing more.
- **Sidebar lists scroll:** the client and project lists scroll in one area, so the update line and the sources line stay at the bottom of the window. Rows fade out at the top and bottom edges. The lists keep their place when the sidebar redraws.

## v0.7.0

- **Open in periscope:** in **Pull requests → Mine**, an opened row has **Open in periscope** (**p** for the selected row) when periscope is on. When a Claude in periscope is on the pull request's branch, the button selects that Claude and brings periscope to the front. That row also shows a **Claude** chip after its Linear issue, when the line has room.
- **Start from Mine:** with no Claude on the branch, **Open in periscope** opens the start popover. **Start** starts Claude on the pull request's own branch, in the worktree that is already on it, with the code prompt. With no worktree on the branch, Start is off: check out the branch first, so that Claude gets its latest commits. A start from Mine adds no comment to the Linear issue.
- **Links in descriptions and comments:** a link that Linear saves in angle brackets works now. Before, it showed as plain text. A link whose text is an address opens one page, not two. Links are underlined, so you can tell them from the text around them.

## v0.6.0

- **Reviewed:** **Pull requests → To review** has a new view, **Reviewed**, between **Waiting 3+ days** and **Asked again** (now key **4**). It lists the open pull requests of others that you reviewed and that do not ask for your review now, the newest review first. A comment counts as a review. The counts of To review and the sidebar leave them out.
- **Asked again:** it now shows a pull request that asks you directly for another review. Before, it left these out.
- **Issues in Insights:** **Overview** has a new **Issues** panel, with two bars a week. The right bar is the issues you closed. A toggle sets the left bar: **Opened**, the issues created that week, or **Still open**, the issues open when the week ended. The app remembers the toggle.
- **Pull requests in Insights:** each week has two bars, **Reviewed** and **Merged**. Before, Reviewed was text under the week.
- **Looks handled:** an Inbox card also gets this note when you set its Linear issue to Duplicate. Before, only a closed or canceled issue counted.

## v0.5.0

- **Review a pull request:** in **Pull requests → To review**, each row has **Review** (**p** for the selected row). Pick periscope or Claude Code, a repo and a prompt, then click **Start**. Claude starts on the pull request's code, with the review prompt from **Settings → Start Claude**. The repo list has only the repos whose origin is the pull request's repo.
- **In Claude Code:** TodoHub checks the pull request out in `<repo>-worktrees/pr-<N>`. If that worktree exists, TodoHub brings it up to the latest commit. Your local changes stay, and a toast says when the worktree stays behind.
- **The prompt:** it names the pull request and the Linear issue that its row shows. For a pull request with no Linear issue, the prompt leaves out each sentence about the issue. In periscope, such a review needs a periscope from 2026-11-25 or later.
- **No comment:** a review adds no comment to the Linear issue, because the issue can be the author's. Start in periscope and Start in Claude Code on an issue still add one.
- **Pull requests tab:** a refresh keeps the place where you scrolled.
- **An issue with two approved cards:** it shows the type of the latest approval. Before, the type was not always the latest one.

## v0.4.0

- **Start in Claude Code:** an issue's ⋯ menu has **Start in Claude Code**, after Start in periscope. Pick a repo, a branch and a prompt, then click **Start**. TodoHub uses or adds a worktree for the issue's branch in `<repo>-worktrees/<branch>`. Then your app for `.command` files, for example Terminal, starts `claude` there with the prompt. The issue gets a comment with the Claude session, as with Start in periscope.
- **Start in Claude Desktop:** when Claude Desktop is installed, the ⋯ menu also has **Start in Claude Desktop**. It opens a new chat with the chat prompt in the message box. You send the message.
- **A review ticket starts on its PR:** Start in periscope on a review ticket with a GitHub PR link starts Claude on the PR's code. The popover has a **PR** select, and **Repo** lists only the repos whose origin is the PR's repo. Periscope checks out the PR, or brings the worktree that is already on it up to the PR's latest commit. This needs a periscope from 2026-11-22 or later. With an older periscope, the popover starts on the issue's branch, as before.
- **Settings → Start Claude:** this section replaces **Periscope**. It has the repos for Start in Claude Code and 3 prompts: the code prompt for periscope and Claude Code, the review prompt for a review ticket's PR, and the chat prompt for Claude Desktop. In the review prompt, `{pr}` becomes the PR's URL. Each prompt has its own **Save** and **Reset to default**.
- **The type you approved stays:** after an approve, a merge, an edit or a restore, the issue shows the type that you approved. Before, it showed the type from the rules until the next refresh. The brief's list of issues done today shows the approved type too.
- **Periscope's warnings:** when periscope starts Claude but reports a problem, the toast shows it. For example, periscope cannot update a worktree that has local changes.
- **If you update from v0.3.0 or earlier:** TodoHub forgets the repo that it remembered for each project, one time. Pick each project's repo again at its next start. A custom periscope prompt goes back to the default. Set it again as the code prompt under **Settings → Start Claude**.

## v0.3.0

- **New client labels:** when a sweep or a capture finds a task for a customer that has no client label in Linear, the Inbox card proposes a new label. The card shows a **New client label** box, the client select shows "Hooli (new)", and the button reads **Approve, add label**. Approve creates the label in your client label group, then the issue with it. The other cards for that customer get the label too.
- **Your choice:** pick another client in the select, and Approve creates no label. **Undo** after an approve puts the card back and keeps the label. The client label group belongs to the whole workspace, so your teammates see a label that you create.
- **Customers only:** with HubSpot tools, the sweep proposes a label only for a company whose lifecycle stage is "customer". Prospects and partners get no client.
- **No duplicate labels:** a name that matches a label, for example "Globex, Inc." for "Globex", gets that label. A name that matches two labels gets no client, and you pick one.

## v0.2.1

- **Install:** step 3 of the README now names the message that macOS shows before the first open: Apple "could not verify that TodoHub is free of malware". Run the `xattr` command in that step before you open TodoHub the first time.

## v0.2.0

The first release that you can install from GitHub. Install it from the `.dmg`, then follow **Install** in the README. Later releases come to you in the app.

- **Updates in the app:** TodoHub checks for a new release at launch and every hour. **↑ Update to vX.Y.Z** at the bottom of the sidebar shows what changed, and **Update and restart** installs it. **Settings → Updates** has **Check for updates**.
- **Pull requests tab:** your open pull requests and your review requests, with one next step for each. Fold a stack from its rail. Mine groups them by client or project.
- **Start in periscope:** from an issue's ⋯ menu, or with p, start Claude on the issue's branch. Haiku names the new Claude, and the issue records the Claude session.
- **Inbox:** when a card links to an open issue, you make one choice and see the plan before you approve.
- **Insights:** lines merged this week, and an 8-week pull request chart in the Overview.
- **Window:** drag the sidebar's edge to resize it, or hide it to icons with ⌃⌘S. ⌘+ and ⌘− zoom, and ⌘0 goes back to 100%.
