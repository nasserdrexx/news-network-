import io
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

import main


class NewsNetworkTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = sqlite3.connect(
            self.temp_dir.name + "/news.db"
        )
        main.setup_database.__globals__["DATABASE"] = (
            self.temp_dir.name + "/news.db"
        )
        main.setup_database()

    def tearDown(self):
        self.database.close()
        self.temp_dir.cleanup()

    def test_official_logo_assets_exist_and_are_valid(self):
        with open(main.LOGO_PATH, "rb") as logo_file:
            logo_data = logo_file.read()

        with open("assets/news-network-logo.svg") as svg_file:
            self.assertTrue(svg_file.read().startswith("<svg"))
        self.assertEqual(main.validate_image(logo_data), (512, 512))

    def test_complete_summary_without_importance_section(self):
        summary = main.make_summary(
            "Uganda approves a new education plan",
            "Example News",
            "Officials approved the plan today.",
            "The plan will affect schools and teachers. "
            "It begins in the next school term."
        )

        self.assertIn("Officials approved", summary)
        self.assertIn("schools and teachers", summary)
        message = main.make_message(
            "Education",
            "Uganda approves a new education plan",
            "Example News",
            summary,
            "https://example.com/article",
            "MAJOR NEWS"
        )
        self.assertNotIn("Why this is important", message)
        self.assertNotIn("This matters", message)

    def test_message_format_and_photo_caption_limit(self):
        message = main.make_message(
            "Politics",
            "Government announces confirmed reforms",
            "Example News",
            "Officials announced reforms after a cabinet meeting. "
            "The changes will be implemented through a new schedule.",
            "https://example.com/article",
            "MAJOR NEWS"
        )

        self.assertIn("<b>MAJOR NEWS</b>", message)
        self.assertNotIn("Why this is important", message)
        self.assertNotIn("This matters", message)
        self.assertIn(">Read more</a>", message)
        self.assertNotIn("READ FULL STORY", message)
        self.assertLessEqual(len(message), 1024)

    def test_classification(self):
        self.assertEqual(
            main.classify_story(
                "Breaking: emergency alert",
                "Developing report"
            ),
            "BREAKING NEWS"
        )
        self.assertEqual(
            main.classify_story(
                "President signs major bill",
                "Government action"
            ),
            "MAJOR NEWS"
        )
        self.assertEqual(
            main.classify_story(
                "Team wins regular match",
                "The match ended today"
            ),
            "NEWS UPDATE"
        )

    def test_article_text_extraction(self):
        text = main.extract_article_text(
            "<html><body><article><p>Confirmed facts."
            "</p><p>Next steps were announced.</p>"
            "<script>Ignored text.</script></article></body></html>"
        )
        self.assertIn("Confirmed facts", text)
        self.assertIn("Next steps", text)
        self.assertNotIn("Ignored text", text)

    def test_branded_photo_preserves_dimensions(self):
        source = Image.new("RGB", (640, 480), "#335577")
        source_buffer = io.BytesIO()
        source.save(source_buffer, format="JPEG")

        with open(main.LOGO_PATH, "rb") as logo_file:
            logo_data = logo_file.read()

        branded, image_format = main.brand_photo(
            source_buffer.getvalue(), logo_data
        )
        self.assertEqual(image_format, "jpg")

        with Image.open(io.BytesIO(branded)) as result:
            self.assertEqual(result.size, (640, 480))

    def test_send_story_uses_text_when_photo_is_unavailable(self):
        calls = []

        def fake_request(method, data, files=None):
            calls.append((method, data, files))
            return {"ok": True}

        with patch.object(main, "telegram_request", fake_request):
            with patch.object(
                main,
                "prepare_story_image",
                return_value=None
            ):
                success = main.send_story(
                    "Health",
                    "Health report",
                    "Example News",
                    "Officials confirmed the update.",
                    "https://example.com/article",
                    None
                )

        self.assertTrue(success)
        self.assertEqual(calls[0][0], "sendMessage")
        self.assertIn("Read more", calls[0][1]["text"])

    def test_send_story_falls_back_to_text_when_photo_send_fails(self):
        calls = []

        def fake_request(method, data, files=None):
            calls.append((method, data, files))

            if method == "sendPhoto":
                raise RuntimeError("photo rejected")

            return {"ok": True}

        with patch.object(main, "telegram_request", fake_request):
            with patch.object(
                main,
                "prepare_story_image",
                return_value=(b"image", "jpg")
            ):
                success = main.send_story(
                    "Health",
                    "Health report",
                    "Example News",
                    "Officials confirmed the update.",
                    "https://example.com/article",
                    "https://example.com/photo.jpg"
                )

        self.assertTrue(success)
        self.assertEqual(
            [call[0] for call in calls],
            ["sendPhoto", "sendMessage"]
        )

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

    def test_event_deduplication_and_preferences(self):
        main.remember_event(
            self.database,
            "Uganda president signs education bill",
            "https://example.com/one"
        )
        self.assertTrue(main.event_exists(
            self.database,
            "Uganda president signs education bill"
        ))

        main.set_user_preference(
            self.database, "123", "Education", True
        )
        self.assertEqual(
            main.get_user_preferences(self.database, "123"),
            ["Education"]
        )

    def test_collect_news_groups_duplicate_event(self):
        entries = [
            SimpleNamespace(
                link="https://example.com/a",
                title="Uganda president signs education bill"
            ),
            SimpleNamespace(
                link="https://example.com/b",
                title="Uganda president signs education bill"
            )
        ]

        def fake_parse(_url):
            return SimpleNamespace(entries=entries)

        def fake_candidate(entry, category, feed_name):
            return {
                "category": category,
                "title": entry.title,
                "source": feed_name,
                "summary": "Officials signed the bill.",
                "article_text": "",
                "link": entry.link,
                "photo": None,
                "story_type": "MAJOR NEWS",
            }

        sent = []

        with patch.object(main, "MAX_PER_FEED", 2):
            with patch.object(main, "SOURCES", {
                "A": ("Uganda", "https://example.com/feed-a"),
                "B": ("Africa", "https://example.com/feed-b")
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
                            stories = main.collect_news(self.database)

        self.assertEqual(len(stories), 1)
        self.assertEqual(len(sent), 1)
        self.assertTrue(main.already_published(
            self.database, "https://example.com/a"
        ))
        self.assertTrue(main.already_published(
            self.database, "https://example.com/b"
        ))

    def test_bulletin_has_logo_and_exact_link_label(self):
        calls = []

        def fake_request(method, data, files=None):
            calls.append((method, data, files))
            return {"ok": True}

        story = {
            "title": "Health update",
            "source": "Example News",
            "link": "https://example.com/article",
            "category": "Health",
            "summary": "Officials confirmed the update.",
            "story_type": "NEWS UPDATE"
        }

        with patch.object(main, "telegram_request", fake_request):
            with patch.object(
                main, "load_logo", return_value=b"logo"
            ):
                main.send_bulletin([story])

        self.assertEqual(calls[0][0], "sendPhoto")
        self.assertEqual(calls[1][0], "sendMessage")
        self.assertIn(">Read more</a>", calls[1][1]["text"])
        self.assertNotIn(
            "Why this is important", calls[1][1]["text"]
        )


if __name__ == "__main__":
    unittest.main()
