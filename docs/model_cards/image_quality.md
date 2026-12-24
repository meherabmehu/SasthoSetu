# Model Card — Image Quality Check

**Task** Before any image screen runs, decide whether a photograph or scan is
usable: blurred, too dark, washed out, low-contrast or pixelated images are
returned with a request to retake them, instead of being scored.

**Architecture** 16 measurements of brightness, contrast, sharpness
(Laplacian and gradient statistics) and clipping, plus the intended image type
(skin photograph, chest X-ray, fundus photograph, mouth photograph), then
extra trees (`app/ai/image_quality_model.py`, `ml/train_synthetic_imaging.py`).

**Training data** 3,576 real source images from the imaging datasets, each
copied into five defect variants (dark, washed out, low contrast, blurred,
pixelated) and two harmless ones that must still pass (a small exposure change,
a downscale with JPEG compression): 28,608 examples, split by source image so
no variant of a test image is seen in training.

**Metrics (held-out test)**

| image type | defects caught | good images wrongly rejected |
|---|---|---|
| skin photograph | 97.9% | 0.0% |
| chest X-ray | 98.2% | 0.0% |
| fundus photograph | 98.2% | 0.0% |
| mouth photograph | 98.6% | 0.0% |

**Limitations** The defects are simulated. Real phone photographs fail in
combinations (blur and glare together, a finger over the lens, a cropped
lesion) that the variants do not cover. A rejected image costs the patient a retake; an
accepted poor image is scored with less reliability than the screen's
reported metrics.
