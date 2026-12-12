# NEWS NETWORK

NEWS NETWORK is an automated Telegram news platform covering Uganda,
Africa and international developments across politics, business,
technology, sports, entertainment, health, education, science,
environment and security.

## Publishing flow

- The GitHub Actions workflow checks configured RSS feeds every five minutes.
- Stories are grouped by underlying event before publication so repeated
  coverage from several outlets becomes one stronger post.
- Complete summaries are assembled from feed excerpts and article text.
- Stories receive a MAJOR NEWS, BREAKING NEWS or NEWS UPDATE label and
  include source attribution.
- The source article's original photograph is extracted from its page,
  prioritizing `og:image` and `twitter:image`, and validated before
  publication. A small official NEWS NETWORK watermark is added without
  changing the photograph's dimensions. If no valid photograph is
  available, the story is published as text-only.
- The existing SQLite history prevents repeated links and event publication.
- A combined 30-minute bulletin is retained through `bulletin_state.json`.

## Official logo

The reusable official identity is stored at:

- `assets/news-network-logo.svg`
- `assets/news-network-logo.png`

Run `python scripts/generate_logo.py` after changing the Pillow-based PNG
logo generator.

## Local setup

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Set `TELEGRAM_BOT_TOKEN` in the GitHub repository secrets or local
environment. Never commit the bot token.

## Future preferences

The SQLite `category_preferences` table and preference helper functions
prepare private per-reader category choices. The public channel remains
unrestricted and continues to cover every configured category.
