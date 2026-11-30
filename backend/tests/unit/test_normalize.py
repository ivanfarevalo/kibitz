import pytest

from kibitz.domain.normalize import normalize


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Breaking Bad", "breaking bad"),
        ("BREAKING   BAD", "breaking bad"),
        ("  Stranger Things\n", "stranger things"),
        ("Grey's Anatomy", "greys anatomy"),
        ("Grey’s Anatomy", "greys anatomy"),  # curly apostrophe  # noqa: RUF001
        ("Fast & Furious", "fast and furious"),
        ("Amélie", "amelie"),
        ("Pokémon: Detective Pikachu", "pokemon detective pikachu"),
        ("Spider-Man: Into the Spider-Verse", "spider man into the spider verse"),
        ("Mission: Impossible - Dead Reckoning", "mission impossible dead reckoning"),
        ("Borgen — Power & Glory", "borgen power and glory"),
        ("Søren", "soren"),
        ("WALL·E", "wall e"),
        ("Se7en", "se7en"),
        ("9-1-1", "9 1 1"),
        ("¡Three Amigos!", "three amigos"),
        ("", ""),
        ("!!!", ""),
        ("千と千尋の神隠し", ""),  # non-Latin titles are out of scope for v1
    ],
)
def test_normalize(raw: str, expected: str) -> None:
    assert normalize(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["Grey's Anatomy", "Fast & Furious", "Amélie", "WALL·E", "  a  b  ", "Æon Flux", "x&y"],
)
def test_normalize_is_idempotent(raw: str) -> None:
    once = normalize(raw)
    assert normalize(once) == once


def test_output_alphabet() -> None:
    out = normalize("Ça va? Ôlà! Ñandú & Co. (2024) — #1 «hit»")
    assert set(out) <= set("abcdefghijklmnopqrstuvwxyz0123456789 ")
    assert "  " not in out
    assert out == out.strip()
