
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

def get_image(entry):
    # First: images supplied directly by the RSS feed.

    for item in entry.get("media_content", []):
        url = item.get("url")
        if url:
            return urllib.parse.urljoin(
                entry.get("link", ""), url
            )

    for item in entry.get("media_thumbnail", []):
        url = item.get("url")
        if url:
            return urllib.parse.urljoin(
                entry.get("link", ""), url
            )

    for item in entry.get("enclosures", []):
        url = item.get("href")
        if url and item.get("type", "").startswith("image/"):
            return urllib.parse.urljoin(
                entry.get("link", ""), url
            )

    # Second: look for an image inside the RSS summary.

    summary = entry.get("summary", "") or ""

    match = re.search(
        r'<img[^>]+src=["\']([^"\']+)["\']',
        summary,
        re.IGNORECASE
    )

    if match:
        return urllib.parse.urljoin(
            entry.get("link", ""), html.unescape(match.group(1))
        )

    # Third: look for the article's preview image.

    article_url = entry.get("link", "")

    if not article_url.startswith(("http://", "https://")):
        return None

    try:
        request = urllib.request.Request(
            article_url,
            headers={
                "User-Agent": "Mozilla/5.0 NEWS-NETWORK/1.0"
            }
        )

        with urllib.request.urlopen(
            request, timeout=12
        ) as response:
            page = response.read(500000).decode(
                "utf-8", errors="ignore"
            )

        patterns = [
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
            r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']twitter:image["\']'
        ]

        for pattern in patterns:
            match = re.search(
                pattern, page, re.IGNORECASE
            )

            if match:
                image_url = html.unescape(match.group(1))

                if image_url.startswith(("http://", "https://")):
                    return image_url

    except Exception:
        pass

    return None


# ==========================================
# TELEGRAM CONNECTION
# ==========================================

def telegram_request(method, data):
    url = (
        "https://api.telegram.org/bot"
        + BOT_TOKEN + "/" + method
    )

    request = urllib.request.Request(
        url,
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )

    try:
        with urllib.request.urlopen(
            request, timeout=30
        ) as response:
            result = json.loads(
                response.read().decode("utf-8")
            )

        if not result.get("ok"):
            raise Exception("Telegram rejected the request.")

        return result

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
            telegram_request("sendPhoto", {
                "chat_id": CHANNEL,
                "photo": photo,
                "caption": message,
                "parse_mode": "HTML"
            })

            print("Published with photo:", title)
            return True

        except Exception:
            print("Photo could not be sent. Trying text post.")

    try:
        telegram_request("sendMessage", {
            "chat_id": CHANNEL,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": False
        })

        print("Published:", title)
        return True

    except Exception:
        print("Telegram publishing failed. Check connection and permissions.")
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