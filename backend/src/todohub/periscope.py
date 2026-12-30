"""Periscope, the tmux dashboard: start an agent on a Linear issue's branch or a pull request there, find the Claude on
a branch, and bring periscope to the front with a pane selected. Periscope listens on 127.0.0.1 with no auth
(``periscope_url``)."""

from __future__ import annotations

import re
import subprocess

import httpx

from .start import fill_review_prompt

QUICK_SECONDS = 15
AGENTS_SECONDS = 5                       # the popover opens without the Agent row when periscope is slower
START_SECONDS = 120                      # a start fetches, makes the worktree, then waits for the agent's screen
AGENT_NAMES = {"antigravity": "Antigravity", "claude": "Claude Code"}      # what a start can use, A to Z
_PR_URL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")


class PeriscopeError(RuntimeError):
    """Periscope refused, did not answer, or could not be brought to the front. ``status`` is 409 for its start guards, else 502."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


class Periscope:
    def __init__(self, url: str, transport: httpx.BaseTransport | None = None):
        self._client = httpx.Client(base_url=url.rstrip("/"), transport=transport)

    def close(self) -> None:
        self._client.close()

    def _call(self, method: str, path: str, body: dict | None = None, timeout: int = QUICK_SECONDS) -> dict:
        try:
            resp = self._client.request(method, path, json=body, timeout=timeout)
        except httpx.TimeoutException:
            late = " It may still start the agent." if timeout == START_SECONDS else ""
            raise PeriscopeError(f"Periscope didn't answer in {timeout} s.{late}") from None
        except httpx.TransportError:
            raise PeriscopeError(f"Periscope is not running at {self._client.base_url.netloc.decode()}.") from None
        if resp.is_error:
            try:
                detail = resp.json().get("detail")
                if isinstance(detail, list):     # FastAPI's 422: an item for each field, with the whole body in it
                    detail = "; ".join(f"{'.'.join(map(str, d['loc'][1:]))}: {d['msg']}" for d in detail)
            except ValueError:
                detail = None
            raise PeriscopeError(str(detail or f"Periscope answered HTTP {resp.status_code}."),
                                 409 if resp.status_code == 409 else 502)
        return resp.json()

    def catalog(self) -> dict:
        """Its repos and worktrees: {repos: [{repo, label, …}], worktrees: [{path, repo, branch, …}], roots}."""
        return self._call("GET", "/api/open/catalog")

    def start(self, *, repo: str, prompt: str, name: str, ticket: str = "", title: str = "", branch: str = "",
              pr: int | None = None, agent: str = "claude") -> dict:
        """Start ``agent`` (claude or antigravity) on ``branch``, or on pull request ``pr``, which periscope checks
        out as ``pr-<N>``. The card shows ``ticket`` and its ``title``. With no ticket, an older periscope answers 422.
        {mode: "spawned", pid, path, reused, agent, session_id, email}, or {mode: "existing", pid, agent} when that
        agent is already on the branch. An older periscope starts Claude whatever ``agent`` says, and answers no
        ``agent``. An Antigravity ``session_id`` is None when periscope found no conversation in time. Periscope gives
        a spawned agent ``name`` on its rail and pins it. ``email`` is None when periscope finds no email for the
        account, and an older periscope sends neither field. A spawned start also has ``warning`` when a worktree
        problem did not stop it, for example a PR worktree that stays behind the PR."""
        target = {"pr": pr} if pr is not None else {"branch": branch}
        linked = {"ticket": ticket, "title": title} if ticket else {}
        return self._call("POST", "/api/linear/start",
                          {"repo": repo, **target, **linked, "prompt": prompt, "name": name, "agent": agent},
                          START_SECONDS)

    def resume(self, *, session_id: str, ticket: str, title: str) -> dict:
        """Open Claude session ``session_id`` again, in the folder where it started, and show ``ticket`` and its
        ``title`` on its card. {mode: "resumed", pid, session_id, email}, or {mode: "existing", pid} when a Claude is
        already on that folder's branch. A periscope without the route answers "Not Found"."""
        return self._call("POST", "/api/linear/resume", {"session_id": session_id, "ticket": ticket, "title": title})

    def select(self, pid: str) -> None:
        self._call("POST", "/api/select", {"pid": pid})

    def state(self, timeout: int = QUICK_SECONDS) -> dict:
        """Its dashboard's state: {windows: [{pid, agent, repo_slug, branch, activity, …}], …}."""
        # shortcut: periscope's own dashboard data, not an API for other apps; switch when periscope answers "the Claude
        # on this branch" itself.
        return self._call("GET", "/api/state", timeout=timeout)

    def start_agents(self) -> list[str]:
        """The agents that a start can use on this Mac, A to Z. A periscope that does not list its agents gives none."""
        installed = self.state(AGENTS_SECONDS).get("installed_agents", [])
        return [a for a in AGENT_NAMES if a in installed]


def bring_to_front(app_id: str) -> None:
    try:
        subprocess.run(["open", "-b", app_id], check=True, capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        raise PeriscopeError("Could not bring Periscope to the front.") from None


def pr_links(urls: list[str]) -> list[tuple[str, int]]:
    """The GitHub repo (``owner/name``) and number of each pull request in ``urls``, in order, each once. GitHub
    ignores the case of ``owner/name``, so the first spelling stays."""
    found: dict[tuple[str, int], tuple[str, int]] = {}
    for url in urls:
        if m := _PR_URL.match(url):
            slug, number = m.group(1), int(m.group(2))
            found.setdefault((slug.lower(), number), (slug, number))
    return list(found.values())


def claudes(state: dict) -> list[dict]:
    """The Claudes in periscope's ``state`` on a branch of a repo whose origin is on GitHub: {repo (``owner/name``),
    branch, pid}. One for each branch: the most recently active, as periscope picks it for a start. A state with no
    ``windows`` raises, so a change in periscope shows in the log."""
    found: dict[tuple[str, str], dict] = {}
    for w in state["windows"]:
        if w.get("agent") != "claude" or not w.get("repo_slug") or not w.get("branch"):
            continue
        key = (w["repo_slug"].lower(), w["branch"])
        if key not in found or (w.get("activity") or 0) > (found[key].get("activity") or 0):
            found[key] = w
    return [{"repo": w["repo_slug"], "branch": w["branch"], "pid": w["pid"]} for w in found.values()]


def pr_repos(catalog: dict, slug: str, branch: str) -> dict:
    """{repos, branch_worktrees}: the catalog's repos whose origin is the GitHub repo ``slug``, and the ones with a
    worktree on ``branch``."""
    repos = [{"repo": r["repo"], "label": r["label"]} for r in catalog["repos"]
             if (r.get("slug") or "").lower() == slug.lower()]
    paths = {r["repo"] for r in repos}
    return {"repos": repos,
            "branch_worktrees": sorted({w["repo"] for w in catalog["worktrees"]
                                        if w["repo"] in paths and w["branch"] == branch})}


def review_prs(links: list[tuple[str, int]], catalog: dict, template: str, issue: dict) -> tuple[list[dict], str]:
    """The popover's PR options: each PR in ``links`` whose GitHub repo is the origin of a periscope repo, with
    ``template`` filled in for it. When none is, the hint that names the PRs' repos."""
    prs: list[dict] = []
    missing: dict[str, None] = {}
    for slug, number in links:
        found = pr_repos(catalog, slug, f"pr-{number}")
        if not found["repos"]:
            missing.setdefault(slug, None)
            continue
        url = f"https://github.com/{slug}/pull/{number}"
        prs.append({
            "number": number, "label": f"{slug}#{number}", "url": url, "repos": [r["repo"] for r in found["repos"]],
            "branch_worktrees": found["branch_worktrees"],
            "prompt": fill_review_prompt(template, issue, url),
        })
    if prs or not missing:
        return prs, ""
    return [], f"No periscope repo has {' or '.join(missing)} as its origin. This starts on the Linear branch."
