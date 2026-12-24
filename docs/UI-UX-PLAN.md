# SasthoSetu · UI and UX refactor plan

**Proposed direction** · Bangla first, mobile first, one clear next action per task. Keep the existing routes, role checks, bilingual support and teal identity. Start with a returning patient who needs to find today's appointment on a small phone.

## What changes first

The source audit covers 31 HTML pages outside the AIBC presentation files. The patterns below suggest usability risks. Validate them with users before expanding the redesign.

| Current pattern | Decision | Evidence of improvement |
|---|---|---|
| assets/js/ui.js lists 18 patient destinations, including four imaging screens. Notifications also have a header control. | Use five stable destinations and one notification control. Keep every route reachable. | A patient can find a prescription and an imaging tool without guessing which menu to open. |
| index.html puts a large promise, two actions, four statistics and six services on one page. | Remove global counts and the time promise from the first screen. Surface the next visit or the first care task. Show capacity on facility pages with its source and update time. | Users can say what to do next and whether a booking exists. |
| Guests see protected services and get redirected. | Explain sign-in before collecting symptoms. Preserve the intended destination through login and registration. | The user lands on the requested service with no second search. |
| 11 pages contain style blocks and the 31 files contain 101 occurrences of inline style attributes, including templates. | Consolidate repeated styles into shared components. Keep truly dynamic values scoped. | Migrated pages use semantic tokens in both themes and no new fixed inline colors. |

## Navigation and screen hierarchy

| Audience | Primary navigation | First screen |
|---|---|---|
| Guest | Home, Verify prescription, Sign in, language | Start symptom check with a visible sign-in requirement. Secondary links for registration and clinician sign-in. Keep public verification available. |
| Patient | Home, Find care, Visits, Records, Account | Next confirmed visit with time, clinician and details. If none, promote symptom check with Find a doctor alongside. |
| Clinician | Today, Consultations, Schedule, Tools, Account | Today's queue ordered by time, with status and one next action. Keep the patient identity and consent context visible while writing notes. |
| Admin | Approvals, Facilities, Surveillance, Finance, Operations | Open pending verifications first. Group doctors, hospitals and capacity under Facilities. Keep verification and account tools in the header. Preserve the separate staff entry. |

**Patient route map** · Home → index. Find care → symptom check, doctor recommendations and profiles, hospitals with list/map toggle and details, labs, pharmacy, providers and a Screening group for skin, chest, eye and oral tools. Visits → upcoming and past appointments, consultation and review. Records → history, results, prescriptions and verification. Account → profile and account actions. Notifications open from the header. Keep deep links and browser Back working. Highlight the parent section on detail pages.

**Layout** · On phones use a compact header and five labeled bottom destinations for signed-in patients. Allow labels to wrap, reserve safe-area padding, and keep the last field and focus visible above the keyboard. At 768px use a top row if labels fit. At 1024px use a 224px rail for workspaces and a content width up to 1120px. Keep forms to 640px. Collapse earlier if Bangla or zoom needs space. On narrow staff screens turn queue rows into labeled summaries with a detail view.

## Three reference journeys

1. **Symptoms to next step** · Explain sign-in → authenticate → describe symptoms by text or supported voice input → review transcript → submit once → show the existing urgency label, action and supporting explanation in that order. Keep existing emergency guidance accessible before login and during failures. Preserve clinical wording and escalation rules. Show screening limitations before uploads. Never display a normal result when assessment fails.
2. **Find and book** · Specialty and location → results with verification, fee and next slot when available → profile → time in Dhaka local time → review date, mode and total → confirm once → server-confirmed receipt under Visits. Keep filters on return. If the slot expires, retain the doctor and offer alternatives. If the response is lost, check existing bookings before retrying.
3. **Complete a consultation** · Select queued visit → verify patient and record access → review notes and medication warnings → preview prescription → explicitly sign → read-only receipt. Distinguish draft, signed and appended notes. Show conflicts inline, retain permitted edits and avoid an automatic second submission. For admin approvals, show evidence, scope and confirmation before a change.

## Color system

Use semantic variables in frontend/assets/css/design-system.css. Keep the existing scale as aliases during migration. Ratios below are calculated for flat color pairs and rounded. Recheck actual rendered states.

| Role | Light | Dark | Use |
|---|---|---|---|
| Canvas | #F5F8F8 | #10232A | Page background |
| Surface | #FFFFFF | #183139 | Forms, menus, lists |
| Ink | #142F39 | #F0F8FA | Titles and body, 13.15 and 15.06 against canvas |
| Secondary text | #506570 | #B7CDD3 | Context, 5.72 and 9.79 against canvas |
| Action / on action | #006B62 / #FFFFFF | #73E3CD / #12312D | Primary button, 6.40 and 9.05 |
| Selected surface | #E1F4EF | #163C39 | Action text plus current marker, 5.61 and 7.82 |
| Input edge | #71848E | #92AAB1 | Interactive boundaries, 3.65 and 6.64 against canvas |
| Divider | #DCE6E7 | #34505A | Decorative separators only |
| Focus | #174DB4 | #A8CBFF | 3px outer ring with 2px surface gap |

Retain existing severity levels 1–5 and their text labels, icons and order. Keep red for danger and urgent messages, amber for attention, green for confirmed states. Use the existing severity foreground and background pairs as an audit starting point. Check every pair in both themes before migration. Never make color the sole status cue. Keep the sandbox disclosure visible, especially alongside simulated payments and availability.

## Type, rhythm and components

- Use Noto Sans Bengali for Bangla and system sans for English. Test 400, 500 and 700 weights. Start at 18px/30px Bangla and 16px/24px English. Use 26–32px page titles, 20–22px section titles and 14px minimum metadata. Avoid fixed text heights, tight letter spacing and clipping vowel marks. Keep language choice across routes and preserve form state on language change.
- Use 4, 8, 12, 16, 24, 32 and 48px spacing. Phone gutters 16px, desktop 32px. Controls at least 48px high for patients. Aim for 44px touch targets throughout. Use 10px control corners and 16px panels. Rely on spacing and dividers for lists. Reserve shadows for overlays.
- Build in order of reuse. Start with shell, navigation, page heading, button/link, labeled field, error summary and status message. Then appointment row, provider row, slot picker, results panel, consent dialog, queue table and confirmation receipt. Use one consistent line icon set and visible text. Keep primary actions in reading order.
- Each interactive component needs default, hover, focus, pressed, disabled and busy states. Each data view needs loading, empty, denied, stale, offline and retry states. Empty Visits offers Find a doctor. A failed visit request says “Couldn’t load visits” with Retry. Never substitute an empty list for an error.
- Show the last successful sync for cached data. Explain pending writes and reconcile on reconnect. Require a server receipt for confirmed bookings, signatures and payments. Keep private details out of notifications, analytics and URLs. Verify logout and account switching on a shared phone.

## Delivery and release gates

| Phase | Work | Exit criterion |
|---|---|---|
| 1 · Baseline | Capture current desktop and phone flows in both languages. Map role permissions, selectors and redirects. Record completion rates, errors and time on task using fictional data. | A route checklist covers every role and protected entry point. |
| 2 · Foundation | Build opt-in styles in design-system.css and layout.css. Update ui.js, page.js and i18n.js. Pilot guest home, login and patient home. | Existing links, authentication, theme and locale work with both shells. No clipped Bangla or obscured actions. |
| 3 · Patient journeys | Migrate triage, recommendations, profiles, booking, Visits and Records. Follow with screenings, labs, pharmacy, maps and account pages. | Complete all three patient scenarios below, including slow connections and recovery. |
| 4 · Staff | Migrate clinician queue, schedule, consultation, prescription and admin panels. Test signed records, permissions and destructive confirmations. | Staff complete simulated workflows with correct patient and role context. |
| 5 · Rollout | Version service-worker assets with the shell. Pilot by role, monitor failed navigations and duplicate submissions, then remove legacy CSS. | Demonstrate rollback to prior shell and cache version. Halt rollout on wrong-patient context, hidden urgency or duplicate transactions. |

**Proposed launch checks** · These are targets, not measured outcomes.

- Run two moderated rounds with Bangla-first and English-speaking patients, including users with lower digital literacy and people using assistive technology. Include clinicians and administrators in separate walkthroughs. Test finding a visit, starting a symptom check and recovering from an unavailable slot. Target at least 9 of 10 patients completing each task unaided in the final round. Investigate every safety-critical error before release.
- Target [WCAG 2.2 AA](https://www.w3.org/TR/WCAG22/). Check keyboard order, focus return, screen reader announcements, field errors, reduced motion, 200% text resizing and reflow at 320 CSS px. Verify normal text at 4.5:1 and essential control boundaries at 3:1. Combine automated scans with TalkBack and VoiceOver testing.
- Run visual and journey tests at 320, 360, 390, 768, 1024 and 1440px in both languages and themes. Include Android Chrome and iOS Safari, denied microphone access, interrupted uploads, session expiry and stale service-worker caches.
- Target mobile p75 LCP ≤2.5s, INP ≤200ms and CLS ≤0.1. Test a low-cost handset on a constrained connection before launch. Defer maps and imaging code until needed. Track timings and errors without symptoms or patient identifiers.

The UI rollout remains separate from clinical validation, privacy review and production service readiness. Keep demo disclosures until those reviews and live integrations are complete.
