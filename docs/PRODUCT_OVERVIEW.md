# SasthoSetu product overview

SasthoSetu is a Bangladesh-first care-navigation prototype. It is designed to
help a person understand a safe next step, find a relevant provider and confirm
service details before travelling. It is a demo, not a live emergency network
or a clinically validated medical device.

## Public app tour

The landing page at `frontend/index.html` is the public entry point. It has a
short product banner, feature tour, four-step care journey, curated health news and
a contact form. The shared header and footer are rendered
from `frontend/assets/js/ui.js` so navigation, emergency guidance and the
prototype boundary stay consistent across pages.

The landing page uses three local AI-generated illustrative images in an
accessible full-window slider. They are visual concepts for the prototype,
not photos of real patients, clinicians or partner facilities.

## Care journey

1. **Describe the concern.** The prototype accepts Bangla, Banglish and English
   symptom descriptions.
2. **Check urgency.** Deterministic red-flag rules take priority. AI output is
   decision support and must not replace clinical judgement.
3. **Find a service.** The app contains doctor, hospital, pharmacy and lab
   workflows, subject to the account and data available in the prototype.
4. **Confirm before travelling.** Hospital capacity, OT availability, medicine
   stock, prices and opening status must be confirmed with the provider.

## Status labels used in the app

| Label | Meaning |
|---|---|
| **In prototype / Demo** | A workflow or record exists to demonstrate the product. It is not proof of an operating partner, a real patient outcome or a live data feed. |
| **Source-backed context** | A public report is linked for Bangladesh-wide context. It is not a SasthoSetu result. |
| **Reported** | A provider or seeded record supplied a value. It may be stale and should be confirmed directly. |
| **Planned** | A product or partnership goal that is not live yet. |

In particular, a seeded pharmacy verification flag is simulated and is not
evidence of a current DGDA licence or completed due diligence. Seeded doctor
profiles are fictional unless a page explicitly identifies a verified real
provider through an approved process.

## What the prototype demonstrates

- Symptom intake and urgency-oriented next-step guidance.
- Doctor discovery, appointment and clinician workflows.
- Hospital directory and reported capacity workflows.
- Prescription and pharmacy search workflows.
- Patient records, consent boundaries and role-based portals.
- Admin-only hospital directory creation and editing, ward setup and
  staff-reported bed updates, pending-doctor verification, and pharmacy/lab
  provider registration and verification review.
- Project mission and prototype scope at `frontend/about.html`.

The interface should avoid claims of lives saved, reduced mortality, guaranteed
bed availability, verified pharmacy coverage or validated AI performance until
those claims are supported by a governed pilot and documented evidence.

## Suggested pilot scorecard

Measure the complete pathway rather than only searches: care-navigation
sessions, referral acceptance with a published denominator, capacity-data
freshness, median and percentile time to appropriate care, and clinician-
reviewed emergency handoffs. Record safety events and false negatives. Collect
only the minimum consented data needed for these measures.

Validate facility willingness to pay, onboarding cost, support cost, renewal
and partner data quality before treating them as a forecast.

## Health news

Edit the bilingual news list in `frontend/assets/js/home.js` in reverse publication order. Include the original publication date, reporting period, source and direct article URL. Rebuild the frontend to publish changes.

## Contact

The bilingual form at `index.html#contact` posts to `POST /api/v1/contact`.
The backend sends only to info@sasthosetu.org and uses the visitor's email
as Reply-To. Configure SMTP_HOST, SMTP_FROM, SMTP_PORT (default 587) and
optional SMTP_USERNAME and SMTP_PASSWORD for STARTTLS delivery. Contact
mail uses the SMTP configuration independently of ACCOUNT_EMAIL_MODE.
Restart the API after changing configuration. Without delivery, visitors
can open a draft in their mail app and send it themselves.

## Prescription verification

Open [Prescription verification](../frontend/verify.html) without signing in.
Enter the ten-character code issued by SasthoSetu. The form accepts lowercase
letters and removes spaces and hyphens. The issuer excludes I, O, 0 and 1.
From Health records, choose Verify next to the relevant prescription to open
the same check automatically. Treat the code as private because a successful
lookup reveals prescription details.

| Result | What to do |
| --- | --- |
| Valid | Compare the clinician, dates, medicines and directions with the copy in hand. The system checks the stored record, not the clinical suitability of treatment or the contents of a paper copy. |
| No matching record | Check the code and issuing system. Contact the issuing clinic if it still cannot be found. |
| Expired, cancelled or signature mismatch | Ask the prescriber to confirm the current record. |
| Already dispensed | Contact the dispensing pharmacy if the status is unexpected. |
| Service unavailable | Retry online. A failed request does not establish prescription status. |

Verification uses a public POST to `/api/v1/prescriptions/verify`. It does not
record a supply of medication. The separate signed-in dispensing action posts
to `/api/v1/prescriptions/dispense` and marks the code as used. Confirm it
only after supplying medication. Use Clear code and result to remove the
visible information on shared devices. This does not delete the clinical record.
