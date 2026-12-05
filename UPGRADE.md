# Upgrade from Telegram Automations v1 to v2

This package replaces the audited v1 layout. It is designed for a staged migration, not a destructive in-place production change.

## 1. Prepare and secure the existing bot

1. Open the Render dashboard, select the service named **telegram-automations** linked to `abaan0/telegram-automations`, and disable **Auto-Deploy**. Do not suspend the old service yet. Leave the other services alone.
2. The previous `bot.py` logged a webhook URL that included the bot token. Review access to historical logs and rotate the token with BotFather if exposed. If rotating before migration, update both existing Render environment and GitHub Actions secret so the old alerts keep working. A token rotation can invalidate the old webhook until it is registered with the new token.
3. Existing `users.db` is tracked in Git. Remove it in v2 and check prior public history for personal data. If historical data exists, coordinate an appropriate history cleanup and affected-user response. This upgrade does not rewrite Git history. Do not publish the backup database or a fresh copy.
4. Retain the existing GitHub Secrets. Add the independent STATE_KEY secret before the first live v2 run. Ensure the repository's Actions token can push a dedicated `alert-state-v2` branch. Do not add broad personal access tokens merely to bypass a policy.

## 2. Apply the replacement locally (Windows / GitHub Desktop)

Extract the ZIP outside your local repository. In PowerShell, from the extracted directory:

```powershell
python upgrade.py --repo "C:\path\to\telegram-automations"
```

This is a preview only. It checks that the destination is a clean checkout of the intended repository and prints the removals and additions. When satisfied:

```powershell
python upgrade.py --repo "C:\path\to\telegram-automations" --apply
```

The helper creates a new local `v2/notification-first` branch from your current `main`, removes only the known obsolete files, and copies the replacement files. It keeps `.git`, `.env`, `state/` and any unrelated files. It does not commit, push or make network calls. Removals are staged by `git rm`; new/modified files appear in GitHub Desktop. If the branch already exists, it stops instead of overwriting it. Keep current main up to date before running, since v1 workflows may have updated the legacy state recently.

Review the changes in GitHub Desktop/VS Code. Run the tests in the local repo:

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Commit and publish the branch, then open a pull request into main. Review the CI result. The production workflow does not send from the upgrade branch. If you apply manually instead of using the helper, remove old `.github/workflows/btc-alert.yml`, `epic-alert.yml`, `steam-alert.yml` as well as the obsolete bot and command files; simply uploading the ZIP contents over the old repo is not sufficient.

## 3. Switch over and test the real service

1. Merge after CI passes. The old scheduled workflows are removed. The new hourly workflow runs from main.
2. In Actions, manually run **Telegram Automations v2** in `dry-run` mode. It checks enabled data sources and validates parsing without sending or saving state. A successful dry-run is not a live delivery test.
3. Run in `test` mode. You should receive a confirmation in the personal Telegram chat. This requires all configured API checks to pass. If it fails, inspect the workflow logs and fix the specific check. Do not expose API tokens in screenshots.
4. Run in `live` mode. The first successful run initializes the state branch and migrates legacy `state/btc_alert_state.json` and `state/epic_alert_state.json`, if present. GitHub release tracking baselines current releases; no historical flood. A BTC or Epic notification is conditional on current real data; no offer does not mean failure.
5. Confirm the workflow finishes successfully, the state branch is created/updated, and Telegram delivery works. Watch the next scheduled run. Check the Render and Telegram configuration only after this verification.

## 4. Release Render hours

Once v2 is verified, suspend **telegram-automations** in Render, disable the corresponding cron-job.org keep-alive ping, and remove the old Telegram command menu with BotFather `/deletecommands` if applicable. Do not touch the finance bot or other services. The new workflow makes direct outbound Telegram API calls and does not require a webhook. A stale webhook can optionally be removed using the Telegram Bot API `deleteWebhook` (do not expose the token in a browser URL/log; use a local secret-based client). Deleting it is not necessary for outbound alerts.

An always-on free service could consume 720-744 instance hours in a 30-31 day month. Actual savings depend on whether the service is kept awake. Other services may consume the same workspace's allowance. Check actual hours in the Render dashboard; this package does not access your billing or suspend the service.

## Rollback

Do not delete the old deployment immediately. If v2 fails after merge, revert the merge commit to restore v1 workflows and code, resume the old Render service and re-enable its keep-alive only if needed. Disable the v2 scheduled workflow before restoring v1 to avoid duplicate alerts. If the old token was exposed, use the rotated token. Preserve the v2 state branch for investigation; do not delete it casually. The v1 state remains on main, so a rollback may repeat alerts delivered by v2. If GitHub has updated state on main since your branch was created, merge main into the branch before the final merge and preserve the latest legacy state files.

## Not included in this upgrade

Automatic claim-status verification, a genuine claimed-games savings total, and game ratings/system requirements need additional trusted account or catalogue data. No fictional data is supplied. Real provider integration for football/media schedules and hosting usage is not preconfigured; adapters are ready but require valid sources. There is no direct live Telegram preview or deployment from this package until you execute the workflow with your own secrets.
