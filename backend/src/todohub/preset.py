"""The team preset: one file with the settings that a team shares. A key, About you, Slack groups, repo paths, client
domains, logos and mute rules are not in it, and an import skips them."""

from __future__ import annotations

from .config import DEFAULT_CHAT_PROMPT, DEFAULT_CODE_PROMPT, DEFAULT_REVIEW_PROMPT, Settings, apply_overrides
from .sweep import SOURCE_PROMPTS

MARK = "todohub_preset"          # the key that makes a file a preset; its value is the version of the format
FILE = "todohub-team-preset.json"
PROMPT_MAX = 8000                # characters, the same as a prompt typed in Settings
LABEL_TYPES = "linear.label_types"
START_PROMPTS = {"code_prompt": DEFAULT_CODE_PROMPT, "review_prompt": DEFAULT_REVIEW_PROMPT, "chat_prompt": DEFAULT_CHAT_PROMPT}


def values(s: Settings) -> dict:
    """Each shared setting, by its place in settings.json. A prompt that follows the default is ""."""
    return {
        **{f"linear.{k}": getattr(s, k) for k in ("team_key", "other_team_keys", "todo_state", "waiting_state", "done_state",
                                                  "label_types")},
        "schedule": {k: getattr(s, f"schedule_{k}") for k in ("every", "start", "end", "days")},
        "team_rule": s.team_rule,
        "every_source_rules": s.every_source_rules,
        **{f"source_prompts.{k}": s.source_prompts.get(k, "") for k in SOURCE_PROMPTS},
        **{f"start.{k}": "" if getattr(s, k) == default else getattr(s, k) for k, default in START_PROMPTS.items()},
    }


def export(s: Settings) -> dict:
    return {MARK: 1} | {k: v for k, v in values(s).items() if v}


def read(data: dict, s: Settings) -> tuple[dict, list[str]]:
    """The settings in a preset that this version can use, and the names of the rest."""
    known = values(s)
    given = {k: v.strip() if isinstance(v, str) else v for k, v in data.items()
             if k in known and type(v) is type(known[k]) and not (isinstance(v, str) and len(v) > PROMPT_MAX)}
    overrides: dict = {}
    for k, v in given.items():
        put(overrides, k, v)
    alone = Settings()
    apply_overrides(alone, overrides)       # it leaves out the values that make no sense
    got = values(alone)
    usable = {k: got[k] for k, v in given.items() if got[k] and (got[k] == v or k == LABEL_TYPES)}
    skipped = [k for k in data if k != MARK and k not in usable]
    if LABEL_TYPES in usable:
        skipped += [f"{LABEL_TYPES}.{label}" for label in given[LABEL_TYPES] if label.strip().lower() not in usable[LABEL_TYPES]]
    return usable, skipped


def get(overrides: dict, path: str) -> object:
    """The value at ``path`` ("linear.team_key") in settings.json; None when it is not there."""
    section, _, key = path.partition(".")
    value = overrides.get(section)
    return (value.get(key) if isinstance(value, dict) else None) if key else value


def put(overrides: dict, path: str, value: object) -> None:
    """Set the value at ``path`` in settings.json. None takes it out."""
    section, _, key = path.partition(".")
    into, name = (overrides, section) if not key else (overrides.setdefault(section, {}), key)
    if value is None:
        into.pop(name, None)
    else:
        into[name] = value
