
import os
import re
import json
import time
import sqlite3
import html
import hashlib
import io
import sys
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
# PROFESSIONAL ENTERTAINMENT POSTS
# ==========================================

def make_importance(story_type):
    if story_type == "BREAKING MUSIC NEWS":
        return (
            "This confirmed music development could immediately "
            "change the artist or industry story and deserves close attention."
        )

    if story_type == "MUSIC RELEASE":
        return (
            "This verified release adds a new work to the artist's "
            "catalog and gives listeners a current music update."
        )

    if story_type == "MUSIC EVENT":
        return (
            "This confirmed event gives fans key information about "
            "a live performance, tour or music festival."
        )

    if story_type == "MUSIC ACHIEVEMENT":
        return (
            "This confirmed achievement marks a measurable music "
            "chart, award or career milestone."
        )

    if story_type == "MUSIC INDUSTRY":
        return (
            "This development affects music business, distribution, "
            "rights or the wider international music industry."
        )

    return (
        "This update adds a confirmed development to current "
        "musician, artist and music-industry coverage."
    )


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
    importance = make_importance(story_type)
    message = (
        "<b>ENTERTAINMENT PULSE</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<b>" + escape_html(story_type) + "</b> · "
        + escape_html(category) + "\n\n"
        "<b>" + escape_html(title) + "</b>\n\n"
        + escape_html(summary) + "\n\n"
        "<b>Why this is important</b>\n"
        + escape_html(importance) + "\n\n"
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
            "<b>Why this is important</b>\n"
            + escape_html(importance) + "\n\n"
            "<b>Source:</b> " + escape_html(source) + "\n"
            "<b>Updated:</b> " + date + "\n\n"
            "For more details, tap below.\n"
            '<a href="' + escape_html(link) +
            '">Read more</a>'
        )

    return message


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

                if already_published(db, candidate["link"]):
                    metrics["duplicates_skipped"] += 1
                    continue

                if event_exists(db, candidate["title"]):
                    metrics["duplicates_skipped"] += 1
                    continue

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

        success = send_story(
            story["category"],
            story["title"],
            story["source"],
            story["summary"],
            story["link"],
            story["photo"],
            story["story_type"],
            metrics
        )

        if success:
            for link in story["links"]:
                remember_story(db, link)

            remember_event(
                db, story["title"], story["link"]
            )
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

    if not BOT_TOKEN:
        metrics["run_failed"] = True
        metrics["run_completion"] = datetime.now(
            timezone.utc
        ).isoformat()
        print("ERROR: Telegram bot token is missing.")
        print_report(metrics)
        return 1

    db = None

    try:
        db = setup_database()
        print("ENTERTAINMENT PULSE scheduled run started.")
        ensure_channel_title()
        collect_entertainment(db, metrics)

        if metrics["telegram_failed"]:
            metrics["run_failed"] = True
            print(
                "ENTERTAINMENT PULSE: failing step: "
                "Telegram text publication failed."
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
    sys.exit(main())