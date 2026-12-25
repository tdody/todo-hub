import pytest

from todohub import places


@pytest.mark.parametrize("typed, place", [
    ("Burlington, VT", "Burlington, VT"),
    ("burlington vermont", "Burlington, VT"),
    ("Burlington, VT, USA", "Burlington, VT"),
    ("Springfield, Illinois", "Springfield, IL"),
    ("New York", "New York City, NY"),
    ("New York, NY", "New York City, NY"),
    ("Washington DC", "Washington, DC"),
    ("St Paul, MN", "Saint Paul, MN"),
    ("Paris", "Paris, France"),                     # the one with the most people
    ("Paris, TX", "Paris, TX"),
    ("London, UK", "London, United Kingdom"),
    ("zurich", "Zürich, Switzerland"),
    ("Toronto, Ontario", "Toronto, Canada"),
])
def test_a_typed_city_is_found(typed, place):
    assert places.find(typed)["place"] == place


@pytest.mark.parametrize("typed", ["Nowhereville", "Paris, VT", "", " , ", "no such town at all"])
def test_a_city_that_is_not_in_the_list(typed):
    assert places.find(typed) is None
