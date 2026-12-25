from trendradar.adapters.wayback_tiktok import parse_creative_center
from trendradar.adapters.wayback_x import parse_trends24
from trendradar.records import normalize_topic, parse_count
from trendradar.score import phase_for, period_key


TRENDS_HTML = """
<div class=trend-card>
  <h5 class=trend-card__time data-timestamp=1718437349.0>15-06-2024 07:42:29</h5>
  <ol class=trend-card__list>
    <li><a href="https://twitter.com/search?q=%23tool">#tool</a><br><span class=tweet-count>20K</span></li>
    <li><a href="https://twitter.com/search?q=Celtics">Celtics</a><br><span class=tweet-count>174K</span></li>
    <li><a href="https://twitter.com/search?q=%22Game+5%22">Game 5</a><br><span class=tweet-count>90K</span></li>
  </ol>
</div>
"""

TIKTOK_HTML = """
<script id="__NEXT_DATA__" type="application/json">
{"props":{"pageProps":{"list":[{"rank":1,"hashtagName":"sabrinacarpenter","videoViews":10,"publishCnt":2,"countryInfo":{"id":"ALL"}}]}}}
</script>
"""


NEW_TRENDS_HTML = """
<ol class=trend-card__list>
  <li><span class=trend-name><a href="https://twitter.com/search?q=Celtics" class=trend-link>Celtics</a><span class=tweet-count data-count=174000>174K</span></span></li>
  <li><span class=trend-name><a href="https://twitter.com/search?q=%22Game+5%22" class=trend-link>Game 5</a><span class=tweet-count data-count=148000>148K</span></span></li>
</ol>
"""


def test_parse_trends24_reads_latest_card():
    items = parse_trends24(TRENDS_HTML)
    assert [item["topic"] for item in items] == ["#tool", "Celtics", "Game 5"]
    assert items[1]["tweets"] == 174000


def test_parse_trends24_reads_newer_markup():
    items = parse_trends24(NEW_TRENDS_HTML)
    assert [item["topic"] for item in items] == ["Celtics", "Game 5"]
    assert items[0]["tweets"] == 174000


def test_parse_creative_center():
    items = parse_creative_center(TIKTOK_HTML)
    assert items[0]["hashtagName"] == "sabrinacarpenter"


def test_normalize_and_counts():
    assert normalize_topic("#Game 5") == "game 5"
    assert parse_count("5.6M") == 5_600_000


def test_period_and_phase():
    assert period_key("2024-06-15", "month") == "2024-06"
    assert period_key("2024-06-15", "year") == "2024"
    assert phase_for([1.0, 1.2, 1.4]) == "peak"
    assert phase_for([1.4, 1.0, 1.15]) == "rising"
    assert phase_for([1.4, 1.0]) == "declining"
