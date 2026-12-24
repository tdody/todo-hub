// The picker's filter without the DOM, so node --test can check it (app/test/picker-filter.test.ts).
// It imports nothing: Node runs it as it is.

/** [head, values] in menu order. */
export type Groups<V = string> = [string, V[]][];

/** The values whose text holds what is typed (any case). In each group, names that start with it come
 *  first (as a whole word before a part of one: ENG-1, then ENG-10), then words that start with it, then the rest.
 *  Empty text keeps every value; an empty group goes. */
export function filterGroups<V>(groups: Groups<V>, typed: string, text: (v: V) => string): Groups<V> {
  const q = typed.trim().toLowerCase();
  const rank = (v: V) => {
    const t = text(v).toLowerCase();
    return `${t} `.startsWith(`${q} `) ? 0 : t.startsWith(q) ? 1 : t.includes(` ${q}`) ? 2 : t.includes(q) ? 3 : 4;
  };
  return groups
    .map(([head, values]): [string, V[]] => [head, q ? values.map((v) => [rank(v), v] as const).filter(([r]) => r < 4)
      .sort((a, b) => a[0] - b[0]).map(([, v]) => v) : values])
    .filter(([, values]) => values.length);
}

/** The digits that start a name: they type into the filter instead of picking a row. */
export function digitLeads(groups: Groups, text: (v: string) => string): Set<string> {
  return new Set(groups.flatMap(([, values]) => values.map((v) => text(v).charAt(0))).filter((c) => /\d/.test(c)));
}
