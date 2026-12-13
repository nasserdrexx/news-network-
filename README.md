# Entertainment Pulse

Entertainment Pulse is an automated Telegram entertainment channel for
Uganda, Africa and international celebrity, fashion, music, film,
television and pop-culture stories.

## Publishing flow

- The GitHub Actions workflow checks entertainment RSS feeds every five
  minutes and publishes each qualifying story as an individual Telegram
  post.
- Stories are grouped only when separate outlets cover the same underlying
  event, preventing repetitive posts without creating roundups or bulletins.
- Relevance filtering excludes general political, economic and unrelated
  news, and rejects unverified rumor language.
- Complete summaries are assembled from feed excerpts and article text.
- Posts use the `BREAKING ENTERTAINMENT NEWS`, `CELEBRITY NEWS`,
  `FASHION UPDATE` or `ENTERTAINMENT UPDATE` label, include a
  `Why this is important` section and attribute the source.
- The original article photograph is preferred, validated and branded with
  a small Entertainment Pulse watermark. If no photograph is available,
  the official channel logo is used as a fallback. If image upload fails,
  the story text is still published.
- SQLite history prevents repeated links and event publication.

## Official identity

The reusable official identity is stored at:

- `assets/entertainment-pulse-logo.svg`
- `assets/entertainment-pulse-logo.png`
- `assets/entertainment-pulse-watermark.png`

Run `python scripts/generate_logo.py` after changing the Pillow-based PNG
logo generator.

## Local setup

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Set `TELEGRAM_BOT_TOKEN` in the GitHub repository secrets or local
environment. Never commit the bot token. `TELEGRAM_CHANNEL` is optional;
when omitted, the existing channel target is retained.

## Source coverage

Configured sources include Ugandan and African Google News entertainment
searches, BBC Entertainment, Billboard, Rolling Stone, Variety, The Guardian
Culture, Vogue and Fashionista.
