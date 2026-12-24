# Model Card — Image Screens (2026-12-24 release)

Eight screens read a photograph or a film and answer one question: does this
need a doctor, and how soon. None names a diagnosis to the patient. The
pigmented-lesion classifier has its own card ([skin_lesion.md](skin_lesion.md)).

## Shared design

**Features** Each image is described twice. First, 32 handcrafted
measurements (`app/ai/skin_features.py`): colour, contrast, asymmetry,
border, texture and intensity statistics a clinician can be shown. Second,
since this release, 768 features from DINOv2-small (Meta, Apache-2.0), a
frozen pretrained vision model run through ONNX Runtime on the CPU
(`app/ai/image_embedding.py`): its summary token and the mean of its patch
tokens, from a 224-pixel centre crop. DINOv2 is not trained here. The model
file is `artifacts/image_embedding.onnx` (24 MB, 8-bit quantised), and its
SHA-256 in `image_embedding.json` is checked before it is loaded. A saved
screen records which features it was trained on (`feature_set`). A screen
that needs DINOv2 features reports itself unavailable, rather than failing,
where ONNX Runtime or the model file is missing.

**Classifier** For each screen, logistic regression, histogram gradient
boosting and balanced extra trees are fitted, and the best on validation
macro-F1 is kept.

**Referral decision** Class probabilities are summed with concern weights
(the dangerous classes count fully, the milder ones partly) into one score.
The threshold is the highest that still catches 90% of the positive cases
in the validation photographs. It is frozen before the test photographs are
scored.

**Splits** Patient IDs where the source has them, exact pixel duplicates and
perceptual near-duplicates are joined into groups before splitting, so no
group spans training, validation and test. Unreadable images and
conflicting-label duplicates are excluded. Old and new models in the table
below use the identical split.

**Release gate** Groups disjoint, validation recall at least 90%, nonzero
validation specificity, at least 10 positive test images and test recall at
least 80% (`ml/evaluate_imaging.py`). In this release a candidate also had
to miss no more than 1% more of the positive test cases than the model it
would replace. That rule was set after seeing these results, and both
screens it held back are reported below.

## Results on the frozen test photographs

Old = 32 handcrafted features (2026-11-04 release); new = handcrafted plus
DINOv2. Recall is the share of positive cases referred; specificity is the
share of negative cases not referred.

| Screen | Test images (positive) | Recall | Specificity | Referred | Macro-F1 | AUC | Missed | Served |
|---|---|---|---|---|---|---|---|---|
| Tuberculosis | 2,257 (590) | 89.3% → 88.6% | 81.7% → 83.1% | 36.9% → 35.6% | 0.855 → 0.920 | 0.949 → 0.966 | 63 → 67 | **new** |
| Viral rash (MSID) | 153 (55) | 83.6% → 85.5% | 67.3% → 96.9% | 51.0% → 32.7% | 0.515 → 0.855 | 0.817 → 0.986 | 9 → 8 | **new** |
| Verified viral rash (MSLD) | 164 (58) | 96.6% → 98.3% | 18.9% → 49.1% | 86.6% → 67.7% | 0.385 → 0.699 | 0.667 → 0.866 | 2 → 1 | **new** |
| Diabetic retinopathy | 390 (58) | 93.1% → 91.4% | 53.3% → 71.7% | 53.6% → 37.7% | 0.432 → 0.592 | 0.789 → 0.896 | 4 → 5 | **new** |
| Smartphone lesion (PAD) | 318 (141) | 87.2% → 83.0% | 35.0% → 74.6% | 74.8% → 50.9% | 0.341 → 0.575 | 0.719 → 0.862 | 18 → 24 | old |
| Oral cancer | 1,427 (693) | 90.3% → 88.7% | 93.1% → 96.6% | 47.4% → 44.8% | 0.919 → 0.935 | 0.980 → 0.984 | 67 → 78 | old |

Every screen separates the classes better with the new features (AUC and
macro-F1 rise for all six). The difference between screens is where the
validation-chosen threshold lands on the test photographs.

**Held back: smartphone lesion.** At the threshold chosen on validation,
the new model misses 24 of 141 cancers against the old model's 18, while
referring a third fewer people. It is the better model: at the old model's
catch rate (123 of 141) it would wrongly refer 31% of benign lesions instead
of 63%. But it would not be served at that operating point, and six more
missed cancers is not a trade to make without a clinician. The old model
stays.

**Held back: oral cancer.** The new model misses 11 more of 693 carcinomas
for a small gain in specificity. The old model stays.

## The screens

| Screen | Data | Classes (concern weight) |
|---|---|---|
| Tuberculosis | 15,990 chest films, public TB/pneumonia/COVID/normal mirror | tuberculosis 1.0, COVID-19 0.7, pneumonia 0.2, normal 0 |
| Viral rash (MSID) | 770 web-collected photographs, MSID v6 (CC BY 4.0) | monkeypox 1.0, chickenpox 0.3, measles 0.3, normal 0 |
| Verified viral rash (MSLD) | 755 dermatologist-verified originals, MSLD v2 (CC BY 4.0) | monkeypox 1.0, cowpox 0.8, HFMD 0.4, measles 0.4, chickenpox 0.4, healthy 0 |
| Diabetic retinopathy | 2,750 fundus photographs, public 256-pixel mirror | proliferative 1.0, severe 1.0, moderate 0.6, mild 0.3, healthy 0; positive = severe or proliferative |
| Smartphone lesion | 2,298 phone photographs, PAD-UFES-20 (CC BY 4.0, Brazil) | BCC, SCC, melanoma 1.0, actinic keratosis 0.7, naevus 0, seborrhoeic keratosis 0 |
| Oral cancer | 10,002 mouth photographs, public mirror | oral squamous cell carcinoma 1.0, normal 0 |
| General skin (DermNet) | 15,557 clinical photographs, 23 conditions | three referral bands: see a doctor soon, get it checked, watch it |
| Pneumonia | 5,856 paediatric chest films | pneumonia, normal |

DermNet and the pneumonia screen predate the grouped-split protocol: they keep
each source's published train/test split, with thresholds chosen on
validation photographs (DermNet: a tenth of its training split; pneumonia:
the published validation split of 1,045 films). They were retrained the same
way, with the same 1% rule:

| Screen | Test images | Missed | Accuracy | Macro-F1 | Served |
|---|---|---|---|---|---|
| Pneumonia | 624 (390 pneumonia) | 30 → 2 pneumonia | 78.0% → 92.0% | 0.745 → 0.911 | **new** |
| General skin (DermNet) | 2,334 (583 urgent) | 18 → 27 urgent told to watch it | 42.6% → 61.5% | 0.381 → 0.584 | old |

The pneumonia screen's specificity rises from about 54% to 80% (127 → 186
of 234 normal films) and its AUC from 0.872 to 0.983. Its threshold reached
the top of the search range (0.90), so a stricter one might clear more
normal films; that was not tried. DermNet tells apart its 23 conditions far
better, but at the validation-chosen thresholds nine more urgent cases would
be told to watch it, so it is held back like the two above. Results are in
`dermnet_metrics.json` and `chest_xray_metrics.json`.

## Limitations

- **Not clinically validated.** These are public research collections, not
  patients in Bangladesh. A threshold that catches 90% of positives here may
  catch fewer on photographs taken with other phones, in other light.
- **Licences.** Several mirrors declare no licence; HAM10000 is
  non-commercial. Images are not redistributed with this repository.
- **No patient IDs** for the retinopathy and oral mirrors, so their results
  cannot be called patient-independent.
- **Skin tone.** Only the smartphone-lesion screen has a skin-tone audit
  ([skin_tone_audit.md](skin_tone_audit.md)).
- **DINOv2 was trained on web images,** not medical ones. Its features help
  every screen here, but how they behave on unusual images (heavy filters,
  screenshots, drawings) has not been measured. The image-quality check runs
  first.
- **Serving cost.** The DINOv2 step adds about 70 MB of memory and a fraction
  of a second per image on one CPU thread. The serverless (Vercel) bundle
  leaves ONNX Runtime out, so there the screens trained on DINOv2 features
  are unavailable; the Render deployment installs it.
