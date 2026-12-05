# Configuration reference

In GitHub: Settings > Secrets and variables > Actions. Secrets contain credentials and personal source configuration; variables are nonsecret settings. Do not commit real values or paste them into issues.

## Required / existing secrets

| Secret | Meaning |
|---|---|
| BOT_TOKEN | Telegram BotFather token. Rotate if the old server logged it. |
| TELEGRAM_CHAT_ID | Personal chat ID for BTC, releases, health and optional monitors. |
| EPIC_GAMES_CHAT_IDS | Optional comma-separated recipients; falls back to personal chat. Preserve existing recipients if you use them. |
| STEAM_GAMES_CHAT_IDS | Optional comma-separated recipients; falls back to personal chat. |
| COINGECKO_API_KEY | Optional CoinGecko Demo API key. Used as a request header. |
| STATE_KEY | Recommended stable random secret, independent from bot token, for state identifiers. Set before the first live run. |

Generate a random state key on your own machine:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Changing STATE_KEY after first live run invalidates old recipient and private monitor identifiers. If omitted, the bot token is used, so rotating BOT_TOKEN would invalidate them. Keep the same state key when you rotate the token. Do not reuse your actual bot token as STATE_KEY.

## Optional repository variables

| Variable | Default |
|---|---|
| ENABLE_BTC | true |
| ENABLE_EPIC | true |
| ENABLE_STEAM | false |
| ENABLE_GOG | false |
| ENABLE_RELEASES | true |
| ENABLE_HEALTH_REPORT | true |
| BTC_THRESHOLD | 3 (percentage points) |
| BTC_COOLDOWN_HOURS | 24, per direction |
| BTC_USD_TARGETS | unset; comma-separated numeric USD prices, e.g. 80000,100000 |
| EPIC_EXPIRY_REMINDERS | true |
| EPIC_UPCOMING | false |
| GITHUB_RELEASE_REPOS | g8row/PhotosBackup,SideStore/SideStore,LiveContainer/LiveContainer |
| GITHUB_PRERELEASES | false |

Set ENABLE_RELEASES=false to disable release notifications. To watch other public repos or sideloaded apps, replace GITHUB_RELEASE_REPOS with a comma-separated list of trusted owner/repo values. GitHub releases are not every update to every app; apps must publish GitHub releases. First check is a baseline.

## Optional JSON secrets

All are JSON arrays; at most 20 entries per array and 35 monitors in total. The sample `example.com` domains are placeholders and must be replaced. Only use authorized HTTPS sources. Do not put credentials in a URL. These adapters do not include provider-specific authentication, paid subscriptions or accounts. Use a trusted sanitized read-only feed if an upstream requires authentication. Optional monitors send to TELEGRAM_CHAT_ID. Monitor schedule is best-effort.

### Website uptime (hourly)

`UPTIME_MONITORS_JSON`

```json
[{"name":"My website","url":"https://example.com/health"}]
```

Two consecutive failed checks trigger a downtime alert; the next success sends recovery. HTTP success is not proof of full business functionality. Do not point this monitor at a free service that you want to remain asleep. Use a dedicated monitoring provider for critical services or faster checks.

### RSS / Atom (every six hours)

`RSS_MONITORS_JSON`

```json
[{"name":"SAP learning","url":"https://example.com/feed.xml","keywords":["ABAP","RAP","CDS","BTP"]}]
```

Find an actual RSS/Atom feed from a trusted publisher. The keyword filter matches titles. First check baselines existing items. Use an empty keyword list for all titles. Other topic feeds can be added without code changes.

### Product price (every six hours)

`PRICE_MONITORS_JSON`

```json
[{"name":"Accessory","url":"https://example.com/product","currency":"INR","target":999}]
```

Checks a single matching-currency JSON-LD Offer. Sends on crossing the target, or if already at/below target during the first check. It rejects ambiguous multiple prices rather than guessing. Client-rendered or blocked pages require an authorized alternative source.

### Football fixtures, films and episodes (hourly)

`EVENT_MONITORS_JSON`

```json
[{"name":"Football","url":"https://example.com/fixtures.json","lead_minutes":120},{"name":"Series releases","url":"https://example.com/releases.json","lead_minutes":1440}]
```

Feed response contract: an array of objects with unique `id`, `title`, offset-aware `starts_at` ISO datetime, and optional HTTPS `url`:

```json
[{"id":"fixture-1","title":"Example match","starts_at":"2026-12-12T20:00:00+05:30","url":"https://example.com/fixture"}]
```

The event adapter only reminds about future events within the configured lead time. Use a lead time greater than the hourly polling interval to allow scheduling delays. It cannot guarantee reminders exactly 30 minutes before kickoff. Actual fixture/movie providers and credentials are not supplied.

### Hosting usage (every six hours)

`USAGE_MONITORS_JSON`

```json
[{"name":"Hosting quota","url":"https://example.com/usage.json","threshold_percent":80,"dashboard_url":"https://example.com/dashboard"}]
```

Trusted source response contract:

```json
{"used":600,"limit":750}
```

Units must be the same for both fields. Sends when crossing the threshold; re-arms when usage drops below it. This is an adapter, not a verified direct Render billing API. Until a trusted quota source is configured, use the Render dashboard manually.
