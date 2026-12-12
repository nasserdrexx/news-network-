
import os
import re
import json
import time
import sqlite3
import html
import hashlib
import io
import urllib.request
import urllib.parse
import urllib.error
import feedparser
from PIL import Image, ImageOps
from html.parser import HTMLParser
from datetime import datetime, timezone

# ==========================================
# NEWS NETWORK SETTINGS
# ==========================================

BOT_TOKEN = "".join(
    os.getenv("TELEGRAM_BOT_TOKEN", "").split()
)

CHANNEL = "@news_network_ug"

CHECK_EVERY = 300
BULLETIN_EVERY = 1800
MAX_PER_FEED = 1

DATABASE = "news_seen.db"

MAX_IMAGE_BYTES = 10 * 1024 * 1024
IMAGE_USER_AGENT = "Mozilla/5.0 NEWS-NETWORK/1.0"
LOGO_PATH = os.path.join("assets", "news-network-logo.png")
MAX_TELEGRAM_PHOTO_CAPTION = 1024

PUBLIC_CATEGORIES = (
    "Uganda",
    "Africa",
    "International",
    "Politics",
    "Business",
    "Technology",
    "Sports",
    "Entertainment",
    "Health",
    "Education",
    "Science",
    "Environment",
    "Security",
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
    "Uganda": (
        "Uganda",
        google_news("Uganda news New Vision Daily Monitor NBS Pulse")
    ),
    "Africa": (
        "Africa",
        google_news("latest Africa news")
    ),
    "World": (
        "International",
        google_news("latest world international news")
    ),
    "BBC World": (
        "International",
        "https://feeds.bbci.co.uk/news/world/rss.xml"
    ),
    "BBC Africa": (
        "Africa",
        "https://feeds.bbci.co.uk/news/world/africa/rss.xml"
    ),
    "BBC Business": (
        "Business",
        "https://feeds.bbci.co.uk/news/business/rss.xml"
    ),
    "BBC Technology": (
        "Technology",
        "https://feeds.bbci.co.uk/news/technology/rss.xml"
    ),
    "BBC Sports": (
        "Sports",
        "https://feeds.bbci.co.uk/sport/rss.xml"
    ),
    "Sports": (
        "Sports",
        google_news("latest world football sports news")
    ),
    "Business": (
        "Business",
        google_news("latest global business economy news")
    ),
    "Technology": (
        "Technology",
        google_news("latest technology science AI news")
    ),
    "Entertainment": (
        "Entertainment",
        google_news("latest entertainment music film news")
    ),
    "Health": (
        "Health",
        google_news("latest global health news")
    ),
    "Education": (
        "Education",
        google_news("latest education news")
    ),
    "Environment": (
        "Environment",
        google_news("latest climate environment news")
    ),
    "Politics": (
        "Politics",
        google_news("latest politics government news Uganda Africa world")
    ),
    "Security": (
        "Security",
        google_news("latest public safety security news Uganda Africa")
    ),
    "Science": (
        "Science",
        google_news("latest science discoveries research news")
    ),
}


# ==========================================
# DATABASE / DUPLICATE PROTECTION
# ==========================================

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

    db.commit()
    return db


def already_published(db, link):
    result = db.execute(
        "SELECT link FROM published WHERE link = ?",
        (link,)
    ).fetchone()

    return result is not None


def remember_story(db, link):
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
        raise ValueError("Unknown NEWS NETWORK category.")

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

            if metadata_name in (
                "og:image",
                "twitter:image",
                "twitter:image:src"
            ):
                content = attributes.get("content", "")

                if content:
                    self.meta_images.append(content)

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

    for image_url in parser.meta_images + parser.img_images:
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

    if candidates:
        return candidates[0]

    article_url = normalize_http_url(article_url)

    if not article_url:
        return None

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

    return None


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
                    72, min(180, int(min(width, height) * 0.18))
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


def prepare_story_image(photo, article_link):
    if photo:
        try:
            image_data, _ = download_image(photo, article_link)
            return brand_photo(image_data, load_logo())
        except Exception as error:
            print(
                "Photograph could not be branded:",
                safe_error(error),
                "Using the official logo."
            )

    return load_logo(), "png"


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


def importance_for(category, title, summary):
    category = clean_text(category)
    title_lower = clean_text(title).lower()
    summary_lower = clean_text(summary).lower()

    if category == "Business":
        return (
            "This matters because business and economic developments "
            "can affect prices, jobs and household budgets."
        )

    if category == "Technology":
        return (
            "This matters because technology developments can affect "
            "services, access, jobs and everyday use."
        )

    if category == "Health":
        return (
            "This matters because health developments can affect "
            "access to care, public wellbeing and health decisions."
        )

    if category == "Education":
        return (
            "This matters because education developments can affect "
            "students, parents, teachers and schools."
        )

    if category == "Environment":
        return (
            "This matters because environmental developments can affect "
            "communities, public health and natural resources."
        )

    if category == "Security":
        return (
            "This matters because public safety and security developments "
            "can affect communities and public services."
        )

    if category == "Politics":
        return (
            "This matters because government and public decisions can "
            "affect services, institutions and everyday life."
        )

    if category == "Sports":
        return (
            "This matters to readers following competition, team "
            "performance and the wider sports community."
        )

    if category == "Entertainment":
        return (
            "This matters to readers following the people and cultural "
            "events shaping entertainment."
        )

    if category == "Science":
        return (
            "This matters because scientific developments can improve "
            "understanding and inform future decisions."
        )

    if any(word in title_lower + " " + summary_lower for word in (
        "war", "attack", "crisis", "emergency", "disaster",
        "outbreak", "election", "court"
    )):
        return (
            "This matters because it reports a significant development "
            "that may affect public safety, institutions or public life."
        )

    return (
        "This matters because it reports a significant development "
        "for readers following " + category.lower() + " news."
    )


def classify_story(title, summary):
    text = (clean_text(title) + " " + clean_text(summary)).lower()

    if any(word in text for word in (
        "breaking", "just in", "developing", "urgent",
        "emergency alert", "live update"
    )):
        return "BREAKING NEWS"

    if any(word in text for word in (
        "president", "parliament", "election", "government",
        "cabinet", "court", "war", "attack", "crisis",
        "outbreak", "earthquake", "flood", "drought",
        "collapse", "interest rate", "inflation", "budget",
        "military", "security", "deadly", "fatal"
    )):
        return "MAJOR NEWS"

    return "NEWS UPDATE"


# ==========================================
# TELEGRAM CONNECTION
# ==========================================

def encode_multipart(data, files):
    boundary = "----NEWSNETWORK" + str(time.time_ns())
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
        raise Exception(
            "Telegram API HTTP "
            + str(error.code)
            + "."
        )
    except urllib.error.URLError:
        raise Exception("Telegram network request failed.")
    except Exception:
        raise Exception(
            "Telegram request failed. Check bot token, "
            "internet connection and channel permissions."
        )


# ==========================================
# PROFESSIONAL NEWS POSTS
# ==========================================

def make_message(
    category,
    title,
    source,
    summary,
    link,
    story_type="NEWS UPDATE",
    importance=""
):
    date = datetime.now(timezone.utc).strftime(
        "%d %b %Y · %H:%M UTC"
    )

    title = truncate_text(title, 180)
    source = truncate_text(source, 100)
    summary = truncate_text(summary, 500)
    importance = truncate_text(
        importance or importance_for(category, title, summary),
        220
    )

    message = (
        "<b>NEWS NETWORK</b>\n"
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
        importance = truncate_text(importance, 160)
        message = (
            "<b>NEWS NETWORK</b>\n"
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
    story_type="NEWS UPDATE",
    importance=""
):
    message = make_message(
        category,
        title,
        source,
        summary,
        link,
        story_type,
        importance
    )

    if photo and len(message) <= 1024:
        try:
            image_data, detected_format = prepare_story_image(
                photo, link
            )
            filename = "news-network-photo." + detected_format

            telegram_request(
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

            print("Published with photo:", title)
            return True

        except Exception as error:
            print(
                "Photo could not be sent:",
                safe_error(error),
                "Trying the official logo."
            )

    if len(message) <= 1024:
        try:
            image_data, detected_format = prepare_story_image(
                None, link
            )
            filename = "news-network-logo." + detected_format

            telegram_request(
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

            print("Published with official logo:", title)
            return True

        except Exception as error:
            print(
                "Official logo could not be sent:",
                safe_error(error),
                "Trying text post."
            )

    try:
        telegram_request("sendMessage", {
            "chat_id": CHANNEL,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": False
        })

        print("Published:", title)
        return True

    except Exception as error:
        print(
            "Telegram publishing failed:",
            safe_error(error)
        )
        return False


# ==========================================
# 30-MINUTE NEWS BULLETIN
# ==========================================

def send_bulletin(stories):
    if not stories:
        return

    message = (
        "<b>NEWS NETWORK</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<b>30-MINUTE NEWS BULLETIN</b>\n\n"
    )

    for story in stories:
        item = (
            "<b>" + escape_html(story["story_type"]) + "</b> · "
            + escape_html(story["category"]) + "\n"
            "<b>" + escape_html(story["title"]) + "</b>\n"
            + escape_html(truncate_text(story["summary"], 240)) + "\n"
            "<b>Why this is important</b>\n"
            + escape_html(
                truncate_text(story["importance"], 130)
            ) + "\n"
            "<b>Source:</b> " + escape_html(story["source"]) + "\n"
            "For more details, tap below.\n"
            '<a href="' + escape_html(story["link"]) +
            '">Read more</a>\n\n'
        )

        if len(message) + len(item) > 3800:
            break

        message += item

    try:
        logo_data = load_logo()
        telegram_request(
            "sendPhoto",
            {
                "chat_id": CHANNEL,
                "caption": (
                    "<b>NEWS NETWORK</b>\n"
                    "<b>30-MINUTE NEWS BULLETIN</b>"
                ),
                "parse_mode": "HTML"
            },
            files={
                "photo": ("news-network-logo.png", logo_data)
            }
        )
    except Exception as error:
        print(
            "Bulletin logo could not be sent:",
            safe_error(error)
        )

    try:
        telegram_request("sendMessage", {
            "chat_id": CHANNEL,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": True
        })

        print("30-minute bulletin published.")

    except Exception:
        print("Bulletin publishing failed.")


# ==========================================
# COLLECT AND PUBLISH NEWS
# ==========================================

def get_article_data(entry):
    article_url = normalize_http_url(entry.get("link", ""))
    candidates = feed_image_candidates(entry)
    photo = candidates[0] if candidates else None
    article_text = ""

    if not article_url:
        return photo, article_text

    try:
        page = fetch_article_html(article_url)
        article_text = extract_article_text(page)

        if not photo:
            article_images = extract_html_images(page, article_url)

            if article_images:
                photo = article_images[0]
    except Exception as error:
        print(
            "Article content lookup failed:",
            safe_error(error)
        )

    return photo, article_text


def build_candidate(entry, category, feed_name):
    link = normalize_http_url(entry.get("link", ""))
    title = clean_text(entry.get("title", ""))

    if not link or not title:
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

    return {
        "category": category,
        "title": title,
        "source": source,
        "summary": summary,
        "article_text": article_text,
        "link": link,
        "photo": photo,
        "story_type": classify_story(title, summary),
        "importance": importance_for(category, title, summary)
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
    story["importance"] = importance_for(
        primary["category"], primary["title"], summary
    )
    story["links"] = [
        candidate["link"] for candidate in candidates
    ]
    return story


def collect_news(db):
    new_stories = []
    candidates = []

    for feed_name, details in SOURCES.items():
        category, feed_url = details

        try:
            feed = feedparser.parse(feed_url)

            if not feed.entries:
                print("No stories available:", feed_name)
                continue

            for entry in feed.entries[:MAX_PER_FEED]:
                candidate = build_candidate(
                    entry, category, feed_name
                )

                if candidate is None:
                    continue

                if already_published(db, candidate["link"]):
                    continue

                if event_exists(db, candidate["title"]):
                    continue

                candidates.append(candidate)

        except Exception:
            print("Source temporarily unavailable:", feed_name)

    for group in group_candidates(candidates):
        story = merge_candidates(group)

        success = send_story(
            story["category"],
            story["title"],
            story["source"],
            story["summary"],
            story["link"],
            story["photo"],
            story["story_type"],
            story["importance"]
        )

        if success:
            for link in story["links"]:
                remember_story(db, link)

            remember_event(
                db, story["title"], story["link"]
            )
            new_stories.append(story)

    return new_stories


# ==========================================
# MAIN AUTOMATIC NEWS SYSTEM
# ==========================================

def main():
    if not BOT_TOKEN:
        print("ERROR: Telegram bot token is missing.")
        return

    db = setup_database()

    print("NEWS NETWORK scheduled run started.")

    # Collect and publish new stories.
    stories = collect_news(db)

    # Keep bulletin history between GitHub Actions runs.
    state_file = "bulletin_state.json"

    try:
        with open(state_file, "r") as file:
            state = json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        state = {
            "last_bulletin": 0,
            "pending": []
        }

    state["pending"].extend(stories)

    now = time.time()

    if now - state["last_bulletin"] >= BULLETIN_EVERY:
        send_bulletin(state["pending"])
        state["pending"] = []
        state["last_bulletin"] = now

    with open(state_file, "w") as file:
        json.dump(state, file)

    print("NEWS NETWORK scheduled run completed.")


if __name__ == "__main__":
    main()