import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from showfinder import calendar, cli, config, newsletter, pipeline
from showfinder.areas import assign_area, load_areas
from showfinder.config import Artist, Genres
from showfinder.models import Event, norm
from showfinder.scoring import Scorer
from showfinder.sources import ical, jsonld, thelist
from showfinder.state import Cache

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 1)

THELIST_HTML = """<html><body>
<a href="by-date.1.html">Dec 7 - Dec 13</a>
<ul>
<li><a name="Tue_Dec_1"><b>tue dec 1</b></a>
<ul>
<li><a href="by-club.3.html#Bottom"><b>Bottom of the Hill, S.F.</b></a>
 <a href="by-band.0.html#Bikini">Bikini Kill</a>, <a href="by-band.7.html#Opener">Some Opener</a>
 a/a $25 7pm/8pm **
<li><a href="by-club.1.html#Gilman"><b>924 Gilman Street, Berkeley</b></a>
 <a href="by-band.2.html#X">Crust Band</a> a/a $10 8pm
</ul>
<li><a name="Fri_Jan_8"><b>fri jan 8</b></a>
<ul>
<li><a href="by-club.4.html#Catalyst"><b>Catalyst, Santa Cruz</b></a>
 <a href="by-band.3.html#Heavy">The Heavy</a> 21+ $30 9pm
<li><a href="by-club.9.html#Ace"><b>Ace of Spades, Sacramento</b></a>
 <a href="by-band.5.html#MH">Machine Head</a> 8pm
</ul>
</ul></body></html>"""

SONGKICK_HTML = """<html><head>
<script type="application/ld+json">[{"@context":"http://schema.org","@type":"MusicEvent",
"name":"Dirtwire at The Independent","startDate":"2026-12-12T20:00:00",
"url":"https://www.songkick.com/concerts/1",
"location":{"@type":"Place","name":"The Independent","address":{"addressLocality":"San Francisco",
"addressRegion":"CA","addressCountry":"US"},"geo":{"latitude":37.775,"longitude":-122.437}},
"performer":[{"@type":"MusicGroup","name":"Dirtwire"},{"@type":"MusicGroup","name":"Desert Dwellers"}]}]</script>
<script type="application/ld+json">{"@type":"MusicEvent","name":"Turisas","startDate":"2027-02-02",
"location":{"name":"Tavastia","address":{"addressLocality":"Helsinki","addressCountry":"Finland"}},
"performer":{"name":"Turisas"}}</script>
</head><body></body></html>"""

ICS = "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;TZID=America/Los_Angeles:20261204T210000\r\n" \
      "SUMMARY:Friday Salsa Social\\, live band\r\nLOCATION:Cafe Cocomo\\, 650 Indiana St\r\n" \
      "END:VEVENT\r\nEND:VCALENDAR\r\n"


class FakeLastFM:
    enabled = True
    cache_days = 30

    def __init__(self):
        self.cache = Cache(Path("/nonexistent/cache.json"))

    def similar(self, artist, limit=100):
        return {"desert dwellers": 0.9, "crust band": 0.2} if artist == "Dirtwire" else {}

    def tags(self, artist):
        return {"desert dwellers": {"psybient": 1.0, "electronic": 0.6}}.get(norm(artist), {})


def make_scorer(artists, genres=None):
    return Scorer(artists=artists, genres=genres or Genres(), lastfm=FakeLastFM(),
                  weights={"similarity": 60, "genre": 35, "dislike": 40, "cobill": 25},
                  salsa_keywords=["salsa", "bachata"], salsa_venues=["Cafe Cocomo"])


def test_norm():
    assert norm("The Cat Empire") == "cat empire"
    assert norm("Luiz Bonfá") == "luiz bonfa"
    assert norm("This Way To The Egress") == norm("This Way to the Egress")


def test_thelist_parse():
    events = thelist.parse_page(THELIST_HTML, TODAY)
    assert len(events) == 4
    bk = events[0]
    assert bk.date == date(2026, 12, 1)
    assert bk.venue == "Bottom of the Hill" and bk.city == "S.F."
    assert bk.performers == ["Bikini Kill", "Some Opener"]
    assert "a/a $25" in bk.details and bk.time.startswith("7pm")
    assert events[2].date == date(2027, 1, 8)  # year rolls over


def test_jsonld_parse():
    events = jsonld.parse(SONGKICK_HTML, "songkick")
    assert [e.headliner for e in events] == ["Dirtwire", "Turisas"]
    assert events[0].city == "San Francisco" and events[0].time == "20:00" and events[0].lat == 37.775
    assert events[1].country == "Finland"


def test_ical_parse():
    events = ical.parse(ICS, {"name": "cocomo", "category": "salsa", "city": "San Francisco"})
    assert len(events) == 1
    e = events[0]
    assert e.title == "Friday Salsa Social, live band" and e.venue == "Cafe Cocomo"
    assert e.time == "21:00" and "salsa" in e.tags


def test_areas():
    settings = config.load(ROOT)
    areas = load_areas(settings["areas"])
    tagged = [Artist("Turisas", tags=["anywhere"])]
    sf = Event(date=TODAY, venue="X", city="S.F.")
    sac = Event(date=TODAY, venue="Y", city="Sacramento")
    geo = Event(date=TODAY, venue="Z", lat=37.33, lon=-121.89)  # San Jose, no city
    assert assign_area(sf, [], areas) == "bay"
    assert assign_area(sac, [], areas) is None
    assert assign_area(sac, tagged, areas) == "anywhere"
    assert assign_area(sf, tagged, areas) == "bay"
    assert assign_area(geo, [], areas) == "bay"


def test_scoring_similarity_genre_and_salsa():
    artists = [Artist("Dirtwire")]
    s = make_scorer(artists, Genres(like={"psybient": 1.0}))
    s.build_similarity()
    ev = Event(date=TODAY, venue="Rickshaw Stop", city="SF", performers=["Desert Dwellers"])
    score, reasons, salsa = s.score_event(ev)
    assert score == pytest.approx(60 * 0.9 + 35 * 1.0)
    assert "similar to Dirtwire (90%)" in reasons[0] and "psybient" in reasons[0]
    assert not salsa
    salsa_ev = Event(date=TODAY, venue="Cafe Cocomo", city="SF", title="Thursday night")
    assert s.score_event(salsa_ev)[2]


def test_scoring_dislike():
    s = make_scorer([Artist("Dirtwire")], Genres(dislike={"electronic": 1.0}))
    s.build_similarity()
    ev = Event(date=TODAY, venue="V", city="SF", performers=["Desert Dwellers"])
    score, reasons, _ = s.score_event(ev)
    assert score == pytest.approx(54 - 40 * 0.6)


def test_merge_and_classify(tmp_path):
    settings = config.load(ROOT)
    settings.artists = [Artist("Bikini Kill"), Artist("Dirtwire"), Artist("Turisas", tags=["anywhere"]),
                        Artist("Machine Head")]
    scorer = make_scorer(settings.artists)
    scorer.build_similarity()
    raw = thelist.parse_page(THELIST_HTML, TODAY) + jsonld.parse(SONGKICK_HTML, "songkick") + \
        ical.parse(ICS, {"name": "cocomo", "category": "salsa", "city": "San Francisco"})
    dup = jsonld.parse(SONGKICK_HTML, "songkick")[0]
    dup.sources = ["bandsintown"]
    merged = pipeline.merge(raw + [dup])
    assert len(merged) == len(raw)
    from showfinder.state import State
    state = State(tmp_path / "state.json")
    events = pipeline.classify(merged, settings, scorer, state, TODAY)
    by = {(e.headliner, e.category, e.area) for e in events}
    assert ("Bikini Kill", "following", "bay") in by
    assert ("Dirtwire", "following", "bay") in by
    assert ("Turisas", "following", "anywhere") in by          # tagged → kept in Helsinki
    assert not any(e.headliner == "Machine Head" for e in events)  # untagged, Sacramento → dropped
    assert any(e.category == "salsa" for e in events)
    assert not any(e.headliner == "Crust Band" for e in events)  # 0.2*60 = 12 < min score
    dw = next(e for e in events if e.headliner == "Dirtwire")
    assert set(dw.sources) == {"songkick", "bandsintown"}
    # Desert Dwellers opens for Dirtwire, so their own headline show gets a co-bill boost.
    assert scorer.cobill["desert dwellers"] == {"Dirtwire"}


def test_calendar_render():
    assert calendar.parse_time("7pm/8pm") == (19, 0)
    assert calendar.parse_time("8/9pm") == (20, 0)
    assert calendar.parse_time("20:00") == (20, 0)
    assert calendar.parse_time("12:30") == (12, 30)
    e = Event(date=TODAY, venue="Bottom of the Hill", city="S.F.", performers=["Bikini Kill"], time="8pm",
              category="following", area="bay", followed=["Bikini Kill"], sources=["thelist"])
    far = Event(date=TODAY, venue="Tavastia", city="Helsinki", performers=["Turisas"],
                category="following", area="anywhere", followed=["Turisas"], sources=["songkick"])
    ics = calendar.render([e, far], "Test")
    assert "DTSTART;TZID=America/Los_Angeles:20261201T200000" in ics
    assert "DTSTART;VALUE=DATE:20261201" in ics
    assert "SUMMARY:★ Bikini Kill @ Bottom of the Hill" in ics
    assert all(len(l.encode()) <= 75 for l in ics.split("\r\n"))


def test_newsletter_due():
    tz = ZoneInfo("America/Los_Angeles")
    cfg = {"day": "tuesday", "hour": 18}
    assert cli.newsletter_due(datetime(2026, 12, 1, 18, 2, tzinfo=tz), cfg, "")
    assert not cli.newsletter_due(datetime(2026, 12, 1, 17, 2, tzinfo=tz), cfg, "")
    assert not cli.newsletter_due(datetime(2026, 12, 1, 19, 2, tzinfo=tz), cfg, "2026-12-01")
    assert not cli.newsletter_due(datetime(2026, 12, 2, 18, 2, tzinfo=tz), cfg, "")


def test_newsletter_sections():
    e1 = Event(date=TODAY, venue="V", city="SF", performers=["A"], category="following", area="bay",
               followed=["A"], first_seen="2026-11-20")
    e2 = Event(date=date(2027, 3, 1), venue="V", city="SF", performers=["B"], category="following", area="bay",
               followed=["B"], first_seen="2026-11-30")
    e3 = Event(date=date(2026, 12, 5), venue="V", city="SF", performers=["C"], category="discover", area="bay",
               score=50, reasons=["C: similar to A (80%)"], first_seen="2026-11-30")
    secs = {s.title: s.events for s in newsletter.build_sections([e1, e2, e3], TODAY, {}, "2026-11-24")}
    assert secs["This week & next"] == [e1]
    assert secs["Just announced"] == [e2]
    assert secs["You might like"] == [e3]
    html = newsletter.render_html(list(newsletter.build_sections([e1, e2, e3], TODAY, {}, "2026-11-24")),
                                  TODAY, {"title": "T"}, {}, "2026-11-24")
    assert "similar to A (80%)" in html and "NEW" in html


def test_import_artists(tmp_path):
    (tmp_path / "artists.yaml").write_text("# header\n\nartists:\n- name: The Heavy\n  tags: [anywhere]\n")
    src = tmp_path / "list.txt"
    src.write_text("Heavy\nNew Band\n")
    cli.main(["--root", str(tmp_path), "import-artists", str(src)])
    out = (tmp_path / "artists.yaml").read_text()
    assert out.startswith("# header")
    arts = config.load_artists(tmp_path / "artists.yaml")
    assert [a.name for a in arts] == ["The Heavy", "New Band"] or [a.name for a in arts] == ["New Band", "The Heavy"]
    assert next(a for a in arts if a.name == "The Heavy").tags == ["anywhere"]
