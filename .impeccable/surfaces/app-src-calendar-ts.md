---
version: 1
slug: "app-src-calendar-ts"
primary_target: "app/src/calendar.ts"
related_targets: ["app/src/styles.css","app/src/main.ts"]
---

# Calendar

Mode: Operate. A page after Dev with every open Linear issue that has a due date, Client and Dev together. Job: see where the due dates pile up (and the late pile), read an issue, and move its date. Constraints: Linear data only, keyboard-first, every move goes to Linear with Undo, inside the TodoHub world of DESIGN.md.

## Direction contract

THESIS: Due dates as a load you can see and reshape, so the late pile and the busy day show before any single issue. It refuses a month of empty boxes and a plain list sorted by date.

OWN-WORLD: TodoHub's quiet Operate UI: Client and Dev's rows and reading pane on the app background; a dot per issue (navy for Client, the Dev fill for Dev), red for late, amber for today; a hairline grid in the Month view with narrow weekends. A moved issue keeps an accent outline until you point at it.

STORY: Thibault opens Calendar, reads "31 due · 12 late", sees the Late cell and the busy Thursday in the strip, clicks a day to jump to it, drags an issue onto a lighter day (or presses ]), sees it travel there, and undoes with ⌘Z if he dropped it wrong. Month shows the same three weeks as a grid.

FIRST VIEWPORT: "Calendar" with "N due · N late"; All, Client and Dev tabs with counts, then a List / Month toggle and the filter on the tab line. List: a strip (Late, 15 working days, Later), a dot key, then the issues grouped by due day beside the reading pane with quick dates. Month: a late tray on the left, three weeks of chips on the grid, a range with ‹ ›, and a popover pane.

FORM: Day list with a reading pane (second on my list) plus the Month grid (first, the dealt lead), one page with a toggle, seed:0bea328f6bcc5ef7. The compositions to match are .impeccable/mocks/due-calendar/a.html and b.html.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Memorable moment

Drop an issue on a day and it travels there, the strip's dots shift, and it stays outlined until you look at it.

## Decided with Thibault

- A Calendar page in the sidebar, Client and Dev together (2026-12-05).
- Build the Day list (A) and the Month grid (B), with a toggle between them (2026-12-05).

## Decided by Claude (not corrected)

- Open Linear issues with a due date; the late pile is its own group; no Inbox cards.
- A date moves by drag or by key (`[` `]` a working day, `{` `}` a week); the change goes to Linear, and ⌘Z undoes it. `]` on a late issue moves it to today (the next working day on a weekend).
- About three working weeks ahead, from this Monday (from next Monday on a weekend).
- No count on the Calendar item in the sidebar. Calendar takes ⌘5; Pull requests, Insights and Settings move to ⌘6–⌘8.
- The toggle is a List / Month switch beside the filter (v switches, as in Client and Dev); the app remembers it. List is the default.
- The Month view's ‹ › range sits above the grid, not on the tab line: at a 760px window the tab line has no room for it.
