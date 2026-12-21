// The lines chart of Insights, without the DOM: which repository gets which shade, and the scale.
import type { PullWeeks } from "./api";

const SHADES = 5;                            // styles.css has five greens and five reds

/** The top of a scale: the largest value, or a fifth over the second largest when the largest is more than
 *  twice it, so that one huge week does not flatten the others. */
export function scaleTop(values: number[]): number {
  const [first = 0, second = 0] = [...values].sort((a, b) => b - a);
  return Math.max(1, second && first > 2 * second ? second * 1.2 : first);
}

/** The lines of each week for each repository; the repository with the most lines in the weeks is first.
 *  Past five repositories, the smallest ones are summed in "Other". */
export function linesByRepo(weeks: PullWeeks["weeks"]): { repos: string[]; weeks: { week: string; added: number[]; deleted: number[] }[] } {
  const total = new Map<string, number>();
  for (const w of weeks) for (const l of w.lines) total.set(l.repo, (total.get(l.repo) ?? 0) + l.additions + l.deletions);
  const ranked = [...total.keys()].sort((a, b) => total.get(b)! - total.get(a)!);
  const repos = ranked.length > SHADES ? [...ranked.slice(0, SHADES - 1), "Other"] : ranked;
  const shade = (repo: string) => Math.min(ranked.indexOf(repo), repos.length - 1);
  return { repos, weeks: weeks.map((w) => {
    const added = repos.map(() => 0), deleted = repos.map(() => 0);
    for (const l of w.lines) {
      added[shade(l.repo)] += l.additions;
      deleted[shade(l.repo)] += l.deletions;
    }
    return { week: w.week, added, deleted };
  }) };
}
