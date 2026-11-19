# SasthoSetu — AIBC 2026 submission strategy

## Selected domain and challenge

**HealthSphere AI / CareAnywhere**

SasthoSetu is an AI-assisted, Bangladesh-first care-navigation platform for
people who face language, distance, connectivity and trust barriers before
they reach a clinician. It is not presented as an autonomous diagnostic system.

## The problem

Patients with an urgent symptom may not know whether to self-care, seek a
consultation, or travel immediately to emergency care. Rural and low-bandwidth
users also face Bangla/Banglish language barriers, fragmented records and poor
continuity between symptom assessment, referral, clinician review and
prescription fulfilment.

## The solution

SasthoSetu accepts Bangla, Banglish or English symptom input; performs an
explainable, escalation-only safety assessment; returns a care pathway; and
connects the patient to verified care workflows. The system supports consented
record access, doctor matching, booking, signed prescriptions, medication
safety checks and offline-oriented access surfaces.

```mermaid
flowchart LR
  P[Patient: Bangla/Banglish/text/image] --> X[Entity extraction]
  X --> S[Deterministic red-flag safety layer]
  S --> T[Explainable care-pathway triage]
  T --> G[Primary-source guidance retrieval]
  T --> H{Needs clinician?}
  H -->|Yes| D[Verified doctor / booking / referral]
  H -->|No| F[Self-care safety-net and follow-up]
  D --> C[Consent-controlled longitudinal record]
  C --> A[Audit trail and verified clinician review]
```

## Truthful demo claims

| Can demonstrate | Must not claim |
|---|---|
| Safety rules, referral flow, consent, signed prescription, multilingual and low-bandwidth-oriented UX | Autonomous diagnosis or clinical effectiveness |
| Research/demo image screening with documented evaluation | Clinical validation in Bangladesh |
| Historical Bangladesh dengue estimates | A live outbreak alert or official current feed |
| Sandbox checkout/telecom paths | Real money movement or delivered SMS/IVR |

## 180-second preliminary video

| Time | Show |
|---:|---|
| 0:00–0:30 | A rural Bangla-speaking patient unsure whether symptoms need urgent travel; state the care-navigation problem. |
| 0:30–1:00 | SasthoSetu's escalation-only triage, clinician handoff and privacy promise. |
| 1:00–2:00 | One end-to-end emergency or referral flow: symptom input → red flag → evidence card → verified clinician/booking. |
| 2:00–2:30 | Architecture: deterministic safety layer, source retrieval, consent, audit trail, offline/PWA. |
| 2:30–3:00 | Pilot KPIs and next step: clinician-reviewed cases and a consented usability study. |

## KPI plan — no fabricated outcomes

Report only values actually collected under the pilot protocol:

1. Percentage of scenarios that complete the care pathway without facilitator help.
2. Time from symptom submission to a completed referral/booking action.
3. Clinician agreement with the proposed urgency band.
4. Emergency false-negative count, reviewed case by case.
5. Bangla/Banglish comprehension and trust score after use.

## Commercial path

Start with B2B2C deployment for clinics, NGOs and telemedicine providers:
free patient safety navigation; organisation subscription for verified clinician
workflow, audit, consented follow-up and interoperability. Expansion is through
Bangla-localised care navigation, not unsupported diagnostic claims.

## Competition alignment

The AIBC guide evaluates innovation, technical excellence, business viability,
global scalability, and responsible AI/data sovereignty. SasthoSetu's strongest
evidence is the separation of deterministic emergency safeguards from ML,
clinician verification, explicit consent, provenance-labelled data and a
deployed full-stack workflow. The largest remaining evidence need is a real,
consented pilot—not invented usage metrics.
