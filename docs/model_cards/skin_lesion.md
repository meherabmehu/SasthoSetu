# Model Card — Skin Lesion Referral Classifier (2026-12-24 release)

**Task** Decide, from a photograph of a skin lesion, whether it should be seen
by a dermatologist. Seven diagnoses are scored internally; what the patient is
shown is a referral band.

**Architecture** 32 handcrafted features followed by 768 DINOv2-small
features → multinomial logistic regression (standardised, balanced class
weights). Validation macro-F1 0.6537, compared with 0.6044 for histogram
gradient boosting and 0.3414 for balanced extra trees. The previous release
used the handcrafted features alone (validation macro-F1 0.4812).

The handcrafted block is kept first and unchanged. A dermatologist assessing a
mole looks at asymmetry, border irregularity, colour variation and diameter —
the ABCD rule — and those measurements can be shown to a clinician and argued
with. On their own they miss the texture and structure a learned model sees,
so the features of DINOv2-small, a frozen pretrained vision model (Meta,
Apache-2.0, not trained here), follow them. See
[image_screens.md](image_screens.md#shared-design) for how they are computed
and checked.

Measured per image: colour statistics in RGB and HSV over the lesion and the
surrounding skin, lesion-to-skin contrast, colour variegation, asymmetry across
both axes, border irregularity, eccentricity, solidity, edge density, intensity
entropy, and blue-white veil fraction.

**Training data** HAM10000 — 10,015 dermatoscopic images from the Medical
University of Vienna. Diagnoses confirmed by histopathology (over half),
follow-up, expert consensus or confocal microscopy. Two exact duplicates were
excluded. Lesion IDs and pixel/perceptual components remain disjoint across
8,029 training, 1,014 validation and 970 test images. Patient IDs are unavailable;
lesion separation does not establish patient-independent evaluation.

| Class | Images | Risk |
|---|---|---|
| nv — melanocytic nevus | 6,705 | benign |
| mel — melanoma | 1,113 | malignant |
| bkl — benign keratosis | 1,099 | benign |
| bcc — basal cell carcinoma | 514 | malignant |
| akiec — actinic keratosis | 327 | precancerous |
| vasc — vascular lesion | 142 | benign |
| df — dermatofibroma | 115 | benign |

**Metrics (frozen grouped test, n=970)**

| metric | 2026-11-04 | this release |
|---|---|---|
| macro AUC (7-class) | 0.9009 | 0.9434 |
| accuracy | 0.7309 | 0.7742 |
| macro-F1 (7-class) | 0.4326 | 0.6485 |
| **malignant / precancerous recall** | **0.8860** | **0.8964** |
| malignant / precancerous precision | 0.3734 | 0.3697 |
| specificity | 0.6306 | 0.6203 |
| missed malignant / precancerous (of 193) | 22 | 20 |

The referral decision sums probability across malignant and precancerous
classes, using a threshold chosen on validation for at least 90% recall.
Observed test recall is 89.6%, with a 95% component-bootstrap interval of
84.7%–94.2%. Validation calibration does not guarantee the same recall on new cases.

The gain is mostly in telling the seven diagnoses apart (macro-F1 0.43 →
0.65); the referral decision itself barely moves. About 63% of flagged test
images have benign source labels. Over-referral and
missed positives both need clinician review. The
[retraining report](../MODEL_RETRAINING_2026-11-04.md) records the complete protocol,
uncertainty and exclusions. Historical scores used a different split and are
not directly comparable.

**Safety design** The response never names a cancer as a conclusion. It returns
one of three bands — see a dermatologist soon, worth getting checked, keep an
eye on it — with the ranked possibilities shown beneath for a reviewing
clinician. Every response carries a bilingual disclaimer. A borderline result
in a patient aged 60 or over is nudged towards review rather than away from it.

**Limitations**

- **Dermatoscopic, not phone photographs.** Every training image was taken
  through a lens pressed against the skin under even lighting. A photograph
  taken on a phone in a village will not look like that, and the model has
  never seen one. This is the largest single caveat.
- **Skin tone.** HAM10000 is overwhelmingly light-skinned European data. Its
  behaviour on Bangladeshi skin is unvalidated and cannot be assumed.
- **Pigmented lesions only.** Infections, burns, fungal rashes and the many
  other skin conditions common in Bangladesh are not represented at all. A
  confident "ordinary mole" on something that is not a mole is possible.
- Non-commercial licence (CC BY-NC 4.0), so images are not redistributed with
  this repository.

**Clinical validation** Not performed. Required before any real-world use, as
for every model in this project. The precondition is a BMDC-registered
dermatology review and evaluation against images captured on the phones people
actually own.

**Citation** Tschandl, P., Rosendahl, C. & Kittler, H. The HAM10000 dataset, a
large collection of multi-source dermatoscopic images of common pigmented skin
lesions. *Scientific Data* 5, 180161 (2018).
