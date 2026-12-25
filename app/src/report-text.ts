/** ``text`` without keys, email addresses, your home folder and the ``names`` (you and your clients). */
export function redact(text: string, names: string[]): string {
  const clean = text.replace(/\b(?:lin_api_|sk-|gh[a-z]_|github_pat_|xox[a-z]-)[\w-]+/g, "[key]")
    .replace(/[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g, "[email]")
    .replace(/\/Users\/[^/\s]+/g, "~");
  return [...names].sort((a, b) => b.length - a.length).reduce((t, name) =>
    t.replace(new RegExp(`(^|[^\\p{L}\\p{N}])${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\p{L}\\p{N}])`, "gimu"), "$1[name]"), clean);
}

/** The last error in the backend's log: the last line of a traceback, or else a line that says "error". */
export function lastError(log: string): string | undefined {
  const lines = log.split("\n").reverse();
  return lines.find((line) => /^[\w.]+(?:Error|Exception)\b/.test(line)) ?? lines.find((line) => /^(?!\s).*error/i.test(line));
}
