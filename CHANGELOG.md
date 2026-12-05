# Changelog

## 2.0.0 (proposed release)

- Replace legacy inbound commands and always-on web server with notification-first scheduled monitors.
- Consolidate recurring checks into one hourly workflow, one direct runtime dependency, and pip caching.
- Preserve legacy Epic and BTC state on migration; isolate new state on a machine-managed branch.
- Epic: India regional query, stable offer ID, original listed price, photo, IST expiry and last-chance reminder; optional upcoming alerts.
- BTC: USD/INR, independent direction cooldowns, configurable threshold and targets, stale-price validation, sampled sparkline.
- Steam: fix the empty-state transition bug, opt-in and explicit offer-term caveat.
- GitHub releases: ETag conditional checks and silent first-run baseline.
- GOG discovery, website uptime, RSS, product price, fixture/release and hosting-usage adapters.
- Shared bounded HTTP reads/retries, Telegram HTML escaping, URL buttons, photo fallback, per-recipient delivery checkpoints, sanitized logs.
- Weekly health report and repeated-failure notifications; dry-run and test modes.
- Remove old user database from the active tree; no history rewrite. Add test CI, Dependabot configuration, migration guide and MIT license.
