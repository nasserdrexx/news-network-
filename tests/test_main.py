import io
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

import main


class EntertainmentPulseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        main.setup_database.__globals__["DATABASE"] = (
            self.temp_dir.name + "/news.db"
        )
        self.database = main.setup_database()

    def tearDown(self):
        self.database.close()
        self.temp_dir.cleanup()

    def test_official_logo_assets_exist_and_are_valid(self):
        with open(main.LOGO_PATH, "rb") as logo_file:
            logo_data = logo_file.read()
        with open(main.WATERMARK_PATH, "rb") as watermark_file:
            watermark_data = watermark_file.read()
        with open("assets/entertainment-pulse-logo.svg") as svg_file:
            svg = svg_file.read()

        self.assertEqual(main.validate_image(logo_data), (512, 512))
        self.assertEqual(
            main.validate_image(watermark_data), (512, 512)
        )
        self.assertIn("Entertainment Pulse", svg)
        self.assertNotIn("NEWS NETWORK", svg)

    def test_message_has_entertainment_formatting_and_link(self):
        message = main.make_message(
            "Celebrity",
            "Singer announces a new album",
            "Example Entertainment",
            "The singer confirmed the album and release date.",
            "https://example.com/article",
            "CELEBRITY NEWS"
        )

        self.assertIn("<b>ENTERTAINMENT PULSE</b>", message)
        self.assertIn("<b>CELEBRITY NEWS</b>", message)
        self.assertIn("<b>Why this is important</b>", message)
        self.assertIn("For more details, tap below.", message)
        self.assertIn('>Read more</a>', message)
        self.assertNotIn("Why it matters", message)
        self.assertNotIn("Read full story", message)
        self.assertLessEqual(len(message), 1024)

    def test_entertainment_relevance_and_rumor_filtering(self):
        self.assertTrue(main.is_entertainment_story(
            "Ugandan singer announces a new album"
        ))
        self.assertFalse(main.is_entertainment_story(
            "Government announces a new budget"
        ))
        self.assertTrue(main.is_rumor_story(
            "Celebrity unconfirmed relationship rumor"
        ))

    def test_story_classification(self):
        self.assertEqual(
            main.classify_story(
                "Breaking: singer announces surprise album",
                "Confirmed details"
            ),
            "BREAKING ENTERTAINMENT NEWS"
        )
        self.assertEqual(
            main.classify_story(
                "Actor announces engagement",
                "The couple confirmed the news"
            ),
            "CELEBRITY NEWS"
        )
        self.assertEqual(
            main.classify_story(
                "Designer presents a red-carpet outfit",
                "Fashion event"
            ),
            "FASHION UPDATE"
        )
        self.assertEqual(
            main.classify_story(
                "Series receives a new release date",
                "The show returns"
            ),
            "ENTERTAINMENT UPDATE"
        )

    def test_informative_summary(self):
        summary = main.make_summary(
            "Ugandan singer releases new album",
            "Example Entertainment",
            "The singer confirmed the album today.",
            "The release includes twelve songs. "
            "A concert tour begins next month."
        )

        self.assertIn("confirmed the album", summary)
        self.assertIn("twelve songs", summary)
        self.assertIn("concert tour", summary)

    def test_fashion_summary(self):
        summary = main.make_summary(
            "Designer unveils a fashion-week collection",
            "Example Fashion",
            "The designer presented the collection today.",
            "The runway featured bold colors and new silhouettes. "
            "The collection will reach stores this season."
        )

        self.assertIn("presented the collection", summary)
        self.assertIn("bold colors", summary)
        self.assertIn("stores this season", summary)

    def test_article_text_extraction(self):
        text = main.extract_article_text(
            "<html><body><article><p>Confirmed facts."
            "</p><p>Next steps were announced.</p>"
            "<script>Ignored text.</script></article></body></html>"
        )
        self.assertIn("Confirmed facts", text)
        self.assertIn("Next steps", text)
        self.assertNotIn("Ignored text", text)

    def test_html_image_priority(self):
        page = (
            '<meta name="twitter:image" content="/twitter.jpg">'
            '<meta property="og:image" content="/story.jpg">'
            '<img src="/fallback.jpg">'
        )
        images = main.extract_html_images(
            page, "https://example.com/article"
        )

        self.assertEqual(images, [
            "https://example.com/story.jpg",
            "https://example.com/twitter.jpg",
            "https://example.com/fallback.jpg"
        ])

    def test_article_page_image_precedes_feed_image(self):
        entry = {
            "link": "https://example.com/article",
            "media_content": [{"url": "https://example.com/feed.jpg"}]
        }

        with patch.object(
            main,
            "fetch_article_html",
            return_value=(
                '<meta property="og:image" '
                'content="/original-story.jpg">'
            )
        ):
            photo, _ = main.get_article_data(entry)

        self.assertEqual(
            photo, "https://example.com/original-story.jpg"
        )

    def test_branded_photo_preserves_dimensions(self):
        source = Image.new("RGB", (640, 480), "#335577")
        source_buffer = io.BytesIO()
        source.save(source_buffer, format="JPEG")

        with open(main.WATERMARK_PATH, "rb") as watermark_file:
            watermark_data = watermark_file.read()

        branded, image_format = main.brand_photo(
            source_buffer.getvalue(), watermark_data
        )
        self.assertEqual(image_format, "jpg")

        with Image.open(io.BytesIO(branded)) as result:
            self.assertEqual(result.size, (640, 480))

    def test_logo_fallback_and_text_recovery(self):
        calls = []

        def fake_request(method, data, files=None):
            calls.append((method, data, files))
            if method == "sendPhoto":
                raise RuntimeError("photo rejected")
            return {"ok": True}

        with patch.object(main, "telegram_request", fake_request):
            with patch.object(
                main, "load_logo", return_value=b"logo"
            ):
                with patch.object(
                    main,
                    "prepare_story_image",
                    return_value=(b"image", "jpg")
                ):
                    success = main.send_story(
                        "Celebrity",
                        "Singer announces album",
                        "Example Entertainment",
                        "The singer confirmed the album.",
                        "https://example.com/article",
                        "https://example.com/photo.jpg"
                    )

        self.assertTrue(success)
        self.assertEqual(
            [call[0] for call in calls],
            ["sendPhoto", "sendPhoto", "sendMessage"]
        )

    def test_logo_fallback_when_photo_is_unavailable(self):
        calls = []

        def fake_request(method, data, files=None):
            calls.append((method, data, files))
            return {"ok": True}

        with patch.object(main, "telegram_request", fake_request):
            with patch.object(
                main, "load_logo", return_value=b"logo"
            ):
                success = main.send_story(
                    "Fashion",
                    "Designer presents new collection",
                    "Example Fashion",
                    "The collection debuted at a fashion event.",
                    "https://example.com/article",
                    None
                )

        self.assertTrue(success)
        self.assertEqual(calls[0][0], "sendPhoto")
        self.assertIn("Read more", calls[0][1]["caption"])

    def test_collect_entertainment_publishes_individual_stories(self):
        entries = [
            SimpleNamespace(
                link="https://example.com/a",
                title="Ugandan singer releases album"
            ),
            SimpleNamespace(
                link="https://example.com/b",
                title="Actor attends a film premiere"
            )
        ]

        def fake_parse(_url):
            return SimpleNamespace(entries=entries)

        def fake_candidate(entry, category, feed_name):
            return {
                "category": category,
                "title": entry.title,
                "source": feed_name,
                "summary": "The entertainment update was confirmed.",
                "article_text": "",
                "link": entry.link,
                "photo": None,
                "story_type": "CELEBRITY NEWS",
            }

        sent = []
        with patch.object(main, "MAX_PER_FEED", 2):
            with patch.object(main, "SOURCES", {
                "A": ("Uganda", "https://example.com/feed-a")
            }):
                with patch.object(main.feedparser, "parse", fake_parse):
                    with patch.object(
                        main, "build_candidate", fake_candidate
                    ):
                        with patch.object(
                            main,
                            "send_story",
                            side_effect=lambda *args:
                                sent.append(args) or True
                        ):
                            stories = main.collect_entertainment(
                                self.database
                            )

        self.assertEqual(len(stories), 2)
        self.assertEqual(len(sent), 2)
        self.assertTrue(main.already_published(
            self.database, "https://example.com/a"
        ))
        self.assertTrue(main.already_published(
            self.database, "https://example.com/b"
        ))

    def test_duplicate_event_is_not_republished(self):
        main.remember_event(
            self.database,
            "Ugandan singer releases new album",
            "https://example.com/one"
        )
        self.assertTrue(main.event_exists(
            self.database,
            "Ugandan singer releases new album"
        ))

    def test_bulletin_function_and_state_are_removed(self):
        self.assertFalse(hasattr(main, "send_bulletin"))
        self.assertFalse(hasattr(main, "BULLETIN_EVERY"))

    def test_workflow_runs_every_five_minutes(self):
        with open(".github/workflows/news-network.yml") as workflow:
            content = workflow.read()

        self.assertIn('cron: "*/5 * * * *"', content)
        self.assertIn("paths:", content)
        self.assertIn(".github/workflows/news-network.yml", content)
        self.assertNotIn("bulletin_state", content)
        self.assertIn("TELEGRAM_BOT_TOKEN", content)

    def test_sources_are_entertainment_only(self):
        self.assertGreaterEqual(len(main.SOURCES), 10)
        for _, (category, url) in main.SOURCES.items():
            self.assertIn(category, main.PUBLIC_CATEGORIES)
            self.assertIn("http", url)


if __name__ == "__main__":
    unittest.main()
