"""Which Metron goal the goal declared by an application stands for (roadmap MP3).

Applications declare their own goal ids in their traces; no knowledge-base identifier lives in them. The
correspondence is a small table kept here in Metron, conditioned on the workflow mode, because one
application goal ("save a profile") covers what Metron keeps as several goals.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from metron_csk.mining.episodes import Episode


@dataclass(frozen=True, slots=True)
class GoalAlias:
    app_goal: str
    goal: str
    workflow_mode: str | None = None


def load_goal_aliases(path: Path) -> list[GoalAlias]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [
        GoalAlias(str(g["app_goal"]), str(g["goal"]), g.get("workflow_mode")) for g in doc.get("goals", [])
    ]


def map_episode_goals(episodes: Sequence[Episode], aliases: Sequence[GoalAlias]) -> list[Episode]:
    """Give each episode the Metron goal its application goal stands for, given its workflow mode.

    An episode that matches no alias keeps the goal it declared, so it is not mined under another one.
    """
    out: list[Episode] = []
    for episode in episodes:
        last = episode.steps[-1].event.state_after if episode.steps else {}
        for alias in aliases:
            modes = (None, last.get("workflow_mode"))
            if episode.goal_id == alias.app_goal and alias.workflow_mode in modes:
                episode = replace(episode, goal_id=alias.goal)
                break
        out.append(episode)
    return out
