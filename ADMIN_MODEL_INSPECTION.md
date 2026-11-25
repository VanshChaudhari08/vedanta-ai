# Admin model information

The Models page reads class labels from an offline inspection manifest instead of
loading every detector inside a web request. The primary detection workflow and
its model cache are unchanged.

After deploying, replacing, or adding trusted application weight files, run:

```powershell
python manage.py inspect_model_files --benchmark --runs 5
```

To inspect class labels without running predictions:

```powershell
python manage.py inspect_model_files
```

Results are written atomically to `.cache/model-metadata.json`. This file must be
available to the web process on the same deployment. Regenerate it on a new host.
The manifest includes each weight file's size, modification time, and SHA-256.
The reader rejects inspection results when the size or modification time changes.
Deleting or corrupting the manifest leaves the page functional; uninspected files
are shown without invented class metadata.

Expand a model's metadata to see its class list and synthetic CPU timing. Timing
uses a black 640 × 640 image, one warm-up, and the configured number of runs. It
measures the prediction call including preprocessing and postprocessing, excluding
model loading. The recorded median is a local diagnostic measurement, affected by
CPU load and hardware. It is not a production performance guarantee or an accuracy
evaluation. Existing recorded scan timings remain a separate statistic.

Validation accuracy still requires a labelled evaluation dataset compatible with
each detector's task and class mapping. Neither prediction confidence nor synthetic
image timings establish validation accuracy.

## Visual verification

At implementation time the browser connection reported no available browser.
Automated template/responsive checks are not a substitute for visual testing.
Pending browser checks cover admin dashboard, users, notifications, history,
reports, feedback, models, profile, settings, and audit logs at 320, 360, 390,
430, 768, 1024, 1280, and 1440 pixels, including expanded metadata and Hindi/Gujarati.
