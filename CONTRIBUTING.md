# Contributing

1. Create a branch, use Python 3.12, and install `requirements.txt`.
2. Keep monitor parsing separate from HTTP and Telegram delivery. New monitors should return `(events, next_state)` and must never reset state when a source fails.
3. Use a mocked HTTP transport in tests; do not contact live APIs or send Telegram messages in CI. Include malformed-response, deduplication, empty-state and failure tests.
4. Run `python -m unittest discover -s tests -v` and `python -m compileall -q core monitors`.
5. Keep tokens, raw chat IDs, personal configuration and databases out of Git. Do not include sensitive URLs in logs. Changes must not require an always-on service by default.
6. Open a pull request and wait for tests. Check source terms and rate limits when introducing providers.
