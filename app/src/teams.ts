// The lock icon and the member text of a private Linear team, for the Inbox card and Settings → Linear.
import type { CardTeam } from "./api";
import { svg } from "./dom";

/** ``label``: the icon's text for a screen reader, where no text beside it says "private". */
export function lockIcon(px: number, label?: string): SVGElement {
  return svg("svg", { class: "lock", width: px, height: px, viewBox: "0 0 16 16", fill: "none", stroke: "currentColor",
    "stroke-width": 1.6, "stroke-linecap": "round", "stroke-linejoin": "round",
    ...(label ? { role: "img", "aria-label": label } : { "aria-hidden": "true" }) },
    svg("rect", { x: 3.25, y: 7.25, width: 9.5, height: 6.25, rx: 1.25 }), svg("path", { d: "M5.5 7.25v-2a2.5 2.5 0 0 1 5 0v2" }));
}

/** The members of a private team other than yours: "only you", "you and Kim Park", "you and 5 others". */
export function membersText(team: CardTeam): string {
  const others = team.other_members;
  if (!others.length) return "only you";
  if (others.length > 2) return `you and ${others.length} others`;
  return `you${others.length === 2 ? `, ${others[0]}` : ""} and ${others[others.length - 1]}`;
}
