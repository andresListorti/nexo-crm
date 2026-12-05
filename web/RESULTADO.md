# T4 web: reminders inbox and rail count

## Implementation

- Added the `/reminders` route and the third rail link with an accessible open count, polled every 60 seconds.
- Added tenant-date-based Overdue / Today / Next 7 days groups, localized date formatting, contact links, task fallback labels, and the empty state.
- Reused the existing dark AI panel CSS for the read-only digest, hidden when absent.
- Added permission-gated Done and Snooze actions, optimistic removal inside `withViewTransition`, rollback with `errorMessage`, and list/count invalidation.
- Added EN/ES copy under `nav.reminders` and `reminders.*`, responsive CSS, and no inline style attributes or dependencies.

## Files

- `web/src/reminders/RemindersPage.tsx`
- `web/src/reminders/reminders.css`
- `web/src/reminders/hooks.ts`
- `web/src/reminders/RemindersPage.test.tsx`
- `web/src/App.tsx`
- `web/src/layout/Shell.tsx`
- `web/src/api/types.ts`
- `web/src/i18n/en.json`
- `web/src/i18n/es.json`

## Verification

The initial targeted test run failed because `RemindersPage` did not exist. After implementation:

- `npm --prefix web run typecheck`: passed.
- `npm --prefix web run lint`: passed; existing Fast Refresh warning in `auth/AuthProvider.tsx`.
- `npm --prefix web test`: 64 passed across 11 files, including 11 reminder tests.
- `npm --prefix web run build`: passed.
- `git diff --check`: passed.
- Spanish corruption check `[a-z]\?[a-z]`: no matches.
- Inline `style=` check in reminder files and Shell: no matches.

Tests mock Task 3 endpoints under the existing `/api/v1` prefix. Coverage includes tenant-day grouping, optimistic removal before the response completes, done/count invalidation, snooze payload, failed-write restoration, viewer restrictions, digest presence/absence, route, accessible count, Spanish text, task fallback, deleted-record links and empty state.

## Remaining validation

`python scripts/verify_worktree.py` was attempted and failed in backend pytest setup: `PermissionError: [WinError 5]` creating the default pytest temporary directory. Ruff passed; pytest reported 211 passed and 253 setup errors. A retry with a local `--basetemp` also failed with the same Windows permission error. The director must rerun full verification outside this sandbox.

The local retry left an inaccessible generated directory at `api/web-worker-tmp`; deletion also returned WinError 5. Git cannot enumerate it. It contains no intentional source changes; the director should remove that test artifact outside this sandbox before integration.

The real Task 3 API and Chrome checks in EN/ES at desktop and 360px remain for integration. No browser or external apps were used, as instructed. No commits were made; the harness handles commits. Exclude this report from the commit.
