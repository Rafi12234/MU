# B18 / Phase 37 — Telegram notify-only foundation

H04: the operator reported creating the bot, retrieving the chat ID, receiving a
direct test message and saving credentials in ignored local .env. No credential was
read or copied into the repository. Application-level real delivery is not verified.

The release scope is reopened at the operator's request. Code remains default-off;
the mandatory G5 gate and complete TG01–TG12 acceptance remain open. Do not claim
production readiness. No schema migration, hosted DB mutation or incoming chat commands.

## Local opt-in (isolated synthetic demo only, after human scope approval)

In ignored .env, retain your existing private values and set:

```dotenv
TELEGRAM_ENABLED=true
TELEGRAM_BOT_TOKEN=<private token>
TELEGRAM_CHAT_ID=<private numeric chat ID>
```

Optional per-team private chat IDs: TELEGRAM_CHAT_ID_PLATFORM, _PAYMENTS,
_LEDGER, _RISK and _SETTLEMENT (full prefix TELEGRAM_CHAT_ID_). A missing team
override uses the explicitly configured fallback demo chat. Ensure each engineer
starts the bot and has consented to receive synthetic data. Do not share credentials,
run compose config without --quiet, or expose the bot token to HTTP debug logs.
Docker administrators can inspect container environment values; restrict access.

```powershell
docker compose --env-file .env -f infra/compose/docker-compose.yml --profile telegram up -d --build --force-recreate api-1 api-2 lb observer telegram-notifier
```

If the fixture recovery worker was already configured, recreate it separately to
pick up TELEGRAM_ENABLED. Do not start an unseeded recovery worker. In the dashboard,
select platform_engineer, open Notifications, and click Send Telegram TEST. Wait for
a real message and inspect SENT/FAILED/BLOCKED/PENDING, attempts and error code.
The test is queued, not a claim of delivery. Disable by setting TELEGRAM_ENABLED=false
and recreating API replicas and stopping telegram-notifier. No historical event backfill.

## Implemented scope

- Committed domain event -> privacy-filtered HTML-escaped bounded report ->
  notifications and existing send_notification outbox. Stable per-event dispatch key.
  Projection savepoint failure leaves core event intact; no external call in API.
- Separate worker, ordered lease fencing, bounded retries and 429 delay, fixed HTTPS
  Bot API endpoint with redirects off. Only notifier receives token and private chat IDs.
  At-least-once: uncertain HTTP delivery can duplicate; ref identifies the event.
- Report includes recorded incident/service/severity, eligible observed first-attempt
  errors, bounded log categories, confirmed cause numeric diff, proposed action,
  approval and dry-run state, matching recorded Twin verdict and mean per-seed error
  and p99 forecasts. No invented simulation, no raw logs or model narrative.
  Provider and unconfirmed cause are labeled; verified action scope is not closure.
- Explicit authorized test endpoint, role-restricted status panel. No token/chat ID
  or raw message exposed by notification endpoint.
- Remaining: exact TG01–TG12 scenario-specific coverage, grouped storm reminders,
  threading, full safety refusal code mapping, operator-approved LAN link,
  delivery audit anchoring, actual live
  application smoke and G5. No incoming messages, chat approvals or recovery controls.

Independent Prometheus observer fire and clear notifications are allowlisted. Telegram backlog is excluded from the core queue-age metric. Terminal and retry outcomes append metadata-only delivery audit events without message text, chat ID or credentials. Exact topology ownership of the recorded configuration object takes precedence, with ambiguous or unmapped objects routed to the explicit fallback chat. The authorized TEST command is limited to one request per 30 seconds.

The B18 workflow additionally runs the real SimPy/PostgreSQL progressive scenario matrix with notification enqueue enabled. It asserts an exact, deduplicated simulation report, approval/rollback, verified holds, failed holds and concurrent-edit refusal. The Bot API itself is tested using a deterministic HTTP transport, not a live account.

For repeatable local application verification, run `uv run python scripts/smoke_telegram_app.py --send-test` from the repo root (one explicitly requested synthetic notification, loopback only). Do not run simultaneously with the dashboard TEST button. It records only the exact queued event status, attempts and local checkout SHA to ignored `release-evidence/telegram-smoke.json`; separately confirm receipt in Telegram. CI exercises this script with HTTP test doubles; live local delivery is operator evidence.
