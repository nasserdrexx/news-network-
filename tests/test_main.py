import io
import sqlite3
import tempfile
import unittest
import urllib.parse
from contextlib import redirect_stdout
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
        for filename in (
            "entertainment-pulse-avatar.png",
            "entertainment-pulse-banner.png",
        ):
            with open("assets/" + filename, "rb") as asset_file:
                main.validate_image(asset_file.read())

        self.assertEqual(main.validate_image(logo_data), (512, 512))
        self.assertEqual(
            main.validate_image(watermark_data), (512, 512)
        )
        self.assertIn("ENTERTAINMENT PULSE", svg)
        self.assertNotIn("NEWS NETWORK", svg)

    def test_message_has_entertainment_formatting_and_link(self):
        message = main.make_message(
            "Uganda",
            "Singer announces a new album",
            "Example Entertainment",
            "The singer confirmed the album and release date.",
            "https://example.com/article",
            "MUSIC RELEASE"
        )

        self.assertIn("<b>ENTERTAINMENT PULSE</b>", message)
        self.assertIn("<b>MUSIC RELEASE</b>", message)
        self.assertNotIn("Why this is important", message)
        self.assertNotIn("why is this important", message.lower())
        self.assertIn("For more details, tap below.", message)
        self.assertIn('>Read more</a>', message)
        self.assertNotIn("Why it matters", message)
        self.assertNotIn("Read full story", message)
        self.assertLessEqual(len(message), 1024)

    def test_music_relevance_and_rumor_filtering(self):
        self.assertTrue(main.is_entertainment_story(
            "Ugandan singer announces a new album"
        ))
        self.assertFalse(main.is_entertainment_story(
            "Government announces a new budget"
        ))
        self.assertFalse(main.is_entertainment_story(
            "Actor announces engagement"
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
            "BREAKING MUSIC NEWS"
        )
        self.assertEqual(
            main.classify_story(
                "Singer announces a new album",
                "The artist confirmed the music release"
            ),
            "MUSIC RELEASE"
        )
        self.assertEqual(
            main.classify_story(
                "Band announces a concert tour",
                "Live music event"
            ),
            "MUSIC EVENT"
        )
        self.assertEqual(
            main.classify_story(
                "Music label announces a streaming partnership",
                "The music industry agreement"
            ),
            "MUSIC INDUSTRY"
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

    def test_music_industry_summary(self):
        summary = main.make_summary(
            "Music label announces a streaming partnership",
            "Example Music",
            "The label announced the partnership today.",
            "The agreement expands global distribution. "
            "The music industry deal begins this season."
        )

        self.assertIn("announced the partnership", summary)
        self.assertIn("global distribution", summary)
        self.assertIn("begins this season", summary)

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
                        "Uganda",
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
                    "Africa",
                    "Ghanaian singer presents new album",
                    "Example Music",
                    "The album debuted at a music event.",
                    "https://example.com/article",
                    None
                )

        self.assertTrue(success)
        self.assertEqual(calls[0][0], "sendPhoto")
        self.assertIn("Read more", calls[0][1]["caption"])

    def test_channel_title_update_uses_entertainment_pulse(self):
        calls = []

        def fake_request(method, data, files=None):
            calls.append((method, data, files))
            return {"ok": True}

        with patch.object(main, "telegram_request", fake_request):
            main.ensure_channel_title()

        self.assertEqual(calls[0][0], "setChatTitle")
        self.assertEqual(calls[0][1]["title"], "ENTERTAINMENT PULSE")

    def test_collect_entertainment_publishes_individual_stories(self):
        entries = [
            SimpleNamespace(
                link="https://example.com/a",
                title="Ugandan singer releases album"
            ),
            SimpleNamespace(
                link="https://example.com/b",
                title=                "International musician announces tour"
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
                "story_type": "MUSIC EVENT",
            }

        sent = []
        with patch.object(main, "BOT_TOKEN", "test-token"):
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

    def test_x_post_format_has_no_source_links_dates_or_calls_to_action(self):
        post = main.make_x_post(
            "Ugandan singer releases a new album",
            "The artist confirmed the release and twelve tracks.",
        )
        self.assertLessEqual(len(post), 280)
        self.assertIn("\n\n", post)
        self.assertNotIn("https://", post)
        self.assertNotIn("Source:", post)
        self.assertNotIn("Read more", post)
        self.assertNotIn("Via", post)

    def test_x_duplicate_history_is_separate(self):
        main.remember_x_story(
            self.database,
            "https://example.com/x/story",
            "Singer shares a new album",
        )
        self.assertTrue(main.already_published_on_x(
            self.database, "https://example.com/x/story"
        ))
        self.assertTrue(main.x_event_exists(
            self.database, "Singer shares a new album"
        ))

    def test_x_publishing_is_disabled_by_default(self):
        with patch.object(main, "X_PUBLISHING_ENABLED", False):
            with patch.object(
                main, "x_credentials_configured", return_value=True
            ):
                with patch.object(main, "x_create_post") as create_post:
                    success = main.send_x_story(
                        "Singer shares a new album",
                        "The artist confirmed the release.",
                        "https://example.com/photo.jpg",
                        "https://example.com/article",
                    )

        self.assertFalse(success)
        create_post.assert_not_called()

    def test_pkce_challenge_is_deterministic(self):
        verifier = (
            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
            "0123456789-._~"
        )
        challenge = main.pkce_challenge(verifier)
        self.assertRegex(
            challenge,
            r"^[A-Za-z0-9_-]+$",
        )
        self.assertEqual(
            challenge,
            main.pkce_challenge(verifier),
        )

    def test_oauth2_callback_uses_fixed_loopback_uri(self):
        self.assertEqual(
            main.X_OAUTH2_REDIRECT_URI,
            "http://127.0.0.1:8765/callback",
        )
        self.assertEqual(
            main.X_OAUTH2_SCOPES,
            "tweet.read tweet.write users.read media offline.access",
        )

    def test_authorization_url_has_pkce_params_and_scopes(self):
        with patch.object(main, "X_CLIENT_ID", "client-id"):
            authorization_url = main.x_authorization_url(
                "state-value",
                "challenge-value",
            )

        parsed = urllib.parse.urlsplit(authorization_url)
        params = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(
            parsed.scheme + "://" + parsed.netloc + parsed.path,
            "https://x.com/i/oauth2/authorize",
        )
        self.assertEqual(params["response_type"], ["code"])
        self.assertEqual(params["client_id"], ["client-id"])
        self.assertEqual(
            params["redirect_uri"],
            ["http://127.0.0.1:8765/callback"],
        )
        self.assertEqual(params["scope"], [main.X_OAUTH2_SCOPES])
        self.assertEqual(params["state"], ["state-value"])
        self.assertEqual(params["code_challenge"], ["challenge-value"])
        self.assertEqual(params["code_challenge_method"], ["S256"])

    def test_refresh_access_token_uses_refresh_secret(self):
        with patch.object(main, "X_OAUTH2_ACCESS_TOKEN", ""):
            with patch.object(main, "X_CLIENT_ID", "client"):
                with patch.object(main, "X_CLIENT_SECRET", "secret"):
                    with patch.object(
                        main,
                        "X_OAUTH2_REFRESH_TOKEN",
                        "refresh",
                    ):
                        with patch.object(
                            main,
                            "oauth2_token_request",
                            return_value={
                                "access_token": "access",
                                "refresh_token": "refresh-new",
                            },
                        ) as token_request:
                            access_token = main.x_refresh_access_token()

        self.assertEqual(access_token, "access")
        token_request.assert_called_once_with({
            "grant_type": "refresh_token",
            "refresh_token": "refresh",
        })

    def test_workflow_runs_every_five_minutes(self):
        with open(".github/workflows/entertainment-pulse.yml") as workflow:
            content = workflow.read()

        self.assertIn('cron: "*/5 * * * *"', content)
        self.assertIn("paths:", content)
        self.assertIn(".github/workflows/entertainment-pulse.yml", content)
        self.assertNotIn("bulletin_state", content)
        self.assertIn("TELEGRAM_BOT_TOKEN", content)
        self.assertIn("X_CLIENT_ID", content)
        self.assertIn("X_CLIENT_SECRET", content)
        self.assertIn("X_OAUTH2_REFRESH_TOKEN", content)
        self.assertIn('X_PUBLISHING_ENABLED: "true"', content)

    def test_sources_are_music_only(self):
        self.assertGreaterEqual(len(main.SOURCES), 10)
        for _, (category, url) in main.SOURCES.items():
            self.assertIn(category, main.PUBLIC_CATEGORIES)
            self.assertIn("http", url)

    def test_normalized_urls_prevent_tracking_duplicates(self):
        first = main.normalize_story_url(
            "HTTPS://Example.com/Music/Release/?utm_source=x#top"
        )
        second = main.normalize_story_url(
            "https://example.com/Music/Release/"
        )
        self.assertEqual(first, second)
        main.remember_story(self.database, first)
        self.assertTrue(main.already_published(self.database, second))

    def test_database_persists_across_separate_connections(self):
        main.remember_story(
            self.database, "https://example.com/music/story"
        )
        self.database.close()
        self.database = main.setup_database()
        self.assertTrue(main.already_published(
            self.database, "https://example.com/music/story"
        ))

    def test_no_new_stories_reports_success_without_posting(self):
        metrics = main.new_metrics()
        metrics["run_succeeded"] = True
        output = io.StringIO()

        with redirect_stdout(output):
            main.print_report(metrics)

        report = output.getvalue()
        self.assertIn("RUN SUCCESSFUL", report)
        self.assertIn("No Telegram post was necessary", report)
        self.assertIn("Duplicate history preserved", report)

    def test_source_failure_does_not_stop_other_sources(self):
        metrics = main.new_metrics()
        entries = [SimpleNamespace(
            link="https://example.com/music",
            title="Ugandan singer releases album"
        )]

        def fake_fetch(_url, feed_name):
            if feed_name == "Broken":
                raise RuntimeError("temporary failure")
            return SimpleNamespace(entries=entries)

        def fake_candidate(*_args):
            return {
                "category": "Uganda",
                "title": "Ugandan singer releases album",
                "source": "Working",
                "summary": "The singer confirmed the album.",
                "article_text": "",
                "link": "https://example.com/music",
                "photo": None,
                "story_type": "MUSIC RELEASE",
            }

        with patch.object(main, "BOT_TOKEN", "test-token"):
            with patch.object(main, "SOURCES", {
                "Broken": ("Uganda", "https://example.com/broken"),
                "Working": ("Uganda", "https://example.com/working"),
            }):
                with patch.object(main, "fetch_feed", fake_fetch):
                    with patch.object(
                        main, "build_candidate", fake_candidate
                    ):
                        with patch.object(
                            main, "send_story", return_value=True
                        ):
                            stories = main.collect_entertainment(
                                self.database, metrics
                            )

        self.assertEqual(len(stories), 1)
        self.assertEqual(metrics["sources_failed"], ["Broken"])
        self.assertEqual(metrics["sources_success"], ["Working"])


if __name__ == "__main__":
    unittest.main()
