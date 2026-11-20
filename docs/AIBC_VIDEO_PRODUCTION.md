# AIBC 2026 video production

`artifacts/aibc-video/SasthoSetu_AIBC_2026_180s_sync.mp4` is the current
locally rendered 1080p preliminary submission asset. It combines neural
synthetic narration, distinct animated AI-generated rural scenarios, an actual
recorded deployed Render interaction (Bangla typing → submit → urgent result →
WHO reference cards), and an explicit AI system-flow diagram. It does not use
made-up metrics or outcomes.

The video follows six 30-second narration chapters: problem, solution, live
triage demonstration, care handoff/product scope, AI approach, and impact/next
step. Scenario motion is a gentle pan/zoom animation; website captures are
confined to the demo block. The renderer has no on-screen timer, presenter
slide, error screen, freeze-frame hold, or slow-motion playback. It produces
one continuous narration track across all 180 seconds. Its narration is
intentionally explicit that the prototype is not an autonomous diagnostic
system, image screening is research-only, and payments/capacity data are not
live. It also states that documented online/reference data is used where
complete local real-world data is unavailable, pending governed local data.

## Rebuild

1. Install FFmpeg Essentials and install Python packages from
   `requirements-dev.txt`, plus `edge-tts`.
2. Provide a disposable demo account only in the shell session:

   ```powershell
   $env:AIBC_DEMO_EMAIL = 'demo-account@example.org'
   $env:AIBC_DEMO_PASSWORD = 'replace-this'
   .\.venv\Scripts\python.exe tools\capture_aibc_screens.py
   ```

3. Record the deployed interactive demo without recording credentials, capture
   the AI system diagram, then render the current MP4:

   ```powershell
   $env:AIBC_DEMO_EMAIL = 'demo-account@example.org'
   $env:AIBC_DEMO_PASSWORD = 'replace-this'
   .\.venv\Scripts\python.exe tools\record_aibc_live_demo.py
   .\.venv\Scripts\python.exe tools\capture_aibc_diagram.py
   .\.venv\Scripts\python.exe tools\render_aibc_video_v4.py
   ```

Never record credentials, access tokens, patient-identifying data, fabricated
outcomes, or unlicensed voice clones. Review the generated MP4 before
submission; captures are time-stamped snapshots of the live deployment.
