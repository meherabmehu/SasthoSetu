# Grouped interview pages — design

## Why
The doctor-style interview shows 9 screens (up to 11), one question each,
two taps per screen. Users find it slow and may give up. The questions are
right; the number of screens is the problem.

## Goal
Ask the same questions on about 3 pages instead of 9 screens, with no change
to the safety rules.

Non-goals: dropping questions, changing priorities, the 8-question cap, or
the SMS/IVR/CHW channels (they stay one question at a time).
Anti-goal: a grouped result less urgent than the one-at-a-time result.

## Approaches
- **Group into pages (chosen by the user):** same questions, about 3 pages.
- Ask fewer questions: faster to build, thinner history for the doctor.
- One tap plus "result now": smallest change, still up to 9 screens.

## Design
- A page is the run of questions the one-at-a-time engine would ask next,
  built by running it ahead with "unknown" as a stand-in answer, until the
  stage changes. Stages: danger (priority ≥ 112), basics (age, how long,
  sex, pregnancy), and complaint (everything else). The engine stays the only
  place that decides questions, so priority, the cap, severity reservation and
  danger promotion are unchanged.
- An answer that opens new questions (fever "yes", pressure-like chest pain)
  shows up as one short extra page.
- Request flag `grouped: true` on `/triage/follow-up` and
  `/ai/triage/follow-up`. Default off, so older clients and the rural channels
  are unchanged.
- Response: several `questions`, and `progress` gains `grouped: true` and
  `pages_left` (this page included), estimated by running the rest of the
  interview ahead.
- Web page: each question is a row with tap-to-select answers. The danger page
  has "None of these" / "এগুলোর কোনোটিই নয়", which answers No to every row. One
  button, "Next" / "পরের ধাপ", or "See my result" / "ফলাফল দেখুন" on the last
  page. The step line reads "Step 2 of about 3" / "ধাপ ২ / আনুমানিক ৩".
  Unanswered rows are marked. An unreadable age or number of days is shown
  again with its hint.

## Proof
The history evaluator runs all synthetic cases one at a time and grouped,
and reports pages per interview (median, max) and the rate at which the
grouped result is at least as urgent as the one-at-a-time result. That rate
must be 100%, and the existing rates must stay at 100%.

## Left to the builder
Exact markup and styling, which follow the existing chip styles.
