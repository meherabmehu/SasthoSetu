# SasthoSetu — AIBC 2026 preliminary video

Track: **Team-Built Product** · Domain: **HealthSphere AI / CareAnywhere**

This is the exact 180-second structure required by the rulebook. Every claim
below is constrained to what the deployed demo can show. Do not substitute
invented user, clinical, payment, SMS, hospital-capacity or outbreak results.

| Time | Visual to record | Narration |
|---|---|---|
| 0:00–0:30 | `aibc-video.html` scene 1, then `triage.html` Bangla input | “In Bangladesh, a person with chest pain, fever, or breathing difficulty may not know whether to stay home, find a clinician, or travel immediately. Distance, low bandwidth, language and fragmented care make that decision harder. SasthoSetu is built for this first moment: safe care navigation in Bangla, Banglish and English. It does not claim to diagnose. It helps a person reach the right level of care, with a clinician in the loop.” |
| 0:30–1:00 | `aibc-video.html` scene 2, then home/triage page | “Our difference is a safety-first pathway, not a generic chatbot. SasthoSetu combines multilingual symptom understanding with deterministic red-flag rules. A rule can escalate an urgent case, but machine learning or an LLM can never downgrade it. The patient receives a clear pathway, source-grounded information, and a route to verified clinical workflows. It is mobile-friendly, low-bandwidth oriented, and keeps consent and privacy in the design.” |
| 1:00–1:25 | Live: open `triage.html`, enter `বুকে ব্যথা ও শ্বাস নিতে কষ্ট হচ্ছে`, submit | “Here is the live deployed flow. A Bangla symptom description is normalised, then the emergency safety layer detects chest pain and breathing difficulty. The result prioritises emergency referral, shows why that happened, and directs the person to nearby care instead of offering false reassurance.” |
| 1:25–1:45 | Live: scroll triage result: WHO reference cards + AI safety pathway graph | “The result is explainable. You can see the safety pathway from language input through red-flag rules, calibrated ML confidence, and WHO source retrieval. The source cards are references for clinician review, not generated treatment advice.” |
| 1:45–2:00 | Live: show doctor matching/booking or hospitals page | “From there, the same workflow connects to verified doctor matching, booking, consent-controlled records, and signed prescriptions. The demo labels sandbox payments, non-live capacity, and historical surveillance honestly.” |
| 2:00–2:30 | `aibc-video.html` scene 4, then admin Operations tab | “Technically, SasthoSetu is AI-native end to end. A constrained LLM maps free text only to a closed symptom vocabulary after PII redaction. Deterministic rules form the safety graph. Calibrated ML supports confidence, and retrieval uses curated WHO primary sources. Image screening is research-demo only, with quality checks and clinician-review language. The deployed system records de-identified inference health signals, release status, and operational alerts.” |
| 2:30–3:00 | `aibc-video.html` scene 5, then final logo / team slide | “Our next step is not to overclaim. We will run a consented clinician usability pilot, measure pathway completion, clinician agreement and emergency false negatives, and add legally sourced local data only with governance approval. SasthoSetu’s value is practical: helping more people reach appropriate care sooner, while keeping clinical judgment, privacy and data sovereignty central. We are building CareAnywhere from Bangladesh for low-resource settings everywhere.” |

## Required capture order

For a refreshed submission video, record the routine and urgent scenarios
from the current triage interface. Show the routine follow-up question, then
the urgent result that bypasses the interview. Use the unified image intake
to point out the category selector and optional symptom note. The linked
judge page can carry the extra examples and the versioned evaluation details
so the recording keeps its three-minute limit.

1. Open the deployed site at `https://sasthosetu.onrender.com/aibc-video.html`.
2. Start a 1920×1080 screen recording; hide browser bookmarks, notifications and
   credentials.
3. Use the five timings above. Use an authenticated demo account only where a
   protected page needs it; do not show an access token or private profile.
4. Keep total duration **at or below 180 seconds**. Export MP4, 1080p.
5. Review the final file: no fake metrics, no claim that payment/SMS/IVR is
   live, no claim of clinical validation, and no patient-identifying data.

## AI voice asset — blocked in this workspace

The narration is final and recording-ready, but this workspace has no
configured text-to-speech credential or video-rendering tool. To create the
requested AI voice track, supply one approved TTS provider/API credential or
record a human voice. The final voice should follow this script verbatim and
keep the 180-second time budget. Do not use an unlicensed voice clone.
