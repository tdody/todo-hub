// Who sees the issues of a Linear team. The Inbox card's Team box and Settings → Linear say it with the same words.
import type { CardTeam } from "./api";
import { svg } from "./dom";

export function lockIcon(px: number): SVGElement {
  return svg("svg", { class: "lock", width: px, height: px, viewBox: "0 0 16 16", fill: "none", stroke: "currentColor",
    "stroke-width": 1.6, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" },
    svg("rect", { x: 3.25, y: 7.25, width: 9.5, height: 6.25, rx: 1.25 }), svg("path", { d: "M5.5 7.25v-2a2.5 2.5 0 0 1 5 0v2" }));
}

/** The members of a private team other than yours: "only you", "you and Kim Park", "you and 5 others". */
export function membersText(team: CardTeam): string {
  const others = team.other_members;
  if (!others.length) return "only you";
  if (others.length > 2) return `you and ${others.length} others`;
  return `you${others.length === 2 ? `, ${others[0]}` : ""} and ${others[others.length - 1]}`;
}
