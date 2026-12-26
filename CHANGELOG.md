# Changelog

All notable changes to **Jira Support Library** are documented here.

Format inspired by [Keep a Changelog](https://keepachangelog.com/).
Versions align with `APP_VERSION` in `config.py` and the in-app **What's New** page (`docs/releases.json`).

**On every release, update:**

1. `docs/releases.json` (source of truth for the app)
2. This file (`CHANGELOG.md`)
3. `docs/BUGFIXES.md` (fixes only)
4. `config.py` → `APP_VERSION`
5. `README.md` Features section if user-facing capabilities changed

---

## [2.7.0] - 2026-12-26

- Resolution notes: Create / Read / Edit / Delete with role checks (create and edit need manager, delete needs admin), project-access checks, audit entries, and a library-format preview. Previously any user could save a note.
- Jira dialog: the transition-chain picker offers only chains that can start from the ticket's current status.
- Jira dialog: template fields keep hyperlinks on paste as Jira links `[text|url]` (new paste-aware field).
- Similar resolved tickets: JQL search for closed tickets in the same project (service layer; dialog panel to follow).
- Docs: removed the sample admin password from docs/AI_ASSISTANT.md.
- Waiting on customer: new My Dashboard tab with buckets (customer replied, reminder due, waiting 3+ days, propose close), a missing-info checklist, parked partial answers, reminder drafts that are never sent automatically, and a reply check that ignores your own and internal comments.
- Similar resolved tickets panel in the Jira dialog. "Use closing comment" copies a past closing comment into Resolution notes for review.
- Visual refresh (BookBase layout layer in assets/bookbase.css): stat cards, rounded cards and tables, pill buttons, and a home overview strip. Colours still come from the user's theme and accent settings.
- Fix: My Dashboard hid the waiting queue when the Jira feed was empty.
- Jira comments can now be read (list_comments) with Atlassian Document Format converted to text.
- scripts/visual_check.py: headless screenshot check of the main screens.
- Same as last ticket: the Jira dialog offers to reuse the last ticket's visibility and time pattern. Comment text, customer values and attachments are never reused.
- Interface icons: emoji replaced with an SVG icon set (components/icons.py) and Material icons on buttons. Action buttons are icon-only, with a tooltip. A test blocks new emoji in interface code.
- Home: reference layout with a light sidebar, library chips, cover tiles and a detail panel for the chosen library.
- Customer satisfaction is limited to the agent who resolved the ticket. The resolver is recorded when a transition lands the ticket in a Done status category. Tickets with no recorded resolver cannot be scored.
- Service Desk: tickets in a configured waiting status (JSM_WAITING_STATUSES, default 'Waiting for customer') appear in the waiting queue for tracking.
- Repeat contacts: the Jira dialog can list tickets from the same reporter in the last 14 days (read-only warning).
- Resolution note: closing a ticket needs a resolution note (root cause and what changed). Controlled by RESOLUTION_NOTE_REQUIRED (default on).
- Check-ins: an agent can schedule a check-in three business days after resolving; due check-ins are listed on the dashboard.
- Don't remind: pause reminders for a ticket. Paused tickets move to their own bucket.
- Reminder window: reminders are only recorded inside REMINDER_START_HOUR to REMINDER_END_HOUR in REMINDER_TIMEZONE, on weekdays.
- Morning digest at the top of My Dashboard: replies, reminders due, check-ins due, and scores still to record.
- Background sender: scripts/run_outbox_worker.py posts queued customer messages to Jira. It sends only inside the reminder window, uses an idempotency key per message, retries and then marks failures. See docs/OPERATIONS.md.
- Satisfaction sequence: resolving a ticket queues a first request now and one reminder on the next business day. The reminder is skipped if the customer has answered or a score exists.
- Reminders and escalations: queued from the waiting queue after an explicit confirmation. Nothing is posted until the sender runs.
- Stale waiting: tickets waiting 7+ days (STALE_WAITING_DAYS) or at the reminder cap get Escalate (internal note) and Close as no response actions, each after review.
- Resolution notes: managers can delete notes in projects they are assigned to. Admins can delete any note.
- Admin settings: redesigned with a navigation column, section headers and descriptions.
- Sidebar: 248px width, a visible current-page indicator, focus rings, and aria-current on the active item. The built-in collapse control is the only collapse control.
- Layout: a fixed icon rail on the left (always visible on desktop, filtered by role) and a context panel beside it. The panel holds the views and actions of the current page. The desktop collapse control is removed.
- Context panel: project categories and actions (Add response, Bulk comment, Export JSON, Import JSON, Library settings) moved out of the project toolbar. Dashboard, Support, AI Assistant, Settings and Admin Settings views are chosen in the panel instead of tabs.
- Mobile: the rail is hidden under 768px. The panel opens as a drawer with full labels and the same views as the rail.
- Admin Settings: Health is a rail item and no longer an admin section.
- Fix: Support page crashed (a removed tab variable). Error screen no longer shows a Back to Home button.
- Fix: Jira returned a non-JSON page (sign-in or proxy), which crashed the queue and the dialog. It now shows a clear error.
- Fix: Library settings opens as a dialog from the panel (the inline expander did not reopen reliably).
- Home: the project preview panel is removed.
- Rail: profile button removed (the avatar in the top bar opens the profile). Fixed navy background and white icons in both themes, centred icons, instant hover labels.
- Light and dark mode is switched only in Settings > Appearance. The sidebar toggle is removed.
- Avatar: the initials text is hidden; only the photo (or a blank circle) shows.
- Jira dialog: quick replies removed. Empty transition lookups are remembered, so reruns do not call Jira again.
- Performance: feature tables are created once per process instead of on every database call. The stylesheet is read and minified once, which cuts about a quarter of the data sent on each rerun. The rail's reply check is cached for 30 seconds.
- Performance: each page run logs its total time, and slow sections are logged above 250 ms (services/perf.py).
- Jira dialog: People & watchers and Repeat contacts are removed, along with the Playbook picker.
- Jira dialog: the transition chain picker is always shown when the project has chains. When none can start from the ticket's status, every project chain is listed with a note, and the chain check still blocks posting. Log time stays visible in every case.
- Branding: superadmins set the company name and logo under Admin Settings > Branding. The logo is checked by its file signature (PNG, JPEG or WebP, up to 256 KB). It shows in the sidebar and on the sign-in page.
- Sidebar categories show as a tree: a parent with its sub-categories indented beneath it.
- Transition chains can be edited in Admin Settings > Jira.
- What's New shows the latest release first, and earlier releases in a collapsed section.
- Docker: the image is smaller. Dependencies are installed in one layer and test folders, type stubs and headers are removed before the layer is saved. The separate download layer is gone. See docs/DOCKER_IMAGE.md.
- Footer on every page and the sign-in page: copyright for Thoubic Imran and the credit TI Labs (Thoubic Imran Labs).
- Brand logos sit on a neutral white tile, so a logo with its own coloured background stays visible in the sidebar and on the sign-in page.
- Theme: dropdown menus, their options, date fields and the dialog close button follow the selected theme. Before, a dark app showed light menus with unreadable options. Browser form controls now get the matching color scheme.
- Keyboard: L loads the ticket and P posts when the field is not being typed in.
- Dark theme: chips, selects and the search field use the surface tokens.
- Ctrl+Enter also posts the bulk comment when Post to all is enabled.
- Fix: the signup test used a fixed email, so repeat runs against the same database failed. The address is now unique per run.
- Keyboard: / focuses search, Ctrl+Enter posts a Jira comment only when the Post button is enabled.
- Holiday calendar per library: holidays are skipped when reminder dates are calculated.
- Vacation notice per library: an informational banner while the owner is away. It never changes tickets.
- Customer satisfaction: scores 1-5 per ticket with reason codes for low scores, and 30-day summaries.
- Playbooks in the Jira dialog: Password reset, Access request, Sev1 major. Progress is shown only for steps the app can see.
- Quick-reply chips: up to five personal chips in the Jira dialog. A chip fills the comment and selects one transition. It never posts. Chips are edited under Edit quick replies.

## [2.6.2] — 2026-11-30

### Added

- Jira dialog opens empty every time: the last-used ticket is no longer remembered (a ticket queued from My Dashboard is still prefilled)
- Jira dialog is wider (screen width minus 50px, padded) on desktop and screen height minus 50px on phones; the ticket bar stays on one line on phones
- Template fields accept several lines of text as well as links
- Resolution details: Confluence search, AI toggle and Draft notes are laid out in compact rows

### Fixed

- Jira dialog: Reload now refreshes only the open ticket and keeps your edits; Reset really clears everything, including the ticket box
- Jira dialog: a link written as [text|https://...] in a template field was mistaken for an unfilled field and blocked posting

## [2.6.1] — 2026-11-29

### Added

- Jira dialog: saved transition chains are now selectable presets (Transition chain); steps run one at a time against the ticket's current status, so later steps work even though they only appear after earlier ones
- Sign-in is friendlier to password managers (correct autofill hints) and the button now reads Sign in; the passkey button uses an icon instead of an emoji
- Passkeys: uses the browser's own JSON helpers when available, tells the browser to forget passkeys the server no longer has, and the passkey frame follows light/dark mode and your accent colour
- My Dashboard redesigned: one sortable, selectable queue table with Jira links, theme-aware charts, working Include unassigned toggle, data age shown, CSV exports
- Accessibility and polish: operating-system reduced-motion is honoured, icon-only buttons have text labels for screen readers, size-matched fallback fonts stop text jumping on load, and the app bar fits very narrow screens
- Transition chains can be written as status names (To Do, In Progress, Waiting for customer) as well as transition names, and steps the ticket has already passed are skipped

### Fixed

- Transition chains: saving a chain with an existing name no longer crashes, and project keys are matched case-insensitively
- My Dashboard: Open Jira settings did nothing, the Type filter never matched, the Blocked count was always zero, a failed load was cached as an empty queue, and the 30-day aging flag could never fire
- My Dashboard: raw Jira payloads are now shown to administrators only
- Reduced-motion setting no longer switches off colour and focus transitions

### Security

- Raw Jira issue payloads on My Dashboard are visible to administrators only

## [2.6.0] — 2026-11-23

### Added

- Passkey sign-in (WebAuthn / FIDO2) — add and remove passkeys under Profile → Sign-in methods; sign in with a security key or platform authenticator
- Remember me on sign-in — stay signed in on a trusted device for REMEMBER_ME_DAYS (default 30), with an optional separate idle timeout
- New app bar — clickable breadcrumb, library search on every page, notification badge, and your profile photo as the account menu
- Admin by role — admin tabs and Admin Settings sections now follow your role; admins see users read-only, only superadmins manage users and Health
- Project access — assign by user or by project, copy one user's access to another (audited)
- Home — sort libraries by order, name, responses or categories; honours your card-column setting; project initials instead of emoji
- Redesigned sign-in, create-account, notifications, support, settings and profile screens; consistent icons and compact sidebar
- Error catalogue (JSL-*) — support-friendly error codes with reference ids
- Design system, Privacy Policy and User Notice documents

### Fixed

- Delete-category confirmation never appeared (dialog decorators were swapped)
- New projects were audited with entity id None; project-access user picker reset on every refresh
- Deleting a tag now removes its response links; tag names are escaped and colours validated before rendering
- My Dashboard: missing plotly dependency declared; 'include unassigned' now supported by the queue query
- Profile screens no longer show raw exception text
- Create-account screen now uses the existing registration service with rate limit and email-domain check, and is off by default in production (ALLOW_SELF_REGISTRATION)
- Passkeys now switch themselves off in production until WEBAUTHN_RP_ID is set to the real hostname, instead of failing silently

### Security

- Self-registration disabled by default in production; sign-up is rate limited and honours the allowed-email-domain policy
- Passkey registration and sign-in verify relying-party ID and origin (WEBAUTHN_RP_ID / WEBAUTHN_ORIGIN)
- Remembered sessions are revocable like any other session and never extend past REMEMBER_ME_DAYS

## [2.5.3] — 2026-11-17

### Fixed

- Jira dialog: stopped using the streamlit module as a column context manager

## [2.5.2] — 2026-11-15

### Added

- What's New is now driven by docs/releases.json
- Privacy and Terms pages and a first-visit cookie notice
- CSV export helpers for project library responses
- Release process documented (docs/RELEASE_PROCESS.md)

## [2.5.1] — 2026-11-15

### Fixed

- Fixed a Jira dialog regression introduced in 2.5.0

## [2.5.0] — 2026-11-09

### Added

- Jira dialog: fillable [bracket] template fields and a smaller dialog

## [2.4.0] — 2026-11-09

### Added

- My Dashboard: improved issue management

### Fixed

- Restored views/my_dashboard.py after a bad merge replaced it with a placeholder
- Replaced silent except/pass in My Dashboard with logged errors

## [2.3.0] — 2026-11-05

### Added

- Security hardening (H1–H5): CI APPLY-script guard, service-layer RBAC, rate limits, session revoke, Docker binding.
- Jira dialog Package 2: single-screen layout, people search, reporter/assignee chips, safety guards.
- Transition chains Package 3: admin multi-step presets in the dialog.
- My Queue / dashboard charts and ticket pre-fill into the dialog.
- Semantic near-duplicates and ranked library suggestions.

### Fixed

- Jira dialog and My Dashboard regressions on main.
- Silent exception swallowing in dashboard code paths.

### Security

- Rate limits on Jira write, bulk, AI, and avatar paths.
- Sessions revoked after password or role changes.

## [2.2.0] — 2026-10-29

### Added

- My Dashboard (assigned open issues, charts).
- Profile avatars and admin user edit.
- Multi-step transitions and richer dialog ticket row.
- Stronger login rate limits and password policy.

### Fixed

- Production password / rate-limit edge cases.

## [2.1.0] — 2026-10-01

### Added

- Command library (projects, categories, responses, AI approval).
- Per-user Jira credentials, comment / time / transition dialog.
- Template fields, mentions → watchers, Confluence notes, bulk comment, health checks.
