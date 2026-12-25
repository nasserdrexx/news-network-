
import os
import re
import json
import time
import sqlite3
import html
import hashlib
import io
import sys
import base64
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs
import urllib.request
import urllib.parse
import urllib.error
import feedparser
from PIL import Image, ImageOps
from html.parser import HTMLParser
from datetime import datetime, timezone

# ==========================================
# ENTERTAINMENT PULSE SETTINGS
# ==========================================

BOT_TOKEN = "".join(
    os.getenv("TELEGRAM_BOT_TOKEN", "").split()
)

CHANNEL = os.getenv("TELEGRAM_CHANNEL") or "@news_network_ug"

CHECK_EVERY = 300
MAX_PER_FEED = 1

DATABASE = "news_seen.db"

MAX_IMAGE_BYTES = 10 * 1024 * 1024
IMAGE_USER_AGENT = "Mozilla/5.0 Entertainment-Pulse/1.0"
LOGO_PATH = os.path.join("assets", "entertainment-pulse-logo.png")
WATERMARK_PATH = os.path.join(
    "assets", "entertainment-pulse-watermark.png"
)
MAX_TELEGRAM_PHOTO_CAPTION = 1024
X_POST_MAX_LENGTH = 280

X_CLIENT_ID = "".join(os.getenv("X_CLIENT_ID", "").split())
X_CLIENT_SECRET = "".join(os.getenv("X_CLIENT_SECRET", "").split())
X_OAUTH2_REFRESH_TOKEN = "".join(
    os.getenv("X_OAUTH2_REFRESH_TOKEN", "").split()
)
X_PUBLISHING_ENABLED = os.getenv(
    "X_PUBLISHING_ENABLED", ""
).strip().lower() in ("1", "true", "yes", "on")
X_OAUTH2_REDIRECT_URI = "http://127.0.0.1:8765/callback"

PUBLIC_CATEGORIES = (
    "Uganda",
    "Africa",
    "International",
)

# ==========================================
# NEWS SOURCES
# ==========================================

def google_news(query):
    q = urllib.parse.quote(query)
    return (
        "https://news.google.com/rss/search?q="
        + q + "&hl=en-UG&gl=UG&ceid=UG:en"
    )


SOURCES = {
    "Uganda Music": (
        "Uganda",
        google_news(
            "Uganda music Afrobeats Afropop musician singer "
            "album song concert"
        )
    ),
    "Uganda Music Releases": (
        "Uganda",
        google_news(
            "Uganda musician new music release music video "
            "collaboration"
        )
    ),
    "Uganda Music Industry": (
        "Uganda",
        google_news(
            "Uganda music award chart concert tour record label "
            "artist announcement"
        )
    ),
    "Nigerian Afrobeats": (
        "Africa",
        google_news(
            "Nigeria Afrobeats musician singer album song "
            "music video collaboration"
        )
    ),
    "Ghana Music": (
        "Africa",
        google_news(
            "Ghana music musician singer album song concert "
            "collaboration"
        )
    ),
    "South Africa Amapiano": (
        "Africa",
        google_news(
            "South Africa Amapiano music musician album song "
            "concert"
        )
    ),
    "Tanzania Bongo Flava": (
        "Africa",
        google_news(
            "Tanzania Bongo Flava musician singer album song "
            "music video"
        )
    ),
    "Kenya Music": (
        "Africa",
        google_news(
            "Kenya music musician singer album song concert "
            "collaboration"
        )
    ),
    "African Music": (
        "Africa",
        google_news(
            "Africa music musician album song music video "
            "concert award"
        )
    ),
    "X Music Updates": (
        "International",
        google_news(
            'site:x.com Uganda OR Africa OR global music '
            'musician singer album song concert'
        )
    ),
    "Billboard": (
        "International",
        "https://www.billboard.com/feed/"
    ),
    "Rolling Stone": (
        "International",
        "https://www.rollingstone.com/music/music-news/feed/"
    ),
    "Pitchfork": (
        "International",
        "https://pitchfork.com/feed/feed-news/rss"
    ),
    "Music Business Worldwide": (
        "International",
        "https://www.musicbusinessworldwide.com/feed/"
    ),
    "The Guardian Music": (
        "International",
        "https://www.theguardian.com/music/rss"
    ),
    "BBC Music": (
        "International",
        "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml"
    ),
}


# ==========================================
# DATABASE / DUPLICATE PROTECTION
# ==========================================

TRACKING_PARAMETERS = {
    "at_campaign", "at_content", "at_custom1", "at_custom2",
    "at_custom3", "at_custom4", "at_custom5", "at_medium",
    "fbclid", "gclid", "mc_cid", "mc_eid", "oc", "ref", "source",
    "utm_campaign", "utm_content", "utm_medium", "utm_source",
    "utm_term",
}


def normalize_story_url(url):
    normalized = urllib.parse.urlsplit(str(url or "").strip())

    if normalized.scheme.lower() not in ("http", "https"):
        return ""

    query = urllib.parse.parse_qsl(
        normalized.query, keep_blank_values=False
    )
    clean_query = [
        (key, value)
        for key, value in query
        if key.lower() not in TRACKING_PARAMETERS
    ]
    path = normalized.path.rstrip("/") or "/"

    return urllib.parse.urlunsplit((
        normalized.scheme.lower(),
        normalized.netloc.lower(),
        path,
        urllib.parse.urlencode(clean_query),
        ""
    ))


def setup_database():
    db = sqlite3.connect(DATABASE)

    db.execute("""
        CREATE TABLE IF NOT EXISTS published (
            link TEXT PRIMARY KEY
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS x_published (
            link TEXT PRIMARY KEY
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS x_event_history (
            event_key TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            link TEXT NOT NULL,
            published_at INTEGER NOT NULL
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS event_history (
            event_key TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            link TEXT NOT NULL,
            published_at INTEGER NOT NULL
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS category_preferences (
            chat_id TEXT NOT NULL,
            category TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (chat_id, category)
        )
    """)

    for (old_link,) in db.execute(
        "SELECT link FROM published"
    ).fetchall():
        normalized_link = normalize_story_url(old_link)

        if normalized_link and normalized_link != old_link:
            db.execute(
                "INSERT OR IGNORE INTO published(link) VALUES (?)",
                (normalized_link,)
            )
            db.execute(
                "DELETE FROM published WHERE link = ?",
                (old_link,)
            )

    for (old_link,) in db.execute(
        "SELECT link FROM x_published"
    ).fetchall():
        normalized_link = normalize_story_url(old_link)

        if normalized_link and normalized_link != old_link:
            db.execute(
                "INSERT OR IGNORE INTO x_published(link) VALUES (?)",
                (normalized_link,)
            )
            db.execute(
                "DELETE FROM x_published WHERE link = ?",
                (old_link,)
            )

    db.commit()
    return db


def already_published(db, link):
    link = normalize_story_url(link)

    if not link:
        return False

    result = db.execute(
        "SELECT link FROM published WHERE link = ?",
        (link,)
    ).fetchone()

    return result is not None


def remember_story(db, link):
    link = normalize_story_url(link)

    if not link:
        return

    db.execute(
        "INSERT OR IGNORE INTO published(link) VALUES (?)",
        (link,)
    )
    db.commit()


def already_published_on_x(db, link):
    link = normalize_story_url(link)

    if not link:
        return False

    result = db.execute(
        "SELECT link FROM x_published WHERE link = ?", (link,)
    ).fetchone()
    return result is not None


def remember_x_story(db, link, title):
    link = normalize_story_url(link)

    if not link:
        return

    db.execute(
        "INSERT OR IGNORE INTO x_published(link) VALUES (?)",
        (link,)
    )
    db.execute(
        """
        INSERT OR IGNORE INTO x_event_history(
            event_key, title, link, published_at
        ) VALUES (?, ?, ?, ?)
        """,
        (event_key(title), title, link, int(time.time()))
    )
    db.commit()


def x_event_exists(db, title):
    key = event_key(title)

    if db.execute(
        "SELECT event_key FROM x_event_history WHERE event_key = ?",
        (key,)
    ).fetchone():
        return True

    for (stored_title,) in db.execute(
        "SELECT title FROM x_event_history"
    ).fetchall():
        if event_similarity(title, stored_title) >= 0.72:
            return True

    return False


def event_key(title):
    stop_words = {
        "a", "an", "and", "as", "at", "by", "for", "from", "has",
        "have", "in", "is", "latest", "new", "news", "of", "on",
        "said", "says", "the", "to", "update", "was", "were", "with"
    }
    words = re.findall(r"[a-z0-9]+", clean_text(title).lower())
    content_words = [
        word for word in words
        if word not in stop_words and len(word) > 2
    ]

    return hashlib.sha256(
        " ".join(content_words[:12]).encode("utf-8")
    ).hexdigest()


def event_similarity(first_title, second_title):
    def tokens(value):
        return set(re.findall(r"[a-z0-9]+", clean_text(value).lower()))

    first = tokens(first_title)
    second = tokens(second_title)

    if not first or not second:
        return 0.0

    overlap = len(first & second)
    union = len(first | second)
    return overlap / union if union else 0.0


def event_exists(db, title):
    key = event_key(title)
    exact = db.execute(
        "SELECT event_key FROM event_history WHERE event_key = ?",
        (key,)
    ).fetchone()

    if exact:
        return True

    for (stored_title,) in db.execute(
        "SELECT title FROM event_history"
    ).fetchall():
        if event_similarity(title, stored_title) >= 0.72:
            return True

    return False


def remember_event(db, title, link):
    link = normalize_story_url(link)

    if not link:
        return

    db.execute(
        """
        INSERT OR IGNORE INTO event_history(
            event_key, title, link, published_at
        ) VALUES (?, ?, ?, ?)
        """,
        (event_key(title), title, link, int(time.time()))
    )
    db.commit()


def set_user_preference(db, chat_id, category, enabled=True):
    if category not in PUBLIC_CATEGORIES:
        raise ValueError("Unknown Entertainment Pulse category.")

    db.execute(
        """
        INSERT INTO category_preferences(chat_id, category, enabled)
        VALUES (?, ?, ?)
        ON CONFLICT(chat_id, category)
        DO UPDATE SET enabled = excluded.enabled
        """,
        (str(chat_id), category, 1 if enabled else 0)
    )
    db.commit()


def get_user_preferences(db, chat_id):
    rows = db.execute(
        """
        SELECT category FROM category_preferences
        WHERE chat_id = ? AND enabled = 1
        ORDER BY category
        """,
        (str(chat_id),)
    ).fetchall()

    return [row[0] for row in rows]


# ==========================================
# TEXT CLEANING
# ==========================================

def clean_text(value):
    value = re.sub(r"<[^>]*>", " ", value or "")
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


def escape_html(value):
    return html.escape(str(value or ""), quote=True)


# ==========================================
# IMAGE COLLECTION
# ==========================================

class ImageHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta_images = []
        self.og_images = []
        self.twitter_images = []
        self.item_images = []
        self.link_images = []
        self.img_images = []

    def handle_starttag(self, tag, attrs):
        attributes = {
            key.lower(): value or ""
            for key, value in attrs
        }

        if tag.lower() == "meta":
            metadata_name = (
                attributes.get("property")
                or attributes.get("name")
                or ""
            ).lower()
            itemprop = attributes.get("itemprop", "").lower()
            content = attributes.get("content", "")

            if content:
                if metadata_name in (
                    "og:image",
                    "og:image:url",
                    "og:image:secure_url"
                ):
                    self.og_images.append(content)
                    self.meta_images.append(content)
                elif metadata_name in (
                    "twitter:image",
                    "twitter:image:src"
                ):
                    self.twitter_images.append(content)
                    self.meta_images.append(content)
                elif itemprop in ("image", "contenturl"):
                    self.item_images.append(content)

        if tag.lower() == "link":
            rel = attributes.get("rel", "").lower().split()

            if "image_src" in rel:
                image_url = attributes.get("href", "")

                if image_url:
                    self.link_images.append(image_url)

        if tag.lower() == "img":
            image_url = (
                attributes.get("src")
                or attributes.get("data-src")
                or attributes.get("data-original")
                or ""
            )

            if image_url:
                self.img_images.append(image_url)


class ArticleTextParser(HTMLParser):
    ignored_tags = {
        "script", "style", "nav", "header", "footer",
        "aside", "form", "button"
    }
    block_tags = {
        "p", "article", "section", "li", "h1", "h2",
        "h3", "h4", "blockquote"
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.ignored_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()

        if tag in self.ignored_tags:
            self.ignored_depth += 1
        elif tag in self.block_tags and not self.ignored_depth:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()

        if tag in self.ignored_tags and self.ignored_depth:
            self.ignored_depth -= 1
        elif tag in self.block_tags and not self.ignored_depth:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.ignored_depth:
            self.parts.append(data)


def normalize_http_url(url, base_url=""):
    try:
        url = html.unescape(str(url or "").strip())
        url = urllib.parse.urljoin(base_url, url)
        parts = urllib.parse.urlsplit(url)

        if parts.scheme.lower() not in ("http", "https"):
            return None

        if parts.username or parts.password or not parts.hostname:
            return None

        return urllib.parse.urlunsplit(parts)

    except (TypeError, ValueError):
        return None


def extract_html_images(page, base_url):
    parser = ImageHTMLParser()

    try:
        parser.feed(page)
    except Exception:
        return []

    urls = []
    image_lists = (
        parser.og_images,
        parser.twitter_images,
        parser.item_images,
        parser.link_images,
        parser.img_images
    )

    for image_list in image_lists:
        for image_url in image_list:
            normalized = normalize_http_url(image_url, base_url)

            if normalized and normalized not in urls:
                urls.append(normalized)

    return urls


def extract_article_text(page):
    parser = ArticleTextParser()

    try:
        parser.feed(page)
    except Exception:
        return ""

    text = clean_text(" ".join(parser.parts))
    return text


def fetch_article_html(article_url):
    request = urllib.request.Request(
        article_url,
        headers={
            "User-Agent": IMAGE_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml"
        }
    )

    with urllib.request.urlopen(
        request, timeout=12
    ) as response:
        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if "text/html" not in content_type and "xhtml" not in content_type:
            raise ValueError("Article URL did not return HTML.")

        return response.read(500000).decode(
            "utf-8", errors="ignore"
        )


def fetch_article_text(article_url):
    normalized = normalize_http_url(article_url)

    if not normalized:
        return ""

    try:
        page = fetch_article_html(normalized)
        return extract_article_text(page)
    except Exception as error:
        print(
            "Article text lookup failed:",
            safe_error(error)
        )
        return ""


def feed_image_candidates(entry):
    article_url = entry.get("link", "")
    candidates = []

    for item in entry.get("media_content", []) or []:
        url = normalize_http_url(item.get("url"), article_url)

        if url:
            candidates.append(url)

    for item in entry.get("media_thumbnail", []) or []:
        url = normalize_http_url(item.get("url"), article_url)

        if url:
            candidates.append(url)

    for item in entry.get("enclosures", []) or []:
        media_type = item.get("type", "")
        medium = item.get("medium", "")
        url = item.get("href") or item.get("url")

        if (
            media_type.lower().startswith("image/")
            or medium.lower() == "image"
        ):
            normalized = normalize_http_url(url, article_url)

            if normalized:
                candidates.append(normalized)

    html_sources = [entry.get("summary", "") or ""]

    for item in entry.get("content", []) or []:
        if isinstance(item, dict):
            html_sources.append(item.get("value", "") or "")

    for source in html_sources:
        for url in extract_html_images(source, article_url):
            if url not in candidates:
                candidates.append(url)

    return candidates


def get_image(entry):
    article_url = entry.get("link", "")
    candidates = feed_image_candidates(entry)

    article_url = normalize_http_url(article_url)

    if not article_url:
        return candidates[0] if candidates else None

    try:
        page = fetch_article_html(article_url)
        article_images = extract_html_images(page, article_url)

        if article_images:
            return article_images[0]

    except urllib.error.HTTPError as error:
        print(
            "Article image lookup failed: HTTP "
            + str(error.code) + "."
        )
    except urllib.error.URLError:
        print("Article image lookup failed: network error.")
    except Exception as error:
        print(
            "Article image lookup failed:",
            safe_error(error)
        )

    return candidates[0] if candidates else None


def image_format(image_data):
    if image_data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"

    if image_data.startswith(b"\xff\xd8\xff"):
        return "jpg"

    if image_data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"

    if (
        len(image_data) >= 12
        and image_data.startswith(b"RIFF")
        and image_data[8:12] == b"WEBP"
    ):
        return "webp"

    return None


def download_image(image_url, referer=""):
    normalized = normalize_http_url(image_url)

    if not normalized:
        raise ValueError("The image URL is invalid.")

    attempts = [referer, ""] if referer else [""]

    last_error = "no response"

    for attempt_referer in attempts:
        headers = {
            "User-Agent": IMAGE_USER_AGENT,
            "Accept": "image/*,*/*;q=0.8"
        }

        if attempt_referer:
            headers["Referer"] = attempt_referer

        try:
            request = urllib.request.Request(
                normalized, headers=headers
            )

            with urllib.request.urlopen(
                request, timeout=12
            ) as response:
                image_data = response.read(MAX_IMAGE_BYTES + 1)

            if len(image_data) > MAX_IMAGE_BYTES:
                raise ValueError("The image exceeds Telegram's size limit.")

            detected_format = image_format(image_data)

            if not detected_format:
                raise ValueError("The URL did not return a valid image.")

            return image_data, detected_format

        except urllib.error.HTTPError as error:
            last_error = "HTTP " + str(error.code)
        except urllib.error.URLError:
            last_error = "network error"
        except Exception as error:
            last_error = safe_error(error)

    raise ValueError("Image retrieval failed: " + last_error + ".")


def validate_image(image_data):
    try:
        with Image.open(io.BytesIO(image_data)) as image:
            image.load()
            width, height = image.size

            if width < 180 or height < 180:
                raise ValueError("The image is too small.")

            if max(width, height) / min(width, height) > 4:
                raise ValueError("The image proportions are unsuitable.")

            return width, height
    except Exception as error:
        raise ValueError("The image is invalid.") from error


def brand_photo(image_data, logo_data):
    validate_image(image_data)

    try:
        import io

        with Image.open(io.BytesIO(image_data)) as source:
            source = ImageOps.exif_transpose(source).convert("RGBA")
            width, height = source.size

            with Image.open(io.BytesIO(logo_data)) as logo:
                logo = logo.convert("RGBA")
                badge_size = max(
                    36, min(120, int(min(width, height) * 0.12))
                )
                logo.thumbnail(
                    (badge_size, badge_size),
                    Image.Resampling.LANCZOS
                )

                margin = max(12, int(min(width, height) * 0.025))
                position = (
                    width - logo.width - margin,
                    height - logo.height - margin
                )
                source.alpha_composite(logo, position)

            output = io.BytesIO()
            source.convert("RGB").save(
                output,
                format="JPEG",
                quality=92,
                optimize=True
            )
            return output.getvalue(), "jpg"
    except Exception as error:
        raise ValueError("The photograph could not be branded.") from error


def load_logo():
    try:
        with open(LOGO_PATH, "rb") as logo_file:
            logo_data = logo_file.read()

        validate_image(logo_data)
        return logo_data
    except Exception as error:
        raise ValueError("The official logo is unavailable.") from error


def load_watermark():
    try:
        with open(WATERMARK_PATH, "rb") as watermark_file:
            watermark_data = watermark_file.read()

        validate_image(watermark_data)
        return watermark_data
    except Exception as error:
        raise ValueError(
            "The official watermark is unavailable."
        ) from error


def prepare_story_image(photo, article_link, metrics=None):
    if not photo:
        return None

    try:
        image_data, _ = download_image(photo, article_link)
        if metrics is not None:
            metrics["photographs_retrieved"] += 1

        prepared = brand_photo(image_data, load_watermark())

        if metrics is not None:
            metrics["photographs_watermarked"] += 1

        return prepared
    except Exception as error:
        if metrics is not None:
            metrics["image_errors"] += 1
        print(
            "Photograph could not be branded:",
            safe_error(error)
        )
        return None


def safe_error(error):
    if isinstance(error, urllib.error.HTTPError):
        return "HTTP " + str(error.code)

    if isinstance(error, urllib.error.URLError):
        return "network error"

    message = str(error)

    if BOT_TOKEN:
        message = message.replace(BOT_TOKEN, "[REDACTED]")

    return message


def truncate_text(value, limit):
    value = clean_text(value)

    if len(value) <= limit:
        return value

    shortened = value[:limit].rsplit(" ", 1)[0]
    return shortened.rstrip(" ,;:-") + "..."


def make_summary(title, source, feed_summary, article_text=""):
    title_clean = clean_text(title)
    source_clean = clean_text(source)
    parts = []

    for value in (feed_summary, article_text):
        value = clean_text(value)

        if value:
            parts.append(value)

    combined = " ".join(parts)
    combined = re.sub(
        r"(?i)\b(?:read more|continue reading|advertisement|"
        r"subscribe now|click here)\b",
        " ",
        combined
    )

    sentences = re.split(r"(?<=[.!?])\s+", combined)
    selected = []

    for sentence in sentences:
        sentence = clean_text(sentence)
        lower = sentence.lower()

        if (
            not sentence
            or lower == title_clean.lower()
            or lower.startswith("source:")
            or len(sentence) < 25
        ):
            continue

        selected.append(sentence)

        if len(selected) == 3:
            break

    if selected:
        summary = " ".join(selected)
    else:
        summary = (
            "This report from " + source_clean + " covers "
            + title_clean + ". The original report provides "
            "the confirmed details and developments."
        )

    summary = truncate_text(summary, 620)

    if len(summary) < 80:
        summary = (
            "This report from " + source_clean + " covers "
            + title_clean + ". The original report provides "
            "the confirmed details and developments."
        )

    return summary


MUSIC_TERMS = (
    "afrobeats", "afropop", "amapiano", "bongo flava",
    "music", "musician", "singer", "rapper", "band", "dj",
    "album", "ep", "song", "single", "record label", "recording",
    "music video", "concert", "tour", "music festival",
    "music chart", "chart-topping", "music award", "collaboration",
    "producer", "streaming", "spotify", "apple music", "billboard",
    "grammy", "mtv award", "music industry", "music release"
)

UNRELATED_TERMS = (
    "politics", "political", "election", "government",
    "president", "minister", "parliament", "cabinet", "budget",
    "inflation", "economy", "economic", "currency", "court",
    "police", "crime", "security", "war", "conflict", "health",
    "hospital", "disease", "outbreak", "education", "school",
    "university", "science", "climate", "weather", "flood",
    "earthquake", "sports", "football", "basketball", "rugby"
)

RUMOR_TERMS = (
    "rumor", "rumour", "unconfirmed", "unverified",
    "speculation", "fan theory", "hoax", "alleged",
    "allegedly"
)


def is_entertainment_story(title, summary=""):
    text = (clean_text(title) + " " + clean_text(summary)).lower()
    music_match = any(
        term in text for term in MUSIC_TERMS
    )
    unrelated_match = any(
        term in text for term in UNRELATED_TERMS
    )

    return music_match and not unrelated_match


def is_music_story(title, summary=""):
    return is_entertainment_story(title, summary)


def is_rumor_story(title, summary=""):
    text = (clean_text(title) + " " + clean_text(summary)).lower()
    return any(term in text for term in RUMOR_TERMS)


def classify_story(title, summary):
    text = (clean_text(title) + " " + clean_text(summary)).lower()

    if any(word in text for word in (
        "breaking", "just in", "developing", "urgent",
        "emergency alert", "live update"
    )):
        return "BREAKING MUSIC NEWS"

    if any(word in text for word in (
        "album", "ep", "song", "single", "music video",
        "new release", "releases", "released", "debut"
    )):
        return "MUSIC RELEASE"

    if any(word in text for word in (
        "concert", "tour", "festival", "performance", "stage",
        "live show"
    )):
        return "MUSIC EVENT"

    if any(word in text for word in (
        "award", "chart", "record", "achievement", "milestone"
    )):
        return "MUSIC ACHIEVEMENT"

    if any(word in text for word in (
        "record label", "music industry", "streaming",
        "copyright", "royalty", "distribution"
    )):
        return "MUSIC INDUSTRY"

    return "MUSIC UPDATE"


# ==========================================
# TELEGRAM CONNECTION
# ==========================================

def encode_multipart(data, files):
    boundary = "----ENTERTAINMENTPULSE" + str(time.time_ns())
    body = []

    for key, value in data.items():
        body.append(
            ("--" + boundary + "\r\n"
             'Content-Disposition: form-data; name="' + key + '"\r\n\r\n'
             + str(value) + "\r\n").encode("utf-8")
        )

    for field, (filename, file_data) in files.items():
        content_type = {
            ".jpg": "image/jpeg",
            ".png": "image/png",
            ".gif": "image/gif",
            ".webp": "image/webp"
        }.get(filename[-4:].lower(), "application/octet-stream")

        body.append(
            ("--" + boundary + "\r\n"
             'Content-Disposition: form-data; name="' + field
             + '"; filename="' + filename + '"\r\n'
             'Content-Type: ' + content_type + "\r\n\r\n").encode(
                 "utf-8"
             )
        )
        body.append(file_data)
        body.append(b"\r\n")

    body.append(("--" + boundary + "--\r\n").encode("utf-8"))

    return b"".join(body), boundary


def telegram_request(method, data, files=None):
    url = (
        "https://api.telegram.org/bot"
        + BOT_TOKEN + "/" + method
    )

    headers = {}

    if files:
        body, boundary = encode_multipart(data, files)
        headers["Content-Type"] = (
            "multipart/form-data; boundary=" + boundary
        )
    else:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = urllib.request.Request(
        url,
        data=body,
        headers=headers
    )

    try:
        with urllib.request.urlopen(
            request, timeout=30
        ) as response:
            result = json.loads(
                response.read().decode("utf-8")
            )

        if not result.get("ok"):
            raise Exception("Telegram API rejected the request.")

        return result

    except urllib.error.HTTPError as error:
        detail = ""

        try:
            payload = json.loads(error.read().decode("utf-8"))
            detail = str(payload.get("description", "")).strip()
        except Exception:
            detail = ""

        raise Exception(
            "Telegram API HTTP "
            + str(error.code)
            + (": " + detail if detail else ".")
        )
    except urllib.error.URLError:
        raise Exception("Telegram network request failed.")
    except Exception as error:
        raise Exception(
            "Telegram request failed: "
            + safe_error(error)
            + ". Check bot token, internet connection "
            "and channel permissions."
        ) from error


# ==========================================
# OFFICIAL X API CONNECTION
# ==========================================

def x_credentials_configured():
    return bool(X_CLIENT_ID and X_OAUTH2_REFRESH_TOKEN)


def x_publishing_enabled():
    return X_PUBLISHING_ENABLED


X_OAUTH2_SCOPES = (
    "tweet.read tweet.write users.read media offline.access"
)
X_OAUTH2_ACCESS_TOKEN = ""
X_OAUTH2_ACCESS_TOKEN_EXPIRES_AT = 0


def pkce_verifier():
    return secrets.token_urlsafe(64).rstrip("=")


def pkce_challenge(verifier):
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def oauth2_token_request(form):
    if not X_CLIENT_ID:
        raise RuntimeError("X_CLIENT_ID is missing.")

    form = dict(form)
    form.setdefault("client_id", X_CLIENT_ID)
    body = urllib.parse.urlencode(form).encode("utf-8")
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
    }

    if X_CLIENT_SECRET:
        basic = base64.b64encode(
            (X_CLIENT_ID + ":" + X_CLIENT_SECRET).encode("utf-8")
        ).decode("ascii")
        headers["Authorization"] = "Basic " + basic

    request = urllib.request.Request(
        "https://api.x.com/2/oauth2/token",
        data=body,
        headers=headers,
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="ignore")
        raise RuntimeError(
            "X OAuth 2.0 token HTTP " + str(error.code) +
            (": " + detail if detail else "")
        )
    except urllib.error.URLError:
        raise RuntimeError("X OAuth 2.0 token network request failed.")

    if not payload.get("access_token"):
        raise RuntimeError("X OAuth 2.0 token response omitted access_token.")
    return payload


def x_refresh_access_token(force=False):
    global X_OAUTH2_ACCESS_TOKEN
    global X_OAUTH2_REFRESH_TOKEN
    global X_OAUTH2_ACCESS_TOKEN_EXPIRES_AT

    if (
        X_OAUTH2_ACCESS_TOKEN
        and not force
        and time.time() < X_OAUTH2_ACCESS_TOKEN_EXPIRES_AT
    ):
        return X_OAUTH2_ACCESS_TOKEN

    if not X_OAUTH2_REFRESH_TOKEN:
        raise RuntimeError(
            "X OAuth 2.0 refresh token is missing. Run --x-authorize."
        )

    payload = oauth2_token_request({
        "grant_type": "refresh_token",
        "refresh_token": X_OAUTH2_REFRESH_TOKEN,
    })
    X_OAUTH2_ACCESS_TOKEN = payload["access_token"]
    try:
        expires_in = int(payload.get("expires_in", 7200))
    except (TypeError, ValueError):
        expires_in = 7200
    X_OAUTH2_ACCESS_TOKEN_EXPIRES_AT = time.time() + max(
        expires_in - 60,
        60,
    )

    if payload.get("refresh_token"):
        X_OAUTH2_REFRESH_TOKEN = payload["refresh_token"]

    return X_OAUTH2_ACCESS_TOKEN


def x_authorization_header():
    access_token = x_refresh_access_token()
    return "Bearer " + access_token


def x_api_request(method, url, body=None, headers=None):
    def perform_request(force_refresh=False):
        access_token = x_refresh_access_token(force=force_refresh)
        request_headers = {
            "Authorization": "Bearer " + access_token,
            "Accept": "application/json",
        }
        if headers:
            request_headers.update(headers)

        request = urllib.request.Request(
            url,
            data=body,
            headers=request_headers,
            method=method,
        )

        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read()
                return json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as error:
            if error.code == 401:
                raise
            detail = error.read().decode("utf-8", errors="ignore")
            raise RuntimeError(
                "X API HTTP " + str(error.code) +
                (": " + detail if detail else "")
            )
        except urllib.error.URLError:
            raise RuntimeError("X API network request failed.")

    try:
        return perform_request()
    except urllib.error.HTTPError as error:
        if error.code != 401:
            raise RuntimeError(
                "X API HTTP " + str(error.code)
            )
        try:
            return perform_request(force_refresh=True)
        except urllib.error.HTTPError as retry_error:
            detail = retry_error.read().decode("utf-8", errors="ignore")
            raise RuntimeError(
                "X API HTTP " + str(retry_error.code) +
                (": " + detail if detail else "")
            )


def x_media_upload(image_data, detected_format):
    initialize_url = "https://api.x.com/2/media/upload/initialize"
    initialized = x_api_request(
        "POST",
        initialize_url,
        json.dumps({
            "media_type": (
                "image/jpeg" if detected_format == "jpg"
                else "image/" + detected_format
            ),
            "total_bytes": len(image_data),
            "media_category": "tweet_image",
        }).encode("utf-8"),
        {"Content-Type": "application/json"},
    )
    media_id = str(
        initialized.get("data", {}).get("id")
        or initialized.get("media_id")
        or ""
    )
    if not media_id:
        raise RuntimeError("X media initialization returned no media ID.")

    append_url = (
        "https://api.x.com/2/media/upload/"
        + urllib.parse.quote(media_id, safe="")
        + "/append"
    )
    body, boundary = encode_multipart(
        {"segment_index": "0"},
        {"media": (
            "entertainment-pulse-photo." + detected_format,
            image_data,
        )}
    )
    x_api_request(
        "POST",
        append_url,
        body,
        {"Content-Type": "multipart/form-data; boundary=" + boundary},
    )

    finalize_url = (
        "https://api.x.com/2/media/upload/"
        + urllib.parse.quote(media_id, safe="")
        + "/finalize"
    )
    x_api_request("POST", finalize_url)
    return media_id


def x_create_post(text, media_id):
    url = "https://api.x.com/2/tweets"
    payload = {
        "text": text,
        "media": {"media_ids": [media_id]},
    }
    return x_api_request(
        "POST",
        url,
        json.dumps(payload).encode("utf-8"),
        {"Content-Type": "application/json"},
    )


class XOAuthCallbackHandler(BaseHTTPRequestHandler):
    callback_state = None
    callback_code = None
    callback_error = None

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)

        if parsed.path != "/callback":
            self.send_error(404)
            return

        query = parse_qs(parsed.query)
        state = (query.get("state") or [""])[0]
        code = (query.get("code") or [""])[0]
        error = (query.get("error") or [""])[0]

        if error:
            XOAuthCallbackHandler.callback_error = error
            self.send_response(400)
        elif state != XOAuthCallbackHandler.callback_state:
            XOAuthCallbackHandler.callback_error = "state_mismatch"
            self.send_response(400)
        elif not code:
            XOAuthCallbackHandler.callback_error = "missing_code"
            self.send_response(400)
        else:
            XOAuthCallbackHandler.callback_code = code
            self.send_response(200)

        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        if XOAuthCallbackHandler.callback_error:
            self.wfile.write(
                b"Authorization failed. You may close this window."
            )
        else:
            self.wfile.write(
                b"Authorization received. You may close this window."
            )

    def log_message(self, format_string, *args):
        return


def x_authorization_url(state, challenge):
    authorization_params = urllib.parse.urlencode({
        "response_type": "code",
        "client_id": X_CLIENT_ID,
        "redirect_uri": X_OAUTH2_REDIRECT_URI,
        "scope": X_OAUTH2_SCOPES,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    return "https://x.com/i/oauth2/authorize?" + authorization_params


def authorize_x_account():
    if not X_CLIENT_ID:
        raise RuntimeError(
            "Set X_CLIENT_ID before running one-time X authorization."
        )

    verifier = pkce_verifier()
    challenge = pkce_challenge(verifier)
    state = secrets.token_urlsafe(32)
    XOAuthCallbackHandler.callback_state = state
    XOAuthCallbackHandler.callback_code = None
    XOAuthCallbackHandler.callback_error = None

    authorization_url = x_authorization_url(state, challenge)

    try:
        server = HTTPServer(("127.0.0.1", 8765), XOAuthCallbackHandler)
    except OSError as error:
        raise RuntimeError(
            "Could not start the local OAuth callback listener: "
            + str(error)
        )

    server.timeout = 300
    print("Open this authorization URL:")
    print(authorization_url)
    print("Waiting for the callback at:")
    print(X_OAUTH2_REDIRECT_URI)

    try:
        webbrowser.open_new_tab(authorization_url)
    except Exception:
        pass

    try:
        server.handle_request()
    finally:
        server.server_close()

    if XOAuthCallbackHandler.callback_error:
        raise RuntimeError(
            "X authorization callback failed: "
            + XOAuthCallbackHandler.callback_error
        )
    if not XOAuthCallbackHandler.callback_code:
        raise RuntimeError("X authorization timed out without a callback.")

    payload = oauth2_token_request({
        "grant_type": "authorization_code",
        "code": XOAuthCallbackHandler.callback_code,
        "redirect_uri": X_OAUTH2_REDIRECT_URI,
        "code_verifier": verifier,
    })

    refresh_token = payload.get("refresh_token")
    if not refresh_token:
        raise RuntimeError(
            "X did not return a refresh token. Offline access was not granted."
        )

    print("X authorization completed.")
    print("Store the returned refresh token in the GitHub Secret")
    print("X_OAUTH2_REFRESH_TOKEN.")
    print("Returned refresh token:")
    print(refresh_token)
    print("Store X_CLIENT_ID and X_CLIENT_SECRET as GitHub Secrets.")
    print("Enable X only after the refresh secret is configured.")


# ==========================================
# PROFESSIONAL ENTERTAINMENT POSTS
# ==========================================

def make_message(
    category,
    title,
    source,
    summary,
    link,
    story_type="MUSIC UPDATE"
):
    date = datetime.now(timezone.utc).strftime(
        "%d %b %Y · %H:%M UTC"
    )

    title = truncate_text(title, 180)
    source = truncate_text(source, 100)
    summary = truncate_text(summary, 500)
    message = (
        "<b>ENTERTAINMENT PULSE</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<b>" + escape_html(story_type) + "</b> · "
        + escape_html(category) + "\n\n"
        "<b>" + escape_html(title) + "</b>\n\n"
        + escape_html(summary) + "\n\n"
        "<b>Source:</b> " + escape_html(source) + "\n"
        "<b>Updated:</b> " + date + "\n\n"
        "For more details, tap below.\n"
        '<a href="' + escape_html(link) +
        '">Read more</a>'
    )

    if len(message) > MAX_TELEGRAM_PHOTO_CAPTION:
        summary = truncate_text(summary, 380)
        message = (
            "<b>ENTERTAINMENT PULSE</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "<b>" + escape_html(story_type) + "</b> · "
            + escape_html(category) + "\n\n"
            "<b>" + escape_html(title) + "</b>\n\n"
            + escape_html(summary) + "\n\n"
            "<b>Source:</b> " + escape_html(source) + "\n"
            "<b>Updated:</b> " + date + "\n\n"
            "For more details, tap below.\n"
            '<a href="' + escape_html(link) +
            '">Read more</a>'
        )

    return message


def make_x_headline(title):
    headline = clean_text(title)
    headline = re.sub(
        r"(?i)^(\[.*?\]|breaking:|just in:|exclusive:)\s*",
        "",
        headline,
    )
    headline = re.sub(
        r"(?i)\s*(?:\||-|—)\s*(?:billboard|rolling stone|pitchfork|"
        r"the guardian|bbc|google news).*$",
        "",
        headline,
    )
    headline = re.sub(
        r"(?i)\bannounces\b", "has announced", headline
    )
    headline = re.sub(
        r"(?i)\breleases\b", "shares", headline
    )
    headline = re.sub(
        r"(?i)\bdrops\b", "unveils", headline
    )
    headline = re.sub(r"\s+", " ", headline).strip(" -")

    if not headline:
        headline = "Entertainment industry update"

    headline = headline[0].upper() + headline[1:]
    return truncate_text(headline, 120)


def make_x_post(title, summary):
    headline = make_x_headline(title)
    article = clean_text(summary)
    article = re.sub(r"https?://\S+", "", article)
    article_sentences = re.split(r"(?<=[.!?])\s+", article)
    article_sentences = [
        sentence for sentence in article_sentences
        if sentence
        and not re.search(
            r"(?i)\b(?:source:|reported by|via\b|read more|"
            r"for more details|tap below|report from\b|according to\b)",
            sentence,
        )
    ]
    article = " ".join(article_sentences)
    article = re.sub(r"\s+", " ", article).strip(" ,")

    text = headline
    if article:
        text += "\n\n" + article

    if len(text) > X_POST_MAX_LENGTH:
        available = X_POST_MAX_LENGTH - len(headline) - 2
        article = truncate_text(article, max(20, available))
        text = headline + "\n\n" + article

    return text


def send_story(
    category,
    title,
    source,
    summary,
    link,
    photo,
    story_type="MUSIC UPDATE",
    metrics=None
):
    message = make_message(
        category,
        title,
        source,
        summary,
        link,
        story_type
    )

    if photo and len(message) <= 1024:
        try:
            prepared_image = prepare_story_image(
                photo, link, metrics
            )

            if prepared_image:
                image_data, detected_format = prepared_image
                filename = "entertainment-pulse-photo." + detected_format

                response = telegram_request(
                    "sendPhoto",
                    {
                        "chat_id": CHANNEL,
                        "caption": message,
                        "parse_mode": "HTML"
                    },
                    files={
                        "photo": (filename, image_data)
                    }
                )

                if metrics is not None:
                    metrics["telegram_success"] += 1
                    metrics["telegram_response_status"] = "ok"
                    metrics["images_attached"] += 1
                    metrics["source_photographs"] += 1
                print("Published with photo:", title)
                return True

        except Exception as error:
            if metrics is not None:
                metrics["telegram_response_status"] = (
                    "photo upload failed"
                )
            print(
                "Photo could not be sent:",
                safe_error(error),
                "Trying a text post."
            )

    try:
        logo_data = load_logo()
        response = telegram_request(
            "sendPhoto",
            {
                "chat_id": CHANNEL,
                "caption": message,
                "parse_mode": "HTML"
            },
            files={
                "photo": (
                    "entertainment-pulse-logo.png",
                    logo_data
                )
            }
        )
        if metrics is not None:
            metrics["telegram_success"] += 1
            metrics["telegram_response_status"] = "ok"
            metrics["images_attached"] += 1
            metrics["fallback_images"] += 1
        print("Published with official logo:", title)
        return True
    except Exception as error:
        if metrics is not None:
            metrics["telegram_response_status"] = (
                "fallback image upload failed"
            )
        print(
            "Logo fallback could not be sent:",
            safe_error(error),
            "Trying a text post."
        )

    try:
        response = telegram_request("sendMessage", {
            "chat_id": CHANNEL,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": False
        })

        if metrics is not None:
            metrics["telegram_success"] += 1
            metrics["telegram_response_status"] = "ok"
        print("Published:", title)
        return True

    except Exception as error:
        if metrics is not None:
            metrics["telegram_failed"] += 1
            metrics["telegram_response_status"] = "text send failed"
        print(
            "Telegram publishing failed:",
            safe_error(error)
        )
        return False


def send_x_story(title, summary, photo, link, metrics=None):
    if not x_publishing_enabled():
        print("X publishing is paused: no API posting will be attempted.")
        return False

    if not x_credentials_configured():
        print("X publishing skipped: X API credentials are missing.")
        return False

    if not photo:
        print("X publishing skipped: no relevant story image was available.")
        return False

    try:
        prepared = prepare_story_image(photo, link, metrics)
        if not prepared:
            print("X publishing skipped: the story image could not be processed.")
            return False

        image_data, detected_format = prepared
        media_id = x_media_upload(image_data, detected_format)
        text = make_x_post(title, summary)
        x_create_post(text, media_id)

        if metrics is not None:
            metrics["x_success"] += 1
            metrics["x_response_status"] = "ok"
            metrics["images_attached"] += 1
        print("Published to X:", title)
        return True
    except Exception as error:
        if metrics is not None:
            metrics["x_failed"] += 1
            metrics["x_response_status"] = safe_error(error)
        print("X publishing failed:", safe_error(error))
        return False


def ensure_channel_title():
    try:
        telegram_request("setChatTitle", {
            "chat_id": CHANNEL,
            "title": "ENTERTAINMENT PULSE"
        })
        print("Telegram channel title updated to ENTERTAINMENT PULSE.")
    except Exception as error:
        print(
            "Telegram channel title update was skipped:",
            safe_error(error)
        )


# ==========================================
# COLLECT AND PUBLISH ENTERTAINMENT
# ==========================================

def get_article_data(entry):
    article_url = normalize_http_url(entry.get("link", ""))
    candidates = feed_image_candidates(entry)
    photo = None
    article_text = ""

    if not article_url:
        return candidates[0] if candidates else None, article_text

    try:
        page = fetch_article_html(article_url)
        article_text = extract_article_text(page)
        article_images = extract_html_images(page, article_url)

        if article_images:
            photo = article_images[0]
    except Exception as error:
        print(
            "Article content lookup failed:",
            safe_error(error)
        )

    if not photo and candidates:
        photo = candidates[0]

    return photo, article_text


def build_candidate(entry, category, feed_name):
    link = normalize_http_url(entry.get("link", ""))
    title = clean_text(entry.get("title", ""))

    if not link or not title:
        return None

    if not is_entertainment_story(title):
        return None

    source = feed_name
    entry_source = entry.get("source") or {}

    if entry_source.get("title"):
        source = clean_text(entry_source.get("title"))

    feed_summary = clean_text(entry.get("summary", ""))
    photo, article_text = get_article_data(entry)
    summary = make_summary(
        title,
        source,
        feed_summary,
        article_text
    )

    if (
        not is_entertainment_story(title, summary)
        or is_rumor_story(title, summary)
    ):
        return None

    return {
        "category": category,
        "title": title,
        "source": source,
        "summary": summary,
        "article_text": article_text,
        "link": link,
        "photo": photo,
        "story_type": classify_story(title, summary)
    }


def group_candidates(candidates):
    groups = []

    for candidate in candidates:
        matched = None

        for group in groups:
            if event_similarity(
                candidate["title"], group[0]["title"]
            ) >= 0.72:
                matched = group
                break

        if matched is None:
            groups.append([candidate])
        else:
            matched.append(candidate)

    return groups


def merge_candidates(candidates):
    primary = candidates[0]
    sources = []
    feed_summaries = []
    article_texts = []

    for candidate in candidates:
        if candidate["source"] not in sources:
            sources.append(candidate["source"])

        feed_summaries.append(candidate["summary"])

        if candidate["article_text"]:
            article_texts.append(candidate["article_text"])

    source = " · ".join(sources[:3])
    summary = make_summary(
        primary["title"],
        source,
        " ".join(feed_summaries),
        " ".join(article_texts)
    )

    story = primary.copy()
    story["source"] = source
    story["summary"] = summary
    story["story_type"] = classify_story(
        primary["title"], summary
    )
    story["links"] = [
        candidate["link"] for candidate in candidates
    ]
    story["publish_telegram"] = any(
        candidate.get("publish_telegram", True)
        for candidate in candidates
    )
    story["publish_x"] = any(
        candidate.get("publish_x", True)
        for candidate in candidates
    )
    return story


def new_metrics():
    return {
        "run_start": datetime.now(timezone.utc).isoformat(),
        "run_completion": "",
        "run_succeeded": False,
        "run_failed": False,
        "next_scheduled_configured": (
            os.getenv(
                "ENTERTAINMENT_PULSE_SCHEDULE_CONFIGURED", ""
            ).lower() == "true"
        ),
        "source_count": len(SOURCES),
        "sources_success": [],
        "sources_failed": [],
        "new_stories_discovered": 0,
        "stories_reviewed": 0,
        "duplicates_skipped": 0,
        "irrelevant_rejected": 0,
        "stories_approved": 0,
        "telegram_success": 0,
        "telegram_failed": 0,
        "telegram_response_status": "not needed",
        "x_success": 0,
        "x_failed": 0,
        "x_response_status": (
            "paused" if not x_publishing_enabled()
            else "not needed"
        ),
        "images_attached": 0,
        "source_photographs": 0,
        "photographs_retrieved": 0,
        "photographs_watermarked": 0,
        "fallback_images": 0,
        "image_errors": 0,
    }


def fetch_feed(feed_url, feed_name):
    last_error = "unknown feed error"

    for attempt in range(2):
        try:
            feed = feedparser.parse(feed_url)
            bozo = getattr(feed, "bozo", False)

            if feed.entries or not bozo:
                return feed

            last_error = safe_error(
                getattr(feed, "bozo_exception", Exception(last_error))
            )
        except Exception as error:
            last_error = safe_error(error)

        if attempt == 0:
            time.sleep(1)

    raise RuntimeError(
        feed_name + " feed failed: " + last_error
    )


def collect_entertainment(db, metrics=None):
    new_stories = []
    candidates = []

    if metrics is None:
        metrics = new_metrics()

    metrics["source_count"] = len(SOURCES)

    for feed_name, details in SOURCES.items():
        category, feed_url = details

        try:
            feed = fetch_feed(feed_url, feed_name)
            metrics["sources_success"].append(feed_name)

            if not feed.entries:
                print("No stories available:", feed_name)
                continue

            for entry in feed.entries[:MAX_PER_FEED]:
                metrics["stories_reviewed"] += 1
                candidate = build_candidate(
                    entry, category, feed_name
                )

                if candidate is None:
                    metrics["irrelevant_rejected"] += 1
                    continue

                publish_telegram = (
                    bool(BOT_TOKEN)
                    and not already_published(db, candidate["link"])
                    and not event_exists(db, candidate["title"])
                )
                publish_x = (
                    x_publishing_enabled()
                    and x_credentials_configured()
                    and not already_published_on_x(db, candidate["link"])
                    and not x_event_exists(db, candidate["title"])
                )

                if not publish_telegram and not publish_x:
                    metrics["duplicates_skipped"] += 1
                    continue

                candidate["publish_telegram"] = publish_telegram
                candidate["publish_x"] = publish_x

                candidates.append(candidate)

        except Exception as error:
            metrics["sources_failed"].append(feed_name)
            print(
                "Source temporarily unavailable:",
                feed_name,
                safe_error(error)
            )

    for group in group_candidates(candidates):
        story = merge_candidates(group)
        metrics["stories_approved"] += 1

        telegram_success = False
        x_success = False

        if story.get("publish_telegram", True):
            telegram_success = send_story(
                story["category"],
                story["title"],
                story["source"],
                story["summary"],
                story["link"],
                story["photo"],
                story["story_type"],
                metrics
            )

        if story.get("publish_x", True):
            x_success = send_x_story(
                story["title"],
                story["summary"],
                story["photo"],
                story["link"],
                metrics
            )

        if telegram_success:
            for link in story["links"]:
                remember_story(db, link)

            remember_event(
                db, story["title"], story["link"]
            )

        if x_success:
            for link in story["links"]:
                remember_x_story(db, link, story["title"])

        if telegram_success or x_success:
            new_stories.append(story)

    metrics["new_stories_discovered"] = len(new_stories)
    return new_stories


# ==========================================
# MAIN AUTOMATIC ENTERTAINMENT SYSTEM
# ==========================================

def print_report(metrics):
    print("RUN STATUS")
    print("Run start time:", metrics["run_start"])
    print("Run completion time:", metrics["run_completion"])
    print(
        "Execution succeeded:",
        "yes" if metrics["run_succeeded"] else "no"
    )
    print(
        "Execution failed:",
        "yes" if metrics["run_failed"] else "no"
    )
    print(
        "Next scheduled workflow configured:",
        "yes" if metrics["next_scheduled_configured"] else "no"
    )

    print("SOURCE MONITORING")
    print("Music sources checked:", metrics["source_count"])
    print(
        "Sources successfully accessed:",
        ", ".join(metrics["sources_success"]) or "none"
    )
    print(
        "Sources failed:",
        ", ".join(metrics["sources_failed"]) or "none"
    )
    print(
        "New stories discovered:",
        metrics["new_stories_discovered"]
    )

    print("STORY PROCESSING")
    print("Stories reviewed:", metrics["stories_reviewed"])
    print("Duplicates skipped:", metrics["duplicates_skipped"])
    print("Irrelevant stories rejected:", metrics["irrelevant_rejected"])
    print("Stories approved:", metrics["stories_approved"])

    print("TELEGRAM PUBLISHING")
    print("Stories successfully published:", metrics["telegram_success"])
    print("Failed publications:", metrics["telegram_failed"])
    print(
        "Telegram response status:",
        metrics["telegram_response_status"]
    )
    print("X PUBLISHING")
    print("X stories successfully published:", metrics["x_success"])
    print("X failed publications:", metrics["x_failed"])
    print("X response status:", metrics["x_response_status"])
    print("Images successfully attached:", metrics["images_attached"])

    print("IMAGE PROCESSING")
    print(
        "Photographs retrieved:",
        metrics["photographs_retrieved"]
    )
    print(
        "Photographs successfully watermarked:",
        metrics["photographs_watermarked"]
    )
    print("Fallback images used:", metrics["fallback_images"])
    print("Image-processing errors:", metrics["image_errors"])

    if metrics["run_succeeded"] and not metrics["new_stories_discovered"]:
        print(
            "ENTERTAINMENT PULSE: RUN SUCCESSFUL. No new qualifying "
            "music updates found. No Telegram post was necessary. "
            "Duplicate history preserved. Waiting for the next "
            "scheduled check."
        )
    elif metrics["run_succeeded"] and metrics["new_stories_discovered"]:
        print(
            "ENTERTAINMENT PULSE: New music story published successfully. "
            "Image attached and watermark applied where available. "
            "Publishing history updated."
        )
    else:
        print(
            "ENTERTAINMENT PULSE: RUN FAILED. The exact failing step "
            "is shown above. The system will retry temporary failures "
            "on the next scheduled check."
        )


def main():
    metrics = new_metrics()

    telegram_configured = bool(BOT_TOKEN)
    x_configured = (
        x_publishing_enabled()
        and x_credentials_configured()
    )

    if not telegram_configured and not x_configured:
        metrics["run_failed"] = True
        metrics["run_completion"] = datetime.now(
            timezone.utc
        ).isoformat()
        print("ERROR: No publishing credentials are configured.")
        print_report(metrics)
        return 1

    db = None

    try:
        db = setup_database()
        print("ENTERTAINMENT PULSE scheduled run started.")
        if telegram_configured:
            ensure_channel_title()
        collect_entertainment(db, metrics)

        if telegram_configured and metrics["telegram_failed"]:
            metrics["run_failed"] = True
            print(
                "ENTERTAINMENT PULSE: failing step: "
                "Telegram text publication failed."
            )
        elif x_configured and metrics["x_failed"]:
            metrics["run_failed"] = True
            print(
                "ENTERTAINMENT PULSE: failing step: "
                "X publishing failed."
            )
        elif (
            metrics["source_count"]
            and len(metrics["sources_failed"]) == metrics["source_count"]
        ):
            metrics["run_failed"] = True
            print(
                "ENTERTAINMENT PULSE: failing step: "
                "all music sources failed."
            )
        else:
            metrics["run_succeeded"] = True
    except Exception as error:
        metrics["run_failed"] = True
        print(
            "ENTERTAINMENT PULSE: failing step:",
            safe_error(error)
        )
    finally:
        if db is not None:
            db.close()

        metrics["run_completion"] = datetime.now(
            timezone.utc
        ).isoformat()
        print_report(metrics)

    return 0 if metrics["run_succeeded"] else 1


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "--x-authorize":
        try:
            authorize_x_account()
            sys.exit(0)
        except Exception as error:
            print("X authorization failed:", safe_error(error))
            sys.exit(1)

    sys.exit(main())