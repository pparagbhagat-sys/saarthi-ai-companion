# SAARTHI — Gemini Live companion

This is an independent browser voice app using Google's Gemini Live API. It does not use Vapi, Ollama, Piper, or Groq. The API key belongs in this folder's `.env` file and stays server-side.

Gemini Live handles continuous microphone audio, response generation, and speech output in one persistent session. Microphone audio and responses go to Google's API. The browser streams mono PCM16 audio at 16 kHz; Gemini returns native audio at 24 kHz. The model handles turn endings and barge-in and supports Hindi, Marathi, English, and switching languages.

## Memory and conversation history

The app stores approved memories and optional text conversation history in `data/saarthi.sqlite3` (created on first run). Memory is off until you consent in **Memory & settings**, enable it, and manually add the details you want SAARTHI to use. You can view, edit, or delete individual memories, clear all memories, or turn memory off. Only selected memories are added to the next Live session's system context.

Text history has a separate off-by-default control. When enabled, transcript text is saved locally; raw audio and camera frames are never saved in SQLite. You can reopen, rename, or delete conversations. **Clear** only clears the visible transcript; **Start a new conversation** creates a fresh transcript/history record; deleting history does not delete memories. A recent conversation can also appear as a quiet, clickable suggestion.

When proactive behavior is enabled, SAARTHI opens the Live session if the user has not begun speaking after a short grace period. After the user has spoken, it may offer one relevant check-in after three minutes of silence; it skips this while the user or model is active. It can use only consented memories and history for continuity. Camera frames never trigger a proactive turn.

The browser uses a random local identifier to scope this local database. It is not authentication. The server refuses non-loopback `HOST` values because this version has no real authentication. Do not expose it to a network or multiple users without real authentication and authorization. Gemini Live still sends enabled microphone audio and camera frames to Google's API.

The SQLite schema has `preferences`, `memories`, `conversations`, and `messages` tables. Schema initialization is safe to rerun and adds new preference columns through a small migration. Memory rows include category, content, importance, source, approval, and creation/update timestamps. Conversation text is capped per message and conversation history retains at most 1,000 conversations and shows the latest 100 in the list view. SQL operations are parameterized. No dependency was added for this storage layer.

## Camera and expression model

With camera enabled, the app sends JPEG frames to its server about three times per second for local expression estimates and forwards frames to Gemini Live at up to one frame per second. The server runs OpenCV Zoo **YuNet** for face detection and **EmotiEffLib `enet_b0_8_va_mtl`** for facial-expression estimates in a background worker, so inference does not pause microphone streaming. YuNet uses a lower detection threshold and OpenCV profile/frontal cascades as fallbacks, helping with turned faces; the camera page draws a smoothed box around the largest detected face. Frames sent to Gemini include a small caption with the latest tentative OpenCV estimate, allowing Gemini to compare the cue with the whole image and the user's words. Camera context never triggers speech by itself. This is fallible expression estimation, not an emergency monitor. Turn the camera off to stop capturing and sending frames.

After a likely yes/no question, the browser tracks the detected face box across several local frames for repeated vertical nodding or side-to-side movement. It sends a tentative yes/no cue to the Live session only when the motion passes conservative thresholds; SAARTHI may ask for confirmation. This enables simple silent yes/no replies while the camera is on. It is not a full sign-language recognizer: the app has no trained sign-language model, and the low-rate camera stream cannot reliably decode continuous signed sentences. Use text or speech for longer messages.

EmotiEffLib is a small EfficientNet-B0 ONNX model (reported size 16 MB) with eight expression labels. Its reported AffectNet accuracy is around 62% for eight classes. It is more grounded than the old Haar/smile rules, but still fallible and not a measurement of someone's true internal feelings. “Bored” is only a weak estimate derived from neutral expression and low arousal; boredom is not one of the model's trained categories. The local estimate is shown as tentative; Gemini receives the camera image itself and should consider it alongside the user's words. The app processes one face, selecting the largest detected face.

The first camera use downloads YuNet into this project (`models/`) and the EmotiEffLib ONNX weights into the library's user cache. Allow internet access for those first downloads. The YuNet file is SHA-256 checked. Later local expression inference does not need internet, but Gemini Live always requires internet and sends enabled-camera frames to Google.

## Edit SAARTHI's system prompt

Open **`system_prompt.txt`** in this project folder, edit the plain-text instructions, save, then restart `python server.py` and start a new Live session. This file controls personality, humor, language choice, and how Gemini should use camera context. Changes do not affect an already-connected Live session. Memory context is added per user only when memory consent and memory use are both enabled.

## Start on Windows

1. Create a Gemini API key in [Google AI Studio](https://aistudio.google.com/app/apikey).
2. Copy `.env.example` to `.env` in this folder and set `GEMINI_API_KEY=`. Do not paste the key into chat or commit it.
3. In the VS Code terminal, run:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   python server.py
   ```

4. Open `http://127.0.0.1:8790`, allow microphone access, and select **Start Gemini Live**. Enable the camera only if you want to share frames for visual context.

Google's free-tier terms and quotas may change; check [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing) before using it for extended or private conversations.

## Troubleshooting

- `GEMINI_API_KEY is not set`: create this project's `.env` and add the key.
- First camera use reports a model download error: check internet access, install `requirements.txt`, then retry.
- No face detected: improve lighting, face the camera, and move closer.
- API model/access errors: confirm the API key has Live API access and set `GEMINI_LIVE_MODEL` to an available Live model.

## Tests

Run the local persistence tests and syntax/import checks with:

```powershell
 .\.venv\Scripts\python.exe -B -m unittest -v test_memory_store
 .\.venv\Scripts\python.exe -B -c "import server; print('server imported; routes:', len(server.app.routes))"
```

These checks do not require Gemini credentials, a microphone, or a camera. Hardware and an authenticated Gemini Live session must be checked on the target machine.

The primary environment settings are `GEMINI_API_KEY` (required for Live), `GEMINI_LIVE_MODEL`, `GEMINI_LIVE_VOICE`, `HOST` (defaults to `127.0.0.1`), and `PORT` (defaults to `8790`). The `.env` file is local and excluded from backups/source archives.
- Microphone unavailable: use `localhost` and allow microphone access in the browser.

## Guardian email safety alerts

Guardian alerts are off by default. To enable email alerts, configure `SAARTHI_GUARDIAN_ALERTS_ENABLED=true`, `SAARTHI_GUARDIAN_EMAIL`, and the `SAARTHI_EMAIL_*` SMTP settings in the local `.env`, then restart the server. The defaults are for Gmail: `smtp.gmail.com` on port `587` with STARTTLS. Use your email address for both `SAARTHI_EMAIL_SENDER` and `SAARTHI_EMAIL_USERNAME`, and enter an app password in `SAARTHI_EMAIL_PASSWORD`, not your normal account password. Google requires 2-Step Verification for app passwords and cautions that app passwords are less secure than Sign in with Google; see [Google's App Password help](https://support.google.com/mail/answer/185833?hl=en) and [Gmail SMTP settings](https://support.google.com/mail/answer/7104828?hl=en). Other email providers can be used by changing the SMTP host, port, and credentials to their documented settings. Never share your email app password in chat or commit `.env`.

SAARTHI checks typed messages and live input transcription for a limited set of direct self-harm or violence statements in English, Hindi, and Marathi, including some common Hindi and Marathi phrases typed or transcribed in Latin letters. A match emails the guardian a short request to check in; it does not include the transcript. There is a 15-minute default cooldown (`SAARTHI_ALERT_COOLDOWN_SECONDS`) to reduce duplicate alerts. If another phrase matches during cooldown, the app shows that it detected a concern but does not send another email. The browser reports whether the SMTP server accepted the email or the send failed; acceptance does not guarantee delivery to the inbox. Your email provider's sending limits may apply. This phrase-based detector can miss indirect or differently worded risk and can misread quotes or hypotheticals. It is not monitored emergency support and should not be relied on as the only safeguard.


The SAARTHI holographic avatar is served locally from `assets/saarthi-avatar.png` at /avatar.png. The interface shows real connection and camera states; it does not invent CPU or memory readings.
