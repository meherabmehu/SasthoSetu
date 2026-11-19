# AIBC 2026 video production

`artifacts/aibc-video/SasthoSetu_AIBC_2026_180s.mp4` is the locally rendered,
1080p preliminary submission asset. It has a neural synthetic narration and
uses captures from the deployed Render demo, not made-up metrics or outcomes.

The video follows the five required 30-second rulebook sections: problem,
solution, deployed-flow demo, AI approach, and impact/next step. Its narration
is intentionally explicit that the prototype is not an autonomous diagnostic
system, image screening is research-only, and payments/capacity data are not
live.

## Rebuild

1. Install FFmpeg Essentials and install Python packages from
   `requirements-dev.txt`, plus `edge-tts`.
2. Provide a disposable demo account only in the shell session:

   ```powershell
   $env:AIBC_DEMO_EMAIL = 'demo-account@example.org'
   $env:AIBC_DEMO_PASSWORD = 'replace-this'
   .\.venv\Scripts\python.exe tools\capture_aibc_screens.py
   ```

3. Render the MP4:

   ```powershell
   .\.venv\Scripts\python.exe tools\render_aibc_video.py
   ```

Never record credentials, access tokens, patient-identifying data, fabricated
outcomes, or unlicensed voice clones. Review the generated MP4 before
submission; captures are time-stamped snapshots of the live deployment.
