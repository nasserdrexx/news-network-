
import os
import re
import json
import time
import sqlite3
import html
import urllib.request
import urllib.parse
import urllib.error
import feedparser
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


def get_image(entry):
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


def safe_error(error):
    if isinstance(error, urllib.error.HTTPError):
        return "HTTP " + str(error.code)

    if isinstance(error, urllib.error.URLError):
        return "network error"

    message = str(error)

    if BOT_TOKEN:
        message = message.replace(BOT_TOKEN, "[REDACTED]")

    return message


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

def make_message(category, title, source, summary, link):
    date = datetime.now(timezone.utc).strftime(
        "%d %b %Y · %H:%M UTC"
    )

    message = (
        "🔴 <b>NEWS NETWORK</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "📰 <b>" + escape_html(title) + "</b>\n\n"
        + escape_html(summary) + "\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "📂 <b>Category:</b> " + escape_html(category) + "\n"
        "🌍 <b>Source:</b> " + escape_html(source) + "\n"
        "🕒 <b>Updated:</b> " + date + "\n\n"
        '<a href="' + escape_html(link) +
        '">🔗 READ FULL STORY ↗</a>\n\n'
        "<i>NEWS NETWORK | Uganda • Africa • World</i>"
    )

    return message


def send_story(category, title, source, summary, link, photo):
    message = make_message(
        category, title, source, summary, link
    )

    # Telegram photo captions have a 1024-character limit.

    if photo and len(message) <= 1024:
        try:
            image_data, detected_format = download_image(photo, link)
            filename = "photo." + detected_format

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
        "🌍 <b>NEWS NETWORK</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "📢 <b>30-MINUTE NEWS BULLETIN</b>\n\n"
    )

    for story in stories:
        item = (
            "📰 <b>" + escape_html(story["title"]) + "</b>\n"
            "Source: " + escape_html(story["source"]) + "\n"
            '<a href="' + escape_html(story["link"]) +
            '">READ STORY ↗</a>\n\n'
        )

        if len(message) + len(item) > 3800:
            break

        message += item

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

def collect_news(db):
    new_stories = []

    for feed_name, details in SOURCES.items():
        category, feed_url = details

        try:
            feed = feedparser.parse(feed_url)

            if not feed.entries:
                print("No stories available:", feed_name)
                continue

            for entry in feed.entries[:MAX_PER_FEED]:
                link = entry.get("link", "").strip()
                title = clean_text(
                    entry.get("title", "")
                )

                if not link or not title:
                    continue

                if already_published(db, link):
                    continue

                source = feed_name

                if entry.get("source", {}).get("title"):
                    source = clean_text(
                        entry.get("source", {}).get("title")
                    )

                summary = clean_text(
                    entry.get("summary", "")
                )

                if not summary:
                    summary = (
                        "Read the original report using "
                        "the link below."
                    )

                summary = summary[:450]

                print("Checking image:", title)
                photo = get_image(entry)

                success = send_story(
                    category,
                    title,
                    source,
                    summary,
                    link,
                    photo
                )

                if success:
                    remember_story(db, link)

                    new_stories.append({
                        "title": title,
                        "source": source,
                        "link": link
                    })

        except Exception:
            print("Source temporarily unavailable:", feed_name)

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