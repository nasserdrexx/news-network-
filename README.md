# Entertainment Pulse

Entertainment Pulse is a music-only Telegram news channel for Uganda,
Africa and the international music industry. The channel prioritizes
Ugandan Afrobeats and Afropop, followed by African music scenes and major
international music news.

## Publishing flow

- GitHub Actions checks configured music sources every five minutes.
- Each qualifying story is published separately; no bulletins are created.
- Ugandan music has the highest source priority.
- General celebrity gossip, politics, fashion, film and unrelated
  entertainment are excluded.
- Rumour language is rejected and confirmed information is described as
  confirmed.
- Posts contain an original summary, source attribution, a
  `Why this is important` section, the sentence
  `For more details, tap below.` and a link labelled exactly `Read more`.
- Original article photographs are preferred. The photograph is validated,
  resized and branded with the transparent Entertainment Pulse watermark.
- The official logo is used as a fallback image. A failed image upload does
  not prevent the text story from being sent.

## Cloud operation

The primary execution service is GitHub Actions. The scheduled workflow
wakes every five minutes, checks sources, publishes qualifying stories and
finishes. It does not require a Codespace, computer or phone to remain on.

GitHub Actions scheduled runs can be delayed, especially during periods of
high platform load. The workflow therefore reports scheduling limitations
honestly rather than promising real-time delivery.

## Duplicate protection and persistence

The tracked `news_seen.db` SQLite database is restored by the workflow
checkout and committed after successful publishing. URLs are normalized,
tracking parameters are removed and related event titles are compared to
detect syndicated copies. A story is recorded only after Telegram confirms
successful delivery.

The workflow has a single concurrency group, so overlapping executions do
not overwrite the publishing history. The workflow commit/push step is
performed only after the publisher succeeds.

## Source monitoring

Configured sources include:

- Ugandan music, releases, collaborations, concerts and industry queries.
- Nigerian Afrobeats, Ghanaian music, South African Amapiano, Tanzanian
  Bongo Flava, Kenyan music and other African music queries.
- Public X music updates surfaced through permitted Google News search
  access.
- Billboard, Rolling Stone, Pitchfork, Music Business Worldwide and
  Guardian Music feeds.

The source list is intentionally music-focused. A source failure does not
stop the remaining sources from being checked.

## Brand assets

- `assets/entertainment-pulse-logo.svg`
- `assets/entertainment-pulse-logo.png`
- `assets/entertainment-pulse-avatar.png`
- `assets/entertainment-pulse-banner.png`
- `assets/entertainment-pulse-watermark.png`

The vector master and PNG outputs use a consistent navy, gold, cyan and
coral system. The mark combines a global ring, a music pulse and a play
symbol.

Run `python scripts/generate_logo.py` to regenerate the PNG outputs.

## Local setup

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Set `TELEGRAM_BOT_TOKEN` in GitHub repository secrets or the local
environment. `TELEGRAM_CHANNEL` is optional; when omitted, the
`@entertainment_pulse` target is used. Never commit the bot token.

## Operational reporting

Every scheduled execution prints:

- run start/completion time and success/failure;
- configured schedule status;
- source access success/failure and story discovery counts;
- story review, duplicate, relevance and approval counts;
- Telegram success/failure, response status and image attachment counts;
- photograph retrieval, watermarking, fallback and image error counts.

When no qualifying story exists, the run reports success and sends no
Telegram message. Temporary source, network, image and Telegram failures
are retried where appropriate and reported in the GitHub Actions log.
