// The demo: while you are in it, this window shows fictional data from a backend of its own (demo.py). Its address and your
// choices in it stay in sessionStorage, so the demo leaves your own choices as they are.
export const DEMO = "todohub.demo";

/** The address of the demo's backend while this window shows the demo, else null. */
export const demoUrl = globalThis.sessionStorage?.getItem(DEMO) ?? null;

/** The demo opens TodoHub's own docs only: its data leads nowhere, and your own accounts are not part of it. */
export const opensInDemo = (url: string) => url.startsWith("https://github.com/tdody/todo-hub");
