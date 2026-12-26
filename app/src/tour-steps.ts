// The steps of the tour, in the order of a normal day.
export interface TourStep {
  tab?: "inbox" | "today" | "internal" | "settings";      // the page behind the step; none keeps the page
  at: string[];                                            // the data-focus of each sidebar button that the ring holds
  title: string;
  text: string;
}

/** ``client`` and ``dev``: the sides that are on. ``empty``: the Inbox has no card yet. */
export function tourSteps({ client, dev, empty }: { client: boolean; dev: boolean; empty: boolean }): TourStep[] {
  return [
    { tab: "inbox", at: ["nav-inbox"], title: "Inbox",
      text: "The sweep reads your sources and puts each task that it finds here. Approve makes the Linear issue. Drop removes the card."
        + (empty ? " The first sweep fills it: after the tour, press r, then ↵ to start one." : "") },
    { tab: "today", at: ["nav-today"], title: "Today",
      text: "In the morning, tick what you take on, then click Start my day. In the evening, Wrap my day moves the rest to the next workday." },
    { tab: "internal", at: [client ? "nav-client" : "nav-internal", dev ? "nav-pulls" : "nav-calendar"], title: "Your open work",
      text: `${client ? "Client and Internal hold" : "Internal holds"} all your open Linear issues, and Calendar shows them by due date.`
        + (dev ? " Pull requests has yours, and the ones that wait for your review." : "") },
    { tab: "inbox", at: ["capture"], title: "Capture a task",
      text: "Click +, or press c. Type a task, or paste a Slack, Gmail or Grain link. It becomes a card in the Inbox." },
    { tab: "settings", at: ["nav-settings"], title: "Settings",
      text: "Say what you do, choose your sources and what the sweep looks for in each one, and set its hours." },
    { at: ["help"], title: "Keys and help",
      text: "Press ? for every key, the guide and this tour. Press ⌘K to find an issue, a page or an action." },
  ];
}
