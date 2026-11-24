"""Synthetic dataset generator for end-to-end pipeline testing.

The simulation has a known ground truth, which lets later phases check that
ratings and models recover sensible, calibrated probabilities:

* Every player has a latent skill (in point-logit units) that drifts as a
  daily random walk.
* Players compete in small round-robin groups, several matches per day
  (similar to high-volume leagues), with a small per-match fatigue penalty.
* Matches are simulated point by point, giving realistic set and point scores.
* The "true" match probability comes from the closed-form point model
  (:mod:`spinedge.scoring_model`). Bookmakers see it with noise: closing
  lines are sharper than opening lines, and each bookmaker adds a margin.

Outputs ``matches.csv`` and ``odds.csv`` in the importer's format, plus
``truth_matches.csv`` and ``truth_players.csv`` (not imported; for evaluation).

These numbers prove the pipeline works. They say nothing about real markets.
"""

from __future__ import annotations

import csv
import math
import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from itertools import combinations
from pathlib import Path

from spinedge.ingest.scores import sets_needed
from spinedge.scoring_model import match_win_prob

MATCH_COLUMNS = [
    "match_id", "start_time", "competition", "competition_type",
    "player_a", "player_a_id", "player_b", "player_b_id",
    "best_of", "status", "winner", "set_scores", "sets_a", "sets_b",
]  # fmt: skip
ODDS_COLUMNS = ["match_id", "bookmaker", "odds_a", "odds_b", "captured_at", "kind"]

_FIRST_NAMES = [
    "Adam", "Bruno", "Carlos", "Dmitri", "Emil", "Felix", "Goran", "Hugo", "Ivan",
    "Jonas", "Karel", "Lukas", "Marek", "Nikolai", "Oskar", "Pavel", "Quentin",
    "Radek", "Stefan", "Tomas", "Uros", "Viktor", "Wojtek", "Yuri", "Zdenek",
]  # fmt: skip
_SYLLABLES = [
    "ka", "ro", "vel", "mi", "dan", "sto", "lek", "par", "zin", "tor", "bra", "nov",
    "sel", "gri", "hal", "mor", "ven", "tic", "las", "ber", "kov", "ral", "den", "sik",
]  # fmt: skip


@dataclass(frozen=True)
class SynthConfig:
    """Parameters of the simulation. Defaults give roughly 13k matches."""

    n_players: int = 80
    days: int = 365
    start_date: date = date(2025, 1, 1)
    groups_per_day: int = 6
    group_size: int = 4
    best_of: int = 5
    seed: int = 42

    skill_sd: float = 0.12
    """Spread of initial skill (point-logit units). 0.12 gives realistic favourites."""
    drift_sd: float = 0.006
    """Daily random-walk step of each player's skill."""
    fatigue_per_match: float = 0.01
    """Skill penalty for every match already played that day."""

    bookmakers: tuple[tuple[str, float], ...] = (("Book Alpha", 0.05), ("Book Beta", 0.07))
    """``(name, margin)`` pairs."""
    closing_noise: float = 0.15
    """Market error of the closing line (logit of match probability)."""
    opening_noise: float = 0.35
    """Market error of the opening line (logit of match probability)."""
    bookmaker_noise: float = 0.05
    """Extra per-bookmaker disagreement around the market line."""

    walkover_rate: float = 0.01
    retirement_rate: float = 0.01
    upcoming_days: int = 2
    """The final N days are written as scheduled (no result) for an upcoming slate."""
    leagues: tuple[str, ...] = ("Synth Pro League", "Synth Masters", "Synth Challenger")

    def __post_init__(self) -> None:
        if self.n_players < self.groups_per_day * self.group_size:
            raise ValueError(
                "n_players must be at least groups_per_day * group_size "
                f"({self.groups_per_day * self.group_size})"
            )
        if self.opening_noise < self.closing_noise:
            raise ValueError("opening_noise must be >= closing_noise")


@dataclass
class SynthResult:
    """Paths and counts produced by :func:`generate`."""

    matches_csv: Path
    odds_csv: Path
    truth_matches_csv: Path
    truth_players_csv: Path
    n_matches: int = 0
    n_odds: int = 0
    status_counts: dict[str, int] = field(default_factory=dict)


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def _logit(p: float) -> float:
    p = min(max(p, 1e-9), 1 - 1e-9)
    return math.log(p / (1.0 - p))


def _player_names(n: int, rng: random.Random) -> list[str]:
    """Unique, clearly made-up player names."""
    names: set[str] = set()
    out: list[str] = []
    while len(out) < n:
        surname = "".join(rng.choice(_SYLLABLES) for _ in range(rng.choice((2, 3)))).capitalize()
        name = f"{rng.choice(_FIRST_NAMES)} {surname}"
        if name not in names:
            names.add(name)
            out.append(name)
    return out


def simulate_set(p: float, rng: random.Random) -> tuple[int, int]:
    """Play one set point by point. Returns ``(points_a, points_b)``."""
    a = b = 0
    while True:
        if rng.random() < p:
            a += 1
        else:
            b += 1
        if (a >= 11 or b >= 11) and abs(a - b) >= 2:
            return a, b


def simulate_match(p: float, best_of: int, rng: random.Random) -> list[tuple[int, int]]:
    """Play a full match. Returns the list of set scores from A's perspective."""
    target = sets_needed(best_of)
    sets: list[tuple[int, int]] = []
    won_a = won_b = 0
    while won_a < target and won_b < target:
        a, b = simulate_set(p, rng)
        sets.append((a, b))
        if a > b:
            won_a += 1
        else:
            won_b += 1
    return sets


def _market_odds(
    fair_logit: float, margin: float, noise: float, rng: random.Random
) -> tuple[float, float]:
    """One bookmaker's decimal odds around a market line, with a margin applied.

    The fair probability is clamped to [2%, 98%] so odds stay in a realistic
    range (roughly 1.01 to 50) even for extreme mismatches.
    """
    q = min(max(_sigmoid(fair_logit + rng.gauss(0.0, noise)), 0.02), 0.98)
    implied_a = min(q * (1.0 + margin), 0.99)
    implied_b = min((1.0 - q) * (1.0 + margin), 0.99)
    return round(max(1.0 / implied_a, 1.01), 2), round(max(1.0 / implied_b, 1.01), 2)


def _fmt_time(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def generate(out_dir: Path, config: SynthConfig | None = None) -> SynthResult:
    """Run the simulation and write CSVs to ``out_dir``.

    Deterministic for a given ``config.seed``.
    """
    cfg = config or SynthConfig()
    rng = random.Random(cfg.seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = SynthResult(
        matches_csv=out_dir / "matches.csv",
        odds_csv=out_dir / "odds.csv",
        truth_matches_csv=out_dir / "truth_matches.csv",
        truth_players_csv=out_dir / "truth_players.csv",
    )

    names = _player_names(cfg.n_players, rng)
    ids = [f"SYN-P{i + 1:03d}" for i in range(cfg.n_players)]
    initial_skill = [rng.gauss(0.0, cfg.skill_sd) for _ in range(cfg.n_players)]
    skill = list(initial_skill)
    target = sets_needed(cfg.best_of)
    open_extra_sd = math.sqrt(cfg.opening_noise**2 - cfg.closing_noise**2)

    match_rows: list[list[object]] = []
    odds_rows: list[list[object]] = []
    truth_rows: list[list[object]] = []
    counter = 0

    for day_idx in range(cfg.days):
        day = datetime.combine(cfg.start_date + timedelta(days=day_idx), datetime.min.time())
        upcoming = day_idx >= cfg.days - cfg.upcoming_days
        skill = [s + rng.gauss(0.0, cfg.drift_sd) for s in skill]
        players_today = rng.sample(range(cfg.n_players), cfg.groups_per_day * cfg.group_size)
        played_today: dict[int, int] = {}

        for g in range(cfg.groups_per_day):
            group = players_today[g * cfg.group_size : (g + 1) * cfg.group_size]
            league = rng.choice(cfg.leagues)
            session_start = day + timedelta(hours=6 + 2.5 * g)
            for slot, (i, j) in enumerate(combinations(group, 2)):
                a, b = (i, j) if rng.random() < 0.5 else (j, i)
                start = session_start + timedelta(minutes=20 * slot)
                counter += 1
                mid = f"SYN-M{counter:06d}"

                eff_a = skill[a] - cfg.fatigue_per_match * played_today.get(a, 0)
                eff_b = skill[b] - cfg.fatigue_per_match * played_today.get(b, 0)
                p_point = _sigmoid(eff_a - eff_b)
                true_prob = match_win_prob(p_point, cfg.best_of)
                truth_rows.append([mid, round(true_prob, 6), round(p_point, 6)])

                # --- odds: closing is the sharper estimate, opening adds extra noise.
                close_logit = _logit(true_prob) + rng.gauss(0.0, cfg.closing_noise)
                open_logit = close_logit + rng.gauss(0.0, open_extra_sd)
                mid_logit = 0.5 * (open_logit + close_logit) + rng.gauss(0.0, 0.05)
                snapshots = [
                    ("opening", open_logit, start - timedelta(minutes=rng.randint(360, 1440))),
                    ("intermediate", mid_logit, start - timedelta(minutes=rng.randint(60, 240))),
                ]
                if not upcoming:
                    snapshots.append(
                        ("closing", close_logit, start - timedelta(minutes=rng.randint(1, 5)))
                    )
                for book, margin in cfg.bookmakers:
                    for kind, logit_value, captured in snapshots:
                        oa, ob = _market_odds(logit_value, margin, cfg.bookmaker_noise, rng)
                        odds_rows.append([mid, book, oa, ob, _fmt_time(captured), kind])

                # --- result
                status, winner, set_text, sets_a, sets_b = _simulate_outcome(
                    cfg, p_point, true_prob, target, upcoming, rng
                )
                if status in ("completed", "retired"):
                    played_today[a] = played_today.get(a, 0) + 1
                    played_today[b] = played_today.get(b, 0) + 1
                result.status_counts[status] = result.status_counts.get(status, 0) + 1
                match_rows.append([
                    mid, _fmt_time(start), league, "league",
                    names[a], ids[a], names[b], ids[b],
                    cfg.best_of, status, winner, set_text, sets_a, sets_b,
                ])  # fmt: skip

    _write_csv(result.matches_csv, MATCH_COLUMNS, match_rows)
    _write_csv(result.odds_csv, ODDS_COLUMNS, odds_rows)
    _write_csv(result.truth_matches_csv, ["match_id", "true_prob_a", "point_prob_a"], truth_rows)
    _write_csv(
        result.truth_players_csv,
        ["player_id", "name", "initial_skill", "final_skill"],
        [
            [ids[k], names[k], round(initial_skill[k], 5), round(skill[k], 5)]
            for k in range(cfg.n_players)
        ],
    )
    result.n_matches = len(match_rows)
    result.n_odds = len(odds_rows)
    return result


def _simulate_outcome(
    cfg: SynthConfig,
    p_point: float,
    true_prob: float,
    target: int,
    upcoming: bool,
    rng: random.Random,
) -> tuple[str, str, str, int | str, int | str]:
    """Return ``(status, winner, set_scores, sets_a, sets_b)`` as CSV-ready values."""
    if upcoming:
        return "scheduled", "", "", "", ""
    roll = rng.random()
    if roll < cfg.walkover_rate:
        return "walkover", ("A" if rng.random() < true_prob else "B"), "", "", ""

    sets = simulate_match(p_point, cfg.best_of, rng)
    if roll < cfg.walkover_rate + cfg.retirement_rate:
        # Someone retires during a random set; that set is left partial.
        stop = rng.randrange(len(sets))
        sets = [*sets[:stop], (rng.randint(0, 10), rng.randint(0, 10))]
        winner = "A" if rng.random() < 0.5 else "B"
        status = "retired"
    else:
        status = "completed"
        winner = "A" if sum(a > b for a, b in sets) == target else "B"

    complete = [(a, b) for a, b in sets if max(a, b) >= 11]
    sets_a = sum(a > b for a, b in complete)
    sets_b = len(complete) - sets_a
    text = ",".join(f"{a}-{b}" for a, b in sets)
    return status, winner, text, sets_a, sets_b


def _write_csv(path: Path, header: list[str], rows: list[list[object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(rows)
