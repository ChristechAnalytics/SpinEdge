"""Leakage tests: features must only use information available before kick-off.

Each test changes or removes information that would only be known *after* a
match starts, rebuilds the features, and asserts that the features of the
affected earlier matches are bit-for-bit identical.
"""

from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sqlalchemy.orm import Session

from spinedge.db.queries import load_matches, load_odds_snapshots
from spinedge.features import build_features
from spinedge.ingest.importer import import_matches, import_odds
from spinedge.ingest.synthetic import SynthConfig, generate

CFG = SynthConfig(n_players=20, days=30, groups_per_day=3, seed=11)


@pytest.fixture
def data(tmp_path: Path, session: Session) -> tuple[pd.DataFrame, pd.DataFrame]:
    result = generate(tmp_path, CFG)
    import_matches(session, result.matches_csv)
    import_odds(session, result.odds_csv)
    return load_matches(session), load_odds_snapshots(session)


def _without_target(df: pd.DataFrame) -> pd.DataFrame:
    return df.drop(columns=["a_won"])


def _cutoff(matches: pd.DataFrame) -> pd.Timestamp:
    return matches["start_time"].sort_values().iloc[len(matches) // 2]


def _flip(matches: pd.DataFrame, mask: pd.Series) -> pd.DataFrame:
    """Swap the winner and set counts of the masked matches."""
    out = matches.copy()
    done = mask & out["winner_id"].notna()
    out.loc[done, "winner_id"] = np.where(
        out.loc[done, "winner_id"] == out.loc[done, "player_a_id"],
        out.loc[done, "player_b_id"],
        out.loc[done, "player_a_id"],
    )
    out.loc[done, ["sets_a", "sets_b"]] = out.loc[done, ["sets_b", "sets_a"]].to_numpy()
    return out


def test_removing_the_future_changes_nothing_in_the_past(
    data: tuple[pd.DataFrame, pd.DataFrame],
) -> None:
    matches, snaps = data
    cutoff = _cutoff(matches)
    full = build_features(matches, snaps)

    past_ids = matches.loc[matches["start_time"] < cutoff, "match_id"]
    past_snaps = snaps[snaps["match_id"].isin(past_ids)]
    truncated = build_features(matches[matches["match_id"].isin(past_ids)], past_snaps)

    pd.testing.assert_frame_equal(full.loc[truncated.index], truncated)


def test_rewriting_future_results_and_odds_changes_nothing_in_the_past(
    data: tuple[pd.DataFrame, pd.DataFrame],
) -> None:
    matches, snaps = data
    cutoff = _cutoff(matches)
    future = matches["start_time"] >= cutoff
    future_ids = set(matches.loc[future, "match_id"])

    tampered_snaps = snaps.copy()
    is_future = tampered_snaps["match_id"].isin(future_ids)
    tampered_snaps.loc[is_future, ["odds_a", "odds_b"]] = tampered_snaps.loc[
        is_future, ["odds_b", "odds_a"]
    ].to_numpy()

    original = build_features(matches, snaps)
    tampered = build_features(_flip(matches, future), tampered_snaps)

    past = original.index[original["start_time"] < cutoff]
    pd.testing.assert_frame_equal(original.loc[past], tampered.loc[past])
    # Sanity check that the tampering really did change the future.
    assert not original.drop(index=past).equals(tampered.drop(index=past))


def test_a_match_result_never_affects_its_own_features(
    data: tuple[pd.DataFrame, pd.DataFrame],
) -> None:
    matches, snaps = data
    original = build_features(matches, snaps)
    completed = matches[matches["status"] == "completed"]
    rng = np.random.default_rng(0)

    for match_id in rng.choice(completed["match_id"].to_numpy(), size=15, replace=False):
        flipped = build_features(_flip(matches, matches["match_id"] == match_id), snaps)
        when = original.loc[match_id, "start_time"]
        upto = original.index[original["start_time"] <= when]
        pd.testing.assert_frame_equal(
            _without_target(original.loc[upto]), _without_target(flipped.loc[upto])
        )
        assert original.loc[match_id, "a_won"] != flipped.loc[match_id, "a_won"]


def test_odds_after_start_are_ignored(data: tuple[pd.DataFrame, pd.DataFrame]) -> None:
    matches, snaps = data
    starts = matches.set_index("match_id")["start_time"]
    late = snaps.drop_duplicates("match_id").copy()
    late["captured_at"] = late["match_id"].map(starts) + timedelta(minutes=5)
    late["kind"] = "closing"
    late[["odds_a", "odds_b"]] = [1.01, 30.0]

    original = build_features(matches, snaps)
    with_late = build_features(matches, pd.concat([snaps, late], ignore_index=True))
    pd.testing.assert_frame_equal(original, with_late)
