# Telegram Automations v2.0

A small, notification-first Python project. It monitors selected services and sends useful alerts to Telegram, without a web server or an always-on Render instance.

## What works by default

| Monitor | Frequency | Behavior |
|---|---|---|
| Epic Games | Every six hours; hourly in December or near expiry | Indian storefront, stable offer IDs, game cover, claim link, original listed price, IST expiry, automatic last-chance reminder. |
| Bitcoin | Hourly | USD and INR, actual 24-hour move, configurable threshold, independent direction cooldowns, optional USD target crossings and sampled sparkline. |
| GitHub releases | Hourly | PhotosBackup, SideStore, LiveContainer. First run records existing releases without spamming. ETag-based conditional requests. |
| Weekly health | Sunday UTC | Execution health and delivery/check counts since the previous digest. Failures also notify after three consecutive failed monitor checks. |
| Steam and GOG | Six-hourly if enabled | Steam 100% discounts and optional GOG giveaway discovery via GamerPower. Verify permanent ownership and terms on the store. |

Optional monitors for websites, RSS/Atom, structured product prices, event fixtures and hosting usage are implemented but require your own source configuration. See [configuration](docs/CONFIGURATION.md). Food and grocery alerts remain a separate project.

## Architecture

```text
GitHub Actions (hourly, minute 07 UTC)
    -> core.runner -> independent monitor adapters
    -> shared HTTP client / Telegram delivery
    -> durable alert-state-v2 Git branch
```

One hourly workflow replaces three recurring workflows. With the default configuration it launches approximately 720 jobs in a 30-day month instead of 3,030 (76.2% fewer), excluding manual runs, tests and dependency updates. Monitoring more sources does increase API requests, even if workflow launches decrease. The project needs one direct Python dependency (`httpx`); pip caching reduces repetitive installation work. No Render instance or keep-alive service is required for the outbound alerts.

State lives on a dedicated `alert-state-v2` branch so operational changes do not pollute `main` or trigger Render deployments. The state branch is public if your repository is public: it contains timestamps, counters, public offer IDs, sampled BTC prices, hashed destination and optional-monitor keys, not raw chat IDs, tokens or configured URLs. It will usually have an hourly state commit. A secret-derived HMAC provides stable opaque IDs, not full encryption. Do not add confidential data to state. Set a stable `STATE_KEY` secret before first live run, independent of the bot token.

Each successful recipient is checkpointed before attempting the next. State persists even after partial failures when the GitHub job can still run its final step. Telegram does not provide exactly-once sending: a crash, cancellation, ambiguous timeout, or failed state push can still lead to duplicate delivery or a missed short-lived offer. We intentionally do not blindly retry ambiguous POST errors. Corrupt state causes a visible failure rather than silently resetting alert history.

## Installation

Python 3.12 is used on GitHub Actions. Install locally:

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m core.runner --mode dry-run
```

The `.env.example` is documentation, not an automatically loaded file. Export values from your shell when running locally. Dry-run checks configured APIs but does not send messages or change persisted state. Live runs need your own Telegram credentials. Do not run a local live copy concurrently with the GitHub workflow.

On GitHub, add repository Actions secrets `BOT_TOKEN` and `TELEGRAM_CHAT_ID`. Existing `EPIC_GAMES_CHAT_IDS`, `STEAM_GAMES_CHAT_IDS`, and `COINGECKO_API_KEY` are supported. Set a separate random `STATE_KEY` before the first live run. The Actions token must have permission to create and update `alert-state-v2`. Configure optional monitors and switches in [the configuration guide](docs/CONFIGURATION.md).

Open **Actions > Telegram Automations v2 > Run workflow**. Choose:

- `dry-run`: API checks and safe log summaries only.
- `test`: API checks followed by a confirmation message to the personal chat, only if all enabled checks succeed. No durable state changes.
- `live`: send eligible alerts and save delivery/state checkpoints.

The production monitor runs only on the default branch. Tests run on pull requests without production credentials. See [upgrade and hosting instructions](UPGRADE.md) before merging this replacement over v1.

## Telegram display

Messages use escaped HTML, concise headers, human-readable IST times and real URL buttons. Epic/GOG offers attempt a cover image and fall back to text if Telegram explicitly rejects the photo. No buttons promise an action that needs a live bot callback. An expiry reminder is automatic; the project cannot know whether you claimed a game.

Example (fictional offer):

```text
🎮 EPIC GAMES · FREE TO CLAIM

Example Game
Original price: ₹1,999 (strikethrough)
Price: FREE
Claim by: Thu, 10 Dec 2026 · 09:30 PM IST

[Claim on Epic Games]
```

Bitcoin alert example (fictional values):

```text
📉 BITCOIN · MARKET ALERT

$95,000.00
₹8,075,000
24h change: -4.10%
Recent sampled prices: ▇█▆▅▃▁

[View market]
```

## Limitations and maintenance

- GitHub's public standard runners are free, but schedule execution is best-effort. Checks can be delayed or skipped. Public-repository schedules can be disabled after 60 days of inactivity; inspect the Actions tab periodically.
- Epic and Steam sources are store endpoints/HTML and may change. India is requested, but always verify regional availability and current prices before claiming. Steam 100% discounts may be trials. GamerPower is a third-party source, not ownership verification.
- BTC 24-hour change is a rolling change, not a prediction. The sparkline is sampled by this monitor; it does not claim to show exact intraday highs or lows. Rate limits and delayed prices can cause skipped checks.
- Optional price tracking supports single-variant pages that expose matching-currency `Offer` JSON-LD, not every retailer. Use permitted APIs or pages. Event and usage adapters need user-supplied valid feeds. No automatic retail purchasing, account login, game claiming, financial execution or library access.
- Telegram cannot receive inline callback actions when the old web server is removed. The project is outbound-only; remove old command menu entries in BotFather.
- Enable GitHub Dependabot alerts and review dependency update PRs. CI compiles code, runs tests and checks installed package consistency; it does not constitute a live service or security audit.

## Sources

- [Telegram Bot API](https://core.telegram.org/bots/api)
- [GitHub scheduled workflow guidance](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)
- [GitHub Actions billing](https://docs.github.com/en/actions/concepts/billing-and-usage)
- [GitHub releases API](https://docs.github.com/en/rest/releases/releases)
- [CoinGecko simple price API](https://docs.coingecko.com/reference/simple-price)
- [GamerPower API](https://www.gamerpower.com/api-read) (attributed in GOG notifications)
- [Render free plan](https://render.com/docs/free)

MIT license. See [contributing](CONTRIBUTING.md) and [changelog](CHANGELOG.md).
