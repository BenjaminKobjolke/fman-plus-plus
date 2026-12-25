# App error reporting

Released builds can send unexpected errors to fman-api so the fman++ maintainers can find and fix crashes. Automatic reporting starts only after consent. With automatic reporting off, the user can choose to send an individual report from its error dialog. Debug and development builds never send reports.

## What a report contains

Each report includes its kind (`unhandled`, `plugin` or `manual`), platform (`Windows`, `Mac` or `Linux`), fman version, exception type, message and stack trace. The operating system version and third-party plugin folder name are included when available.

Before delivery, fman redacts email addresses, bearer tokens, JWT-shaped values, recognized token formats and values following names such as `password`, `token`, `secret` and `key`. Messages are capped at 2,000 characters and stacks at 32,000 characters. The API validates, redacts and caps reports again. Reports do not include request headers, query strings, request bodies, or an IP address stored with the report.

## Delivery

Reports go to the fman-api `POST /api/v1/app-errors` route. Delivery runs on a background thread with a 10-second timeout. A report is deduplicated by its contents within one fman start, and at most 10 distinct reports are attempted per start. Offline reports and failed deliveries are dropped; failures are logged locally and are not sent as new reports.

The intake accepts `unhandled`, `plugin` and `manual` report kinds. An administrator can review reports through the protected, paged and filterable `GET /api/v1/app-errors` route.

The report kinds and platform names are shared with fman-api through the `contract/` submodule. `test_api_contract.py` checks fman's copies of all shared values against it, and skips when the submodule is not checked out.

## Consent and controls

The first-run start shows the tutorial, so it does not also ask the shared consent question. On a later start, fman asks if either the error-report or usage-metrics choice has not been saved. The four choices are **Accept all**, **Only error reports**, **Only usage statistics**, and **No thanks**. The answer sets both `error_reports` and `usage_metrics` in `%APPDATA%/fman/Local/Settings.json`; closing the question disables both. fman then confirms the saved choices in the status bar. See [Usage metrics](USAGE_METRICS.md) for what usage events contain and how they are delivered.

Run **Toggle error reports** from the command palette to change the setting while fman is open. When reporting is off, error dialogs include **Send report** to submit that individual report manually. The button does not enable automatic reporting.

## Local UI automation exception

Development builds still have no reporter during ordinary use. The desktop UI automation driver has one explicit `launch --command-error-fixture` mode for validation task #3092. It stages a command that raises a marked synthetic error only in that session's temporary profile and starts a receiver on an ephemeral `127.0.0.1` port. In that opted-in session only, the development error dialog gets the existing reporter pointed at that receiver. The fixture refuses first-start and demo launches, requires scripting automation, and requires both automatic reports and usage metrics to be explicitly disabled.

The local receiver accepts bounded JSON reports, stores at most 10 per app start under the isolated profile, and never forwards them. `command-error-reports --session <session id>` reads the saved receipt independently of the visible “Error report sent” status. That status means the report entered the asynchronous send queue; it does not prove HTTP delivery. The receiver receipt is the delivery evidence. The full future validation recipe, including ordinary-launch, dismissal, restart and two-session isolation checks, is in [UI automation](UI_AUTOMATION.md#safe-command-error-report-check-validation-task-3092).

The demo recording mode skips startup prompts. Metrics sent to `/metrics` are separate from app error reports.
