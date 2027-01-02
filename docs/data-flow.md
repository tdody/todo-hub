# Where your data goes

This page tells what TodoHub reads, what it keeps, and where each piece goes. It describes the current version. For setup and daily use, read the [guide](guide.md).

## The short answer

- TodoHub runs on your Mac. It has no server of its own.
- It reads your apps through Claude Code, with your own Claude sign-in. Claude reads them, so their content goes through Anthropic, under your Claude plan.
- A task goes to Linear only when you click **Approve**. TodoHub never sends a message, and it never posts to Slack.
- The demo has its own fictional data in a temporary folder. It reads none of your apps, sends nothing, and deletes the folder when you leave it.

## For each source

| Source | What TodoHub reads | What stays on your Mac | What goes to Linear, when you click Approve |
|---|---|---|---|
| Slack | Messages to you, messages that @-mention you, your own messages, replies in the channel threads you started or joined, and their threads. When you turn it on in Settings, the messages you saved for Later in the last 14 days | The card: title, why, a short excerpt, the sender and a link | The title, why, the excerpt as a quote, the sender and the link |
| Gmail | Emails that a person wrote to you, your sent emails, and Google Docs emails that assign you an action item or mention you. When you turn it on in Settings, the emails you starred in the last 14 days | Same as Slack | Same as Slack |
| Grain | The action items and notes of the meetings that you attended. With meeting prep on, also those of your last call with the people of the next workday's meetings | Same as Slack, and a draft recap of each call with people from outside your company | Same as Slack. A recap does not go to Linear |
| Google Calendar | Your events today, on the next workday and on the working days left in the week, and your out-of-office events of the next 30 days | The agenda of those days, the start and end of each out-of-office event, and a prep card with a brief for each meeting with people outside your company | The prep task, its steps and its brief |
| HubSpot | Tickets assigned to you, notes that name you, open deals closing or renewing in the next 30 days, and open tasks you own. With meeting prep on, also the renewal deal of a client that you meet on the next workday | Same as Slack | Same as Slack |
| Linear | Your open issues, the open issues that block them (ID and title), the client labels, projects, milestones and statuses, and the @-mentions on your issues | A copy of them | Your edits, status changes and decisions. **Start** moves your issue to In Progress if it is not started, and adds a comment to it (**Settings → Repos and prompts → Session comment** turns the comment off) |
| GitHub (`gh`) | Review requests, and your open pull requests | A copy of them | A review task, only when you approve its card |
| A note that you type | Your text | The card | Same as Slack |

About the excerpt:

- The excerpt is the short piece of the source message that the card shows.
- **Settings → Linear → Quote the excerpt** is on by default. Turn it off, and the issue has only a link to the source.
- An issue in a private team that is not yours never gets the excerpt.
- The brief of a prep card follows the same two rules, because it repeats what was said in your last call.

Who sees an issue in Linear: everyone who can see its team. For a private team, only its members.

## Other places

- **Anthropic.** Each read, capture, plan, note and wrap-up is a Claude Code run. The run sends Claude the source content that it reads, and a prompt with the list of your open Linear issues. Block time and the names of new Claude sessions are Claude runs too. A mission wrap-up sends your weekly check-ins of the quarter and the titles of the issues you closed.
- **The web (optional, off by default).** When you turn on **Settings → Appearance → Client logos**, TodoHub sends each website domain in `client_domains.json` to Google's and DuckDuckGo's icon services to fetch the client's logo, and caches it in `logos/`. Off by default: TodoHub makes no web lookup and only uses icons already in `logos/`.
- **Checks that send nothing about you.** The update check reads the newest release from GitHub. When a connector fails, TodoHub reads Anthropic's status page.

## Writes outside Linear

Each one runs only when you click it:

- **Block time** adds one event to your Google Calendar. Its title has no addresses or links.
- **Copy and open in Slack** copies the reply and opens Slack. You send it yourself.

## What is on your Mac

Everything is in `~/Library/Application Support/TodoHub`:

- `todohub.db`: the cards, the draft recaps, your decisions and their reasons, the runs and their cost, and copies of your Linear issues, Claude's estimates of the issues that were due in a week, the agenda of about 10 days, the out-of-office times of the next 30 days, the days off that you refused, and, with Hours on, your hours by ticket and by client. With the session comment off, it also has the newest Claude session of each issue you start. It has the usage counts too: for each day, how many times you used the pages, actions and keys of TodoHub. A count is a day, a name from a fixed list and a number, with no task text, person, client or channel. TodoHub sends the counts nowhere; `todohub usage` prints them.
- `logs/`: one log for each run. A log holds the prompt and Claude's final answer. The prompt has the titles of your open issues, and the text of your Linear mentions. The log does not hold the Slack, email, meeting, calendar or HubSpot content that Claude read, except what Claude's final answer repeats.
- `logos/`: the client logos.
- `config.toml`, `settings.json` and `client_domains.json`: your settings.
- `todohub-team-preset.json`: the settings that you exported for your team. TodoHub does not send it: you share it yourself.

With **Hours** on (Settings → You), TodoHub also reads Claude Code's session files in `~/.claude/projects`. It takes the time, the folder and the branch of each prompt you typed, and the issue IDs in the text. Matched Linear issue IDs (for your configured teams) are sent to Linear to look up each ticket's client, project and title. It stores hours for each ticket and folder in `todohub.db`; prompt text, folders, branch names, timestamps and hours stay on your Mac.

The Linear key is in your macOS Keychain. It goes only to Linear.

Sweeps can only read. TodoHub gives Claude only the read tools of each app, and it blocks the write tools by name. The README's [Safety model](../README.md#safety-model) has the details.
