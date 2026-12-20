from dataclasses import replace

from factories import candidate, make_title

from kibitz.domain.matching import MatchPolicy, choose, rank

US_2019 = make_title("tt6857112", "Us", year=2019, votes=300_000)
US_2020 = make_title("tt9000001", "Us", year=2020, votes=8_000, type_="tvMiniSeries")
OFFICE_US = make_title("tt0386676", "The Office", year=2005, votes=700_000, type_="tvSeries")
OFFICE_UK = make_title("tt0290978", "The Office", year=2001, votes=170_000, type_="tvSeries")
DUNE_2021 = make_title("tt1160419", "Dune", year=2021, votes=900_000)
DUNE_1984 = make_title("tt0087182", "Dune", year=1984, votes=180_000)
STRANGER = make_title("tt4574334", "Stranger Things", year=2016, votes=1_400_000)
STRANGERS = make_title("tt0482606", "The Strangers", year=2008, votes=150_000)


def test_no_candidates_means_no_match() -> None:
    assert choose("anything", []) is None


def test_exact_match_is_accepted_with_full_confidence() -> None:
    match = choose("stranger things", [candidate(STRANGER), candidate(STRANGERS)])
    assert match is not None
    assert match.title is STRANGER
    assert match.confidence == 1.0


def test_small_typo_is_still_accepted() -> None:
    match = choose("stranger thngs", [candidate(STRANGER), candidate(STRANGERS)])
    assert match is not None
    assert match.title is STRANGER


def test_unrelated_text_is_rejected() -> None:
    assert choose("continue watching", [candidate(STRANGER), candidate(STRANGERS)]) is None


def test_popularity_breaks_ties_between_identical_names() -> None:
    match = choose("us", [candidate(US_2020), candidate(US_2019)])
    assert match is not None
    assert match.title is US_2019


def test_popularity_breaks_ties_between_remakes() -> None:
    match = choose("the office", [candidate(OFFICE_UK), candidate(OFFICE_US)])
    assert match is not None
    assert match.title is OFFICE_US


def test_year_selects_the_older_version() -> None:
    match = choose("dune", [candidate(DUNE_2021), candidate(DUNE_1984)], year=1984)
    assert match is not None
    assert match.title is DUNE_1984


def test_year_is_tolerant_by_one() -> None:
    match = choose("dune", [candidate(DUNE_2021), candidate(DUNE_1984)], year=1985)
    assert match is not None
    assert match.title is DUNE_1984


def test_wrong_year_rejects_an_otherwise_weak_match() -> None:
    # A wrong year usually means a different title: 100 - 25 penalty = 75, below the bar.
    lonely = make_title("tt1", "Arrival", year=2016, votes=800_000)
    rival = make_title("tt2", "Arrivals", year=1996, votes=900)
    assert choose("arrival", [candidate(lonely), candidate(rival)], year=1990) is None


def test_fame_alone_cannot_push_a_weak_match_over_the_line() -> None:
    famous = make_title("tt1", "Breaking Bad", votes=2_000_000)
    # "breaking point" vs "breaking bad": similar-ish but not the same title.
    assert choose("breaking point", [candidate(famous)]) is None


def test_lead_rule_accepts_a_clear_winner_in_the_grey_zone() -> None:
    policy = MatchPolicy(accept_similarity=101)  # force every decision through the lead rule
    winner = make_title("tt1", "The Queen's Gambit", votes=600_000)
    match = choose("queens gambit", [candidate(winner)], policy=policy)
    assert match is not None
    assert 80 <= match.similarity < 101


def test_lead_rule_rejects_an_ambiguous_grey_zone() -> None:
    policy = MatchPolicy(accept_similarity=101)
    a = make_title("tt1", "Night Shift", votes=50_000)
    b = make_title("tt2", "Night Shifts", votes=40_000)
    assert choose("night shif", [candidate(a), candidate(b)], policy=policy) is None


def test_rank_keeps_best_name_per_title() -> None:
    money_heist = make_title("tt6468322", "La casa de papel", votes=500_000, type_="tvSeries")
    ranked = rank(
        "money heist",
        [
            candidate(money_heist, "la casa de papel"),
            candidate(money_heist, "money heist", is_primary=False),
        ],
    )
    assert len(ranked) == 1
    assert ranked[0].matched_text == "money heist"
    assert ranked[0].similarity == 100


def test_series_matches_any_year_it_was_running() -> None:
    crown = make_title("tt4786824", "The Crown", year=2016, votes=250_000, type_="tvSeries")
    crown = replace(crown, end_year=2023)
    for shown_year in (2016, 2020, 2023):
        match = choose("the crown", [candidate(crown)], year=shown_year)
        assert match is not None, shown_year
        assert match.similarity == 100
    assert choose("the crown", [candidate(crown)], year=2010) is None


def test_ongoing_series_has_no_end_year() -> None:
    ongoing = make_title("tt1", "Ongoing Show", year=2019, type_="tvSeries")
    match = choose("ongoing show", [candidate(ongoing)], year=2026)
    assert match is not None
    assert match.similarity == 100


def test_primary_name_beats_another_titles_alias() -> None:
    fast_2009 = make_title("tt1013752", "Fast & Furious", year=2009, votes=343_000)
    fast_2001 = make_title("tt0232500", "The Fast and the Furious", year=2001, votes=470_000)
    match = choose(
        "fast and furious",
        [candidate(fast_2001, "fast and furious", is_primary=False), candidate(fast_2009)],
    )
    assert match is not None
    assert match.title is fast_2009


LOVE_FILM = make_title("tt3774694", "Love", year=2015, votes=60_000, type_="movie")
LOVE_SERIES = make_title("tt4061080", "Love", year=2016, votes=40_000, type_="tvSeries")


def test_kind_hint_picks_the_series_over_a_more_popular_film() -> None:
    cands = [candidate(LOVE_FILM), candidate(LOVE_SERIES)]
    assert choose("love", cands) is not None and choose("love", cands).title == LOVE_FILM  # type: ignore[union-attr]
    match = choose("love", cands, kind="series")
    assert match is not None and match.title == LOVE_SERIES


def test_kind_mismatch_rejects_the_only_candidate() -> None:
    assert choose("love", [candidate(LOVE_FILM)], kind="series") is None


def test_tv_movie_counts_as_a_movie_and_miniseries_as_a_series() -> None:
    tv_movie = make_title("tt1", "Love", type_="tvMovie")
    mini = make_title("tt2", "Love", type_="tvMiniSeries")
    assert choose("love", [candidate(tv_movie)], kind="movie") is not None
    assert choose("love", [candidate(mini)], kind="series") is not None
