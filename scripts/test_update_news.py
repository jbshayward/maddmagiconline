#!/usr/bin/env python3
"""Parser tests for the news update. No network."""

import json
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_news as news

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 11)

ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Example</title>
  <entry>
    <title>Doomsdrop preview</title>
    <link rel="alternate" href="https://example.com/doomsdrop"/>
    <published>2026-12-10T15:00:00Z</published>
    <summary>A &amp; B talked about the drop.</summary>
  </entry>
</feed>
"""

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <title>MTGGoldfish</title>
  <item>
    <title>Weekly Update</title>
    <link>https://www.mtggoldfish.com/articles/weekly</link>
    <pubDate>Thu, 10 Dec 2026 16:00:00 GMT</pubDate>
    <description>&lt;p&gt;Pioneer bans and a new drop.&lt;/p&gt;</description>
  </item>
</channel></rss>
"""

WIZARDS = """
<a href="/en/news/announcements">Announcements</a>
<a href="/en/news/announcements/chaos-vault-the-zeta-set-puts-the-playtest-in-your-hands">
  Chaos Vault: The Zeta Set Puts the Playtest in Your Hands
</a>
<a href="/en/news/mtg-arena">MTG Arena</a>
<a href="https://magic.wizards.com/en/products/marvel/marvel-darkhold-destiny"> Marvel Darkhold Destiny</a>
<a href="/en/products/card-set-archive">Archive</a>
<a href="/en/products/nauctis-the-sunken-realm">Nauctis: The Sunken Realm</a>
"""

STORE = """
<img alt="Secret Lair logo" />
<img alt="Doomsdrop" />
<img alt="My Arrakis, My Superdrop" />
<img alt="{{ product.title }}" />
<img alt="Fresh Drop Name" />
"""


class ParseTests(unittest.TestCase):
    def test_atom_and_rss(self):
        atom = news.parse_feed(ATOM, "Example", "example")
        self.assertEqual(atom[0]["url"], "https://example.com/doomsdrop")
        self.assertEqual(atom[0]["published"], "2026-12-10T15:00:00Z")
        self.assertIn("A & B", atom[0]["summary"])
        rss = news.parse_feed(RSS, "MTGGoldfish", "mtggoldfish")
        self.assertEqual(rss[0]["title"], "Weekly Update")
        self.assertIn("Pioneer bans", rss[0]["summary"])
        self.assertTrue(rss[0]["published"].startswith("2026-12-10"))
        podcast = """<?xml version="1.0"?><rss version="2.0"><channel><item>
          <title>Gift Guide | 779</title>
          <pubDate>Thu, 10 Dec 2026 19:00:00 -0000</pubDate>
          <enclosure url="https://traffic.example/episode.mp3" type="audio/mpeg"/>
          <description>A Commander gift guide.</description>
        </item></channel></rss>"""
        episode = news.parse_feed(podcast, "The Command Zone", "command-zone")
        self.assertEqual(episode[0]["url"], "https://traffic.example/episode.mp3")

    def test_wizards_links_skip_section_indexes(self):
        articles = news.parse_wizards_articles(WIZARDS)
        self.assertEqual(
            [item["path"] for item in articles],
            ["/en/news/announcements/chaos-vault-the-zeta-set-puts-the-playtest-in-your-hands"],
        )
        products = news.parse_product_links(WIZARDS)
        paths = [item["path"] for item in products]
        self.assertIn("/en/products/marvel/marvel-darkhold-destiny", paths)
        self.assertIn("/en/products/nauctis-the-sunken-realm", paths)
        self.assertNotIn("/en/products/card-set-archive", paths)

    def test_product_names_and_release_dates(self):
        self.assertEqual(
            news.clean_product_name(
                "Magic: The Gathering | Marvel: Darkhold Destiny Preorder Now!",
                "Marvel Darkhold Destiny",
            ),
            "Marvel: Darkhold Destiny",
        )
        self.assertEqual(
            news.clean_product_name("ZHALFIR | MAGIC: THE GATHERING", "Zhalfir"),
            "Zhalfir",
        )
        self.assertEqual(
            news.clean_product_name(
                "Nauctis: The Sunken Realm | Magic: The Gathering Preorder Now!",
                "Nauctis: The Sunken Realm",
            ),
            "Nauctis: The Sunken Realm",
        )
        self.assertEqual(news.parse_release_date("<p>Release Date: April 9, 2027</p>"), date(2027, 4, 9))
        self.assertEqual(news.parse_release_date("Release Date: OCTOBER 1, 2027"), date(2027, 10, 1))
        self.assertIsNone(news.parse_release_date("No date here"))

    def test_secret_lair_banners_skip_chrome(self):
        self.assertEqual(
            news.parse_secret_lair_alts(STORE),
            ["Doomsdrop", "My Arrakis, My Superdrop", "Fresh Drop Name"],
        )

    def test_scryfall_keeps_future_parent_sets_only(self):
        payload = {
            "data": [
                {"name": "Star Trek", "code": "trk", "set_type": "expansion", "released_at": "2026-11-13", "parent_set_code": None},
                {"name": "Nauctis: The Sunken Realm", "code": "nau", "set_type": "expansion", "released_at": "2027-02-05", "parent_set_code": None},
                {"name": "Nauctis Commander", "code": "nac", "set_type": "commander", "released_at": "2027-02-05", "parent_set_code": "nau"},
                {"name": "Marvel: Darkhold Destiny", "code": "mdd", "set_type": "expansion", "released_at": "2027-04-09", "parent_set_code": None},
                {"name": "Alchemy Extra", "code": "yxx", "set_type": "alchemy", "digital": True, "released_at": "2027-03-01", "parent_set_code": None},
            ]
        }
        drops = news.scryfall_drops(payload, "Scryfall", TODAY)
        names = [drop["name"] for drop in drops]
        self.assertEqual(names, ["Nauctis: The Sunken Realm", "Marvel: Darkhold Destiny"])
        self.assertTrue(all(drop["url"].startswith("https://scryfall.com/sets/") for drop in drops))

    def test_doomsdrop_record_has_no_invented_price_or_time(self):
        announced = json.loads((ROOT / "data" / "announced-drops.json").read_text())
        dooms = announced[0]
        self.assertEqual(dooms["date"], "2026-12-16")
        self.assertIn("Doomsdrop arrives December 16", dooms["summary"])
        self.assertIn("does not name a year", dooms["summary"])
        blob = json.dumps(dooms)
        self.assertNotIn("$", blob)
        self.assertNotIn("9 a.m.", blob.lower())
        self.assertNotIn("17:00", blob)
        self.assertTrue(news.announcement_text_ok(
            '{"html":"Doomsdrop arrives December 16."}',
            dooms["verify_contains"],
        ))
        self.assertFalse(news.announcement_text_ok('{"html":"something else"}', dooms["verify_contains"]))

    def test_tweet_without_a_year_does_not_become_a_dated_drop(self):
        item = {
            "title": "Doomsdrop arrives December 16",
            "summary": "Some thrones are earned. Doomsdrop arrives December 16.",
            "url": "https://x.com/MTGSecretLair/status/1",
            "published": "2026-12-01T00:00:00Z",
            "links": [],
        }
        self.assertIsNone(news.explicit_year_drop(item))
        item["summary"] = "The next drop arrives January 20, 2027."
        dated = news.explicit_year_drop(item)
        self.assertEqual(dated["date"], "2027-01-20")

    def test_failed_source_keeps_previous_items(self):
        previous = {
            "news": [
                {
                    "title": "Old Goldfish",
                    "url": "https://www.mtggoldfish.com/articles/old",
                    "source": "MTGGoldfish",
                    "source_id": "mtggoldfish",
                    "published": "2026-12-09T00:00:00Z",
                    "summary": "Still here",
                    "kind": "article",
                    "links": [],
                }
            ],
            "drops": [],
        }
        payload = news.build_feed(
            previous,
            raw_news=[],
            raw_drops=[],
            statuses=[{"id": "mtggoldfish", "name": "MTGGoldfish", "ok": False, "detail": "timeout"}],
            today=TODAY,
        )
        self.assertEqual(payload["news"][0]["title"], "Old Goldfish")

    def test_choose_news_pins_drops_and_one_item_per_source(self):
        items = [
            {"kind": "drop", "url": "https://x.com/1", "source_id": "announced", "published": "2026-12-01T00:00:00Z", "title": "Doomsdrop"},
            {"kind": "article", "url": "https://wizards.example/a", "source_id": "wizards-news", "published": "2026-12-10T00:00:00Z", "title": "W1"},
            {"kind": "article", "url": "https://wizards.example/b", "source_id": "wizards-news", "published": "2026-12-09T00:00:00Z", "title": "W2"},
            {"kind": "article", "url": "https://goldfish.example/1", "source_id": "mtggoldfish", "published": "2026-12-10T00:00:00Z", "title": "G1"},
            {"kind": "article", "url": "https://goldfish.example/2", "source_id": "mtggoldfish", "published": "2026-12-08T00:00:00Z", "title": "G2"},
            {"kind": "video", "url": "https://youtube.com/1", "source_id": "tolarian", "published": "2026-12-11T00:00:00Z", "title": "TCC"},
        ]
        chosen = news.choose_news(items, limit=5)
        self.assertEqual(chosen[0]["title"], "Doomsdrop")
        sources = [item["source_id"] for item in chosen]
        self.assertIn("wizards-news", sources)
        self.assertIn("tolarian", sources)
        self.assertEqual(sources.count("mtggoldfish"), 1)

    def test_soonest_future_drop_is_highlighted_and_home_list_is_short(self):
        drops = [
            news.product_drop("Nauctis: The Sunken Realm", date(2027, 2, 5), "https://magic.wizards.com/en/products/nauctis-the-sunken-realm"),
            news.product_drop("Marvel: Darkhold Destiny", date(2027, 4, 9), "https://magic.wizards.com/en/products/marvel/marvel-darkhold-destiny"),
            {
                "id": "doomsdrop-2026-12-16",
                "name": "Marvel: Doomsdrop",
                "date": "2026-12-16",
                "source": "MTG Secret Lair",
                "source_id": "announced",
                "kind": "secret-lair",
                "url": "https://x.com/MTGSecretLair/status/2127809953536548925",
                "summary": "Arrives December 16.",
                "date_line": "Marvel: Doomsdrop arrives December 16.",
                "links": [{"label": "MTG Secret Lair on X", "url": "https://x.com/MTGSecretLair/status/2127809953536548925"}],
            },
        ]
        merged = news.merge_drops(drops, TODAY)
        highlighted = [drop["name"] for drop in merged if drop["highlight"]]
        self.assertEqual(highlighted, ["Marvel: Doomsdrop"])
        home = news.home_dates(merged, TODAY)
        self.assertEqual([row["name"] for row in home], ["Marvel: Doomsdrop"])
        self.assertTrue(merged[1]["links"])  # Nauctis keeps its product link

    def test_same_set_from_scryfall_and_wizards_merges(self):
        product = news.product_drop("Marvel: Darkhold Destiny", date(2027, 4, 9), "https://magic.wizards.com/en/products/marvel/marvel-darkhold-destiny")
        scry = news.scryfall_drops(
            {"data": [{"name": "Marvel: Darkhold Destiny", "code": "mdd", "set_type": "expansion", "released_at": "2027-04-09", "parent_set_code": None}]},
            "Scryfall",
            TODAY,
        )[0]
        merged = news.merge_drops([scry, product], TODAY)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["source"], "Wizards of the Coast")
        labels = [link["label"] for link in merged[0]["links"]]
        self.assertIn("Wizards product page", labels)
        self.assertIn("Scryfall", labels)

    def test_missing_x_token_is_reported_not_faked(self):
        items, status = news.fetch_x_posts("")
        self.assertEqual(items, [])
        self.assertFalse(status["ok"])
        self.assertIn("X_API_BEARER_TOKEN", status["detail"])

    def test_tab_order_stays_with_the_open_nav_pr(self):
        import re
        html = (ROOT / "index.html").read_text()
        labels = re.findall(r'class="tab"[^>]*>([^<]+)</button>', html)
        self.assertEqual(
            labels,
            ["News", "Playtester", "Upload", "Decks", "Rules", "Discussion", "Drops"],
        )
        self.assertIn('src="assets/daily-feed.js"', html)


if __name__ == "__main__":
    unittest.main()
