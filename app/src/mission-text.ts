// The text of the mission wrap-up.
import type { MissionDraft } from "./api";

// The questions of a wrap-up, in its order. The draft answers Deliverables only.
const QUESTIONS = ["If not completed, abandon it or continue next quarter", "Most proud of", "Hardest part", "What I learned",
  "Would like to be recognized for", "Thank-yous and shoutouts", "Open to Show & Tell (yes, no or maybe)"];

export function missionText(d: MissionDraft): string {
  return d.missions.map((m) => [`## ${m.mission}`, "Completed (yes or no):", ["Deliverables:", ...m.items.map((x) => `- ${x}`)].join("\n"),
    ...QUESTIONS.map((q) => `${q}:`)].join("\n\n")).join("\n\n\n");
}

/** ``text`` with each issue ID of ``links`` as a Markdown link. */
export function withLinks(text: string, links: Record<string, string>): string {
  return text.replace(/https?:\/\/\S+|\b[A-Z][A-Z0-9]*-[1-9]\d*\b/g, (m) => links[m] ? `[${m}](${links[m]})` : m);
}
