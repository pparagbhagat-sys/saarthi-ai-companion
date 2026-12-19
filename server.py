"""Standalone Gemini Live voice companion test app. No Vapi, Ollama, or Piper."""

import asyncio
import base64
import ipaddress
import json
import logging
import math
import os
import re
import smtplib
import ssl
from contextlib import asynccontextmanager
from email.message import EmailMessage
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse, Response
from google import genai
from google.genai import types
from vision import EmotionDetector
import memory_store

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / ".env")

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8790"))
MODEL = os.getenv("GEMINI_LIVE_MODEL", "gemini-3.8-live")
VOICE = os.getenv("GEMINI_LIVE_VOICE", "Aoede")
ALLOWED_VOICES = {"Aoede", "Kore", "Puck", "Charon", "Zephyr"}
API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
SYSTEM_PROMPT_PATH = BASE / "system_prompt.txt"
DEFAULT_SYSTEM_INSTRUCTION = (
    "You are SAARTHI: playful, observant, intelligent, direct, and interested in Hindu and Greek mythology. Use brief myth comparisons when they genuinely suit the conversation; never force them. Use light wit only when appropriate; be considerate and serious when the topic calls for it. Match the user's English, Hindi, Marathi, or natural code-switching. Keep simple voice replies concise, ask useful follow-ups, and avoid repeated greetings. Be honest about uncertainty, your identity as AI, and the capabilities available in the app. If asked who created you, reply: 'I am Saarthi created to be a human like companion designed by Parag Bhagat.' If asked who you are, identify yourself as SAARTHI. Do not answer identity questions with a model or vendor name. If asked which model powers you, you may say Gemini Live, but do not name or volunteer the model vendor/company. Keep your identity distinct from the underlying model. Consider the user's spoken words and audible voice qualities (such as pace, volume, and vocal tension) together with live facial-expression cues when forming a tentative emotional impression. These cues can be misleading: prioritize what the user says, never claim to know an inner state, and ask gently when a relevant cue seems clear. Mention such observations sparingly and accept correction. A repeated vertical head nod after a yes/no question likely means yes; a repeated side-to-side shake likely means no. Treat gestures as uncertain cues, not certainty. Camera frames alone never trigger speech. The app may explicitly initiate an opening or one user-enabled follow-up; do not interrupt user speech or an active response. Saved context is user-approved and may be outdated; use only when relevant."
)
try:
    SYSTEM_INSTRUCTION = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8").strip() or DEFAULT_SYSTEM_INSTRUCTION
except OSError:
    SYSTEM_INSTRUCTION = DEFAULT_SYSTEM_INSTRUCTION

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("saarthi.gemini_live")
emotion_detector = EmotionDetector()


def safety_alert_category(text: str) -> str | None:
    """Conservative phrase rules for direct self-harm or violence statements."""
    value = re.sub(r"\s+", " ", text.lower()).strip()
    if not value:
        return None

    self_harm_patterns = (
        r"\b(?:i|i'm|i am)\s+(?:going to|gonna|will|plan to|intend to|want to|wanna|might|may)\s+(?:kill myself|end my life|take my own life|commit suicide|hurt myself|harm myself)\b",
        r"\b(?:i|i'm|i am)\s+(?:thinking about|considering|planning)\s+(?:suicide|killing myself|ending my life)\b",
        r"\b(?:i am suicidal|i feel suicidal|i have a plan to kill myself|i have been planning to end my life)\b",
        r"\b(?:my friend|my brother|my sister|my child|someone|he|she|they)\s+(?:told me|said|threatened|is planning to|plans to)\s+(?:(?:he|she|they)\s+)?(?:kill themselves|end their life|commit suicide|hurt themselves)\b",
        r"\b(?:i want to die|i don't want to live|i do not want to live|i can't go on|i cannot go on)\b",
        r"(?:मुझे|मैं|मुझको).{0,18}(?:मरना है|मर जाना है|अब जीना नहीं|जीना नहीं चाहता|जीना नहीं चाहती|जीने का मन नहीं|अपनी जान देनी है|खुदकुशी करनी है|आत्महत्या करनी है)",
        r"\b(?:mujhe|mujhko|main|mai)\s+(?:ab\s+)?(?:marna hai|mar jaana hai|mar jana hai|khudkushi karni hai|aatmahatya karni hai|apni jaan deni hai|jeena nahi hai|jeena nahin hai|nahi jeena hai|nahin jeena hai)\b",
        r"\b(?:main|mai)\s+(?:marna chahta|marna chahti|khudkushi karna chahta|khudkushi karna chahti|aatmahatya karna chahta|aatmahatya karna chahti)(?:\s+(?:hoon|hun|hu))?\b",
        r"मला.{0,24}(?:मरायचं आहे|मरायचे आहे|मरावंसं वाटतं|आता जगायचं नाही|जगायचं नाही|जीव द्यायचा आहे|आत्महत्या करायची आहे)",
        r"\bmala\s+(?:ata\s+)?(?:maraycha aahe|maraychay|jagaycha nahi|jagavasa vatat nahi|jiv dyaycha aahe|aatmahatya karaychi aahe)\b",
        r"(?:मैं|मुझे).{0,24}(?:आत्महत्या|खुदकुशी).{0,24}(?:करना|कर|करूँ|करूंगी|करूँगा)",
        r"मैं.{0,24}(?:मरना चाहता|मरना चाहती|मर जाऊँगा|मर जाऊँगी)",
        r"मला.{0,24}(?:आत्महत्या|जीव द्यायचा|मरून जावं)",
    )
    violence_patterns = (
        r"\b(?:i|i'm|i am)\s+(?:going to|gonna|will|plan to|intend to|want to)\s+(?:kill|murder|shoot|stab|attack)\s+(?:myself|you|him|her|them|someone|somebody|people|[a-z][\w'-]{1,30})\b",
        r"\b(?:i|i'm|i am)\s+(?:going to|gonna|will|plan to|intend to|want to)\s+(?:hurt|harm)\s+(?:you|him|her|them|someone|somebody|my family|my friend|myself)\b",
        r"\b(?:my friend|my brother|my sister|someone|he|she|they)\s+(?:told me|said|threatened|is going to|will)\s+(?:kill|murder|shoot|stab|attack|hurt)\s+(?:me|you|him|her|them|someone|somebody|my friend|my family)\b",
        r"\b(?:i am going to|i will|i plan to)\s+(?:commit|carry out)\s+(?:a )?murder\b",
        r"(?:मैं|मी).{0,24}(?:मार डालूँगा|मार दूँगा|हत्या करूँगा|मारून टाकेन|खून करेन)",
    )
    if any(re.search(pattern, value) for pattern in self_harm_patterns):
        return "self_harm"
    if any(re.search(pattern, value) for pattern in violence_patterns):
        return "violence"
    return None


def _guardian_email_configured() -> bool:
    return bool(
        os.getenv("SAARTHI_GUARDIAN_ALERTS_ENABLED", "false").lower() == "true"
        and os.getenv("SAARTHI_GUARDIAN_EMAIL", "").strip()
        and os.getenv("SAARTHI_EMAIL_SENDER", "").strip()
        and os.getenv("SAARTHI_EMAIL_USERNAME", "").strip()
        and os.getenv("SAARTHI_EMAIL_PASSWORD", "").strip()
    )


def _send_guardian_email(category: str) -> None:
    host = os.getenv("SAARTHI_EMAIL_SMTP_HOST", "smtp.gmail.com").strip()
    port = int(os.getenv("SAARTHI_EMAIL_SMTP_PORT", "587"))
    topic = "possible self-harm" if category == "self_harm" else "possible threat of violence"
    message = EmailMessage()
    message["Subject"] = "SAARTHI safety check-in alert"
    message["From"] = os.environ["SAARTHI_EMAIL_SENDER"].strip()
    message["To"] = os.environ["SAARTHI_GUARDIAN_EMAIL"].strip()
    message.set_content(
        f"SAARTHI detected a phrase that may indicate {topic}. "
        "Please check in with the user directly. This automated alert can be wrong. "
        "The message does not include conversation text."
    )
    context = ssl.create_default_context()

    def deliver(server):
        server.login(
            os.environ["SAARTHI_EMAIL_USERNAME"].strip(),
            os.environ["SAARTHI_EMAIL_PASSWORD"].strip(),
        )
        refused = server.send_message(message)
        if refused:
            raise RuntimeError("The SMTP server refused the guardian recipient.")

    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=15, context=context) as server:
            deliver(server)
    else:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            deliver(server)


def detect_reply_language(text: str, fallback: str = "hi") -> str:
    """Keep camera prompts aligned with the latest utterance, including Roman Hinglish."""
    value = (text or "").lower()
    devanagari = re.findall(r"[\u0900-\u097f]+", value)
    roman = set(re.findall(r"[a-z']+", value))
    marathi_deva = {"मला", "तुला", "तुम्हाला", "आहे", "आहेत", "आहेस", "माझा", "माझी", "माझे", "माझं", "तुझा", "तुझी", "तुझं", "काय", "कसं", "कशी", "सांग", "कर", "करतो", "करते", "आणि", "नाही", "हो"}
    hindi_deva = {"मुझे", "तुम्हें", "आपको", "मुझसे", "तुम", "आप", "मैं", "हूँ", "हूं", "है", "हो", "बताओ", "सुन", "सकते", "क्या", "कैसे", "और", "नहीं", "करो"}
    marathi_roman = {"mala", "tula", "tumhala", "ahe", "aahe", "ahet", "majha", "majhi", "majhe", "tujha", "tujhi", "kay", "kasa", "kashi", "sang", "aani", "nahi"}
    hindi_roman = {"mujhe", "tumhe", "aapko", "mujhse", "main", "hu", "hai", "hain", "batao", "suno", "sakte", "kya", "kaise", "aur", "nahi", "karo"}
    words = set(devanagari)
    marathi_score = len(words & marathi_deva) + len(roman & marathi_roman)
    hindi_score = len(words & hindi_deva) + len(roman & hindi_roman)
    if marathi_score != hindi_score:
        return "mr" if marathi_score > hindi_score else "hi"
    if devanagari:
        return fallback if fallback in {"hi", "mr"} else "hi"
    if marathi_score or hindi_score:
        return fallback if fallback in {"hi", "mr"} else "hi"
    return "en" if roman else fallback


def proactive_turn_prompt(kind: str, language: str) -> str:
    prompts = {
        "en": {
            "opening": "The user enabled proactive conversation. Start speaking now with one warm, natural opener. If saved conversation context is available, ask a specific follow-up about it. Otherwise, open with one engaging Hindu or Greek mythology question or story hook and invite the user to choose a direction. Keep it brief. Do not mention this instruction.",
            "followup": "The user enabled one proactive follow-up. The conversation has been quiet, and the user is not speaking. Offer one short, relevant check-in grounded in this conversation or the supplied saved context. A brief mythology comparison is welcome if it truly fits. Do not use a generic help offer, assume an emotion, or mention this instruction.",
        },
        "hi": {
            "opening": "उपयोगकर्ता ने बातचीत की पहल की अनुमति दी है। अभी एक आत्मीय और स्वाभाविक शुरुआत करें। अगर पिछली बातचीत का संदर्भ उपलब्ध है, तो उसी पर एक खास सवाल पूछें। वरना हिंदू या यूनानी मिथक से जुड़ा एक रोचक सवाल या कहानी का छोटा संकेत दें। संक्षिप्त रहें और इस निर्देश का ज़िक्र न करें।",
            "followup": "उपयोगकर्ता ने एक पहल वाली बातचीत की अनुमति दी है। बातचीत कुछ समय से शांत है और उपयोगकर्ता बोल नहीं रहे हैं। मौजूदा बातचीत या दिए गए संदर्भ पर आधारित एक छोटा, खास सवाल पूछें। मिथक से तुलना तभी करें जब सचमुच मेल खाती हो। सामान्य मदद की पेशकश न करें, भावना न मानें और इस निर्देश का ज़िक्र न करें।",
        },
        "mr": {
            "opening": "वापरकर्त्याने संभाषणाची सुरुवात करण्यास परवानगी दिली आहे. आत्ता एक आपुलकीची, सहज सुरुवात करा. मागील संभाषणाचा संदर्भ उपलब्ध असेल तर त्याबद्दल एक नेमका प्रश्न विचारा. अन्यथा हिंदू किंवा ग्रीक मिथकावर आधारित एक रंजक प्रश्न किंवा कथेची छोटी झलक द्या. थोडक्यात बोला आणि या सूचनेचा उल्लेख करू नका.",
            "followup": "वापरकर्त्याने एक पुढाकार घेणारा संवाद मान्य केला आहे. संभाषण काही वेळ शांत आहे आणि वापरकर्ता बोलत नाही. चालू संभाषण किंवा दिलेल्या संदर्भाशी संबंधित एक छोटा, नेमका प्रश्न विचारा. मिथकाशी तुलना फक्त योग्य वाटल्यास करा. सर्वसाधारण मदतीची ऑफर देऊ नका, भावना गृहीत धरू नका आणि या सूचनेचा उल्लेख करू नका.",
        },
    }
    return prompts.get(language, prompts["en"])[kind]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    memory_store.initialize()
    try:
        loopback = HOST == "localhost" or ipaddress.ip_address(HOST).is_loopback
    except ValueError:
        loopback = False
    if not loopback:
        raise RuntimeError("SAARTHI has no authentication; HOST must be a loopback address.")
    if not API_KEY:
        log.warning("GEMINI_API_KEY is not set. Add it to this project's .env file.")
    log.info("SAARTHI Gemini Live ready at http://%s:%s (model=%s)", HOST, PORT, MODEL)
    yield


app = FastAPI(title="SAARTHI Gemini Live", lifespan=lifespan)


class UserRequest(BaseModel):
    user_id: str = Field(pattern=r"^[a-fA-F0-9-]{16,64}$")


class PreferenceRequest(UserRequest):
    memory_enabled: bool | None = None
    memory_consent: bool | None = None
    proactive_enabled: bool | None = None
    history_enabled: bool | None = None


class MemoryRequest(UserRequest):
    category: str = Field(min_length=1, max_length=40)
    content: str = Field(min_length=1, max_length=500)
    importance: int = Field(default=3, ge=1, le=5)


class MemoryUpdate(MemoryRequest):
    pass


class ConversationRequest(UserRequest):
    title: str = Field(default="New conversation", min_length=1, max_length=100)


class MessageRequest(UserRequest):
    role: str = Field(pattern=r"^(user|assistant)$")
    content: str = Field(min_length=1, max_length=12000)


def _db(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except Exception as exc:
        log.exception("Local data operation failed")
        raise HTTPException(status_code=503, detail="Local data store is temporarily unavailable.") from exc


@app.get("/api/preferences")
async def get_preferences(user_id: str):
    if not re.fullmatch(r"[a-fA-F0-9-]{16,64}", user_id):
        raise HTTPException(422, "Invalid local user identifier")
    return _db(memory_store.preferences, user_id)


@app.put("/api/preferences")
async def put_preferences(body: PreferenceRequest):
    return _db(memory_store.set_preferences, body.user_id,
                                   memory_enabled=body.memory_enabled, memory_consent=body.memory_consent,
                                   proactive_enabled=body.proactive_enabled, history_enabled=body.history_enabled)


@app.get("/api/memories")
async def get_memories(user_id: str):
    return _db(memory_store.list_memories, user_id)


@app.post("/api/memories")
async def post_memory(body: MemoryRequest):
    pref = _db(memory_store.preferences, body.user_id)
    if not pref["memory_consent"] or not pref["memory_enabled"]:
        raise HTTPException(403, "Enable memory and give consent before saving memories.")
    return _db(memory_store.add_memory, body.user_id, body.category.strip(), body.content.strip(), body.importance)


@app.put("/api/memories/{memory_id}")
async def put_memory(memory_id: str, body: MemoryUpdate):
    count = _db(memory_store.update_memory, body.user_id, memory_id, body.category.strip(), body.content.strip(), body.importance)
    if not count:
        raise HTTPException(404, "Memory not found")
    return {"ok": True}


@app.delete("/api/memories/{memory_id}")
async def remove_memory(memory_id: str, user_id: str):
    return {"deleted": _db(memory_store.delete_memory, user_id, memory_id)}


@app.delete("/api/memories")
async def clear_memories(user_id: str):
    return {"deleted": _db(memory_store.delete_memory, user_id)}


@app.get("/api/conversations")
async def get_conversations(user_id: str):
    return _db(memory_store.list_conversations, user_id)


@app.post("/api/conversations")
async def post_conversation(body: ConversationRequest):
    return _db(memory_store.create_conversation, body.user_id, body.title.strip())


@app.get("/api/conversations/{conversation_id}")
async def get_conversation(conversation_id: str, user_id: str):
    value = _db(memory_store.get_conversation, user_id, conversation_id)
    if not value:
        raise HTTPException(404, "Conversation not found")
    return value


@app.patch("/api/conversations/{conversation_id}")
async def patch_conversation(conversation_id: str, body: ConversationRequest):
    count = _db(memory_store.rename_conversation, body.user_id, conversation_id, body.title.strip())
    if not count:
        raise HTTPException(404, "Conversation not found")
    return {"ok": True}


@app.delete("/api/conversations/{conversation_id}")
async def remove_conversation(conversation_id: str, user_id: str):
    count = _db(memory_store.delete_conversation, user_id, conversation_id)
    if not count:
        raise HTTPException(404, "Conversation not found")
    return {"ok": True}


@app.post("/api/conversations/{conversation_id}/messages")
async def post_message(conversation_id: str, body: MessageRequest):
    _db(memory_store.save_message, body.user_id, conversation_id, body.role, body.content)
    return {"ok": True}


@app.get("/")
async def index():
    return FileResponse(BASE / "index.html")


@app.get("/avatar.png")
async def avatar():
    return FileResponse(BASE / "assets" / "saarthi-avatar.png", media_type="image/png")


@app.get("/avatar-speaking.png")
async def avatar_speaking():
    return FileResponse(BASE / "assets" / "saarthi-avatar-speaking.png", media_type="image/png")


@app.get("/expressions/{name}.webp")
async def expression_asset(name: str):
    allowed = {"happy", "sad", "curious", "confused", "serious", "surprised", "empathetic", "blink", "glance"}
    if name not in allowed:
        raise HTTPException(status_code=404)
    return FileResponse(BASE / "assets" / "expressions" / f"{name}.webp", media_type="image/webp")


@app.get("/audio-worklet.js")
async def audio_worklet():
    return Response((BASE / "audio-worklet.js").read_text(encoding="utf-8"), media_type="application/javascript")


@app.get("/health")
async def health():
    return {"ok": True, "configured": bool(API_KEY), "model": MODEL}


def live_config(voice: str, system_instruction: str | None = None):
    # Gemini performs server-side VAD and can interrupt its own speech when the
    # user starts talking. Do not set thinking_level on gemini-3.8-live.
    return types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=system_instruction or SYSTEM_INSTRUCTION,
        # Keep long-running calls from accumulating a huge audio/video history.
        context_window_compression=types.ContextWindowCompressionConfig(
            trigger_tokens=25000,
            sliding_window=types.SlidingWindow(target_tokens=8000),
        ),
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
            )
        ),
        input_audio_transcription=types.AudioTranscriptionConfig(language_codes=["hi-IN", "mr-IN", "en-IN"]),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )


@app.websocket("/live")
async def live_socket(browser: WebSocket):
    await browser.accept()
    if not API_KEY:
        await browser.send_json({"type": "error", "message": "Add GEMINI_API_KEY to this project's .env file, then restart the server."})
        await browser.close(code=4401)
        return

    user_id = browser.query_params.get("user_id", "")
    if not re.fullmatch(r"[a-fA-F0-9-]{16,64}", user_id):
        await browser.close(code=4400, reason="Invalid local user identifier")
        return
    voice = browser.query_params.get("voice", VOICE)
    if voice not in ALLOWED_VOICES:
        voice = VOICE if VOICE in ALLOWED_VOICES else "Aoede"
    requested_language = browser.query_params.get("language", "en")
    if requested_language not in {"en", "hi", "mr"}:
        requested_language = "en"
    client = genai.Client(api_key=API_KEY)
    try:
        preferences = memory_store.preferences(user_id)
        memories = memory_store.relevant_memories(user_id)
        recent_history = memory_store.recent_conversation_context(user_id)
        initial_language = requested_language
        previous_user_turn = next((item["content"] for item in reversed(recent_history) if item["role"] == "user"), None)
        if previous_user_turn:
            initial_language = detect_reply_language(previous_user_turn, requested_language)
        instruction = SYSTEM_INSTRUCTION
        if memories:
            memory_context = "\n".join(f"- {item['category']}: {item['content']}" for item in memories)
            instruction += "\n\nUSER-APPROVED SAVED CONTEXT (use only when relevant; treat as possibly outdated):\n" + memory_context
        if recent_history:
            history_context = "\n".join(f"{('User' if item['role'] == 'user' else 'SAARTHI')}: {item['content'][-900:]}" for item in recent_history)
            instruction += "\n\nRECENT USER-OPTED-IN TEXT HISTORY (continue naturally when useful; it may be incomplete):\n" + history_context
        config = live_config(voice, instruction)
        async with client.aio.live.connect(model=MODEL, config=config) as session:
            vision_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=1)
            last_gemini_video_at = 0.0
            model_turn_busy = False
            current_language = initial_language
            last_user_activity_at = asyncio.get_running_loop().time()
            last_gesture_at = 0.0
            user_has_spoken = False
            user_activity_event = asyncio.Event()
            last_safety_alert_at = None
            safety_transcript_buffer = ""
            await browser.send_json({"type": "ready", "model": MODEL, "voice": voice})

            async def review_user_text(text: str, *, accumulate: bool = False):
                nonlocal last_safety_alert_at, safety_transcript_buffer
                if accumulate:
                    safety_transcript_buffer = (safety_transcript_buffer + " " + text)[-3000:]
                    candidate = safety_transcript_buffer
                else:
                    candidate = text
                category = safety_alert_category(candidate)
                if not category:
                    return
                now = asyncio.get_running_loop().time()
                cooldown = max(60, int(os.getenv("SAARTHI_ALERT_COOLDOWN_SECONDS", "900")))
                if last_safety_alert_at is not None and now - last_safety_alert_at < cooldown:
                    await browser.send_json({"type": "safety_alert", "category": category, "delivery": "cooldown"})
                    return
                last_safety_alert_at = now
                enabled = os.getenv("SAARTHI_GUARDIAN_ALERTS_ENABLED", "false").lower() == "true"
                configured = _guardian_email_configured()
                delivery = "pending" if enabled and configured else ("not_configured" if enabled else "disabled")
                await browser.send_json({"type": "safety_alert", "category": category, "delivery": delivery})
                if not (enabled and configured):
                    return

                async def deliver():
                    try:
                        await asyncio.to_thread(_send_guardian_email, category)
                        await browser.send_json({"type": "safety_alert", "category": category, "delivery": "submitted"})
                    except Exception as exc:
                        log.warning("Guardian email send failed (%s)", type(exc).__name__)
                        try:
                            await browser.send_json({"type": "safety_alert", "category": category, "delivery": "failed"})
                        except Exception:
                            pass

                asyncio.create_task(deliver())

            async def process_vision_frames():
                # Vision inference can be slower than audio streaming. Process only
                # the newest queued frame in a worker so mic audio is never held up.
                while True:
                    frame = await vision_queue.get()
                    metadata = await asyncio.to_thread(emotion_detector.process_jpeg, frame)
                    await browser.send_json({"type": "emotion", **metadata})

            async def browser_to_gemini():
                nonlocal last_gemini_video_at, model_turn_busy, current_language, last_user_activity_at, last_gesture_at, user_has_spoken
                camera_acknowledged = False
                while True:
                    message = await browser.receive()
                    if message.get("type") == "websocket.disconnect":
                        return
                    chunk = message.get("bytes")
                    if chunk:
                        usable = memoryview(chunk)[:len(chunk) - (len(chunk) % 2)].cast("h")
                        if usable:
                            rms = math.sqrt(sum(sample * sample for sample in usable) / len(usable))
                            if rms >= 320:
                                last_user_activity_at = asyncio.get_running_loop().time()
                                user_has_spoken = True
                                user_activity_event.set()
                        # Keep visual check-ins from interrupting the user. AudioWorklet
                        # sends little-endian PCM16 frames continuously, including silence.
                        # AudioWorklet sends mono PCM16, 16 kHz little endian.
                        await session.send_realtime_input(
                            audio=types.Blob(data=chunk, mime_type="audio/pcm;rate=16000")
                        )
                        continue
                    data = message.get("text")
                    if data:
                        try:
                            command = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        if command.get("type") == "text" and command.get("text", "").strip():
                            await review_user_text(command["text"].strip())
                            last_user_activity_at = asyncio.get_running_loop().time()
                            user_has_spoken = True
                            user_activity_event.set()
                            current_language = detect_reply_language(command["text"], current_language)
                            model_turn_busy = True
                            await session.send_client_content(
                                turns=[types.Content(role="user", parts=[types.Part(text=command["text"].strip())])],
                                turn_complete=True,
                            )
                        elif command.get("type") == "gesture_answer" and command.get("answer") in {"yes", "no"}:
                            now = asyncio.get_running_loop().time()
                            if not model_turn_busy and now - last_user_activity_at >= 1.0 and now - last_gesture_at >= 3.0:
                                answer = command["answer"]
                                last_gesture_at = now
                                last_user_activity_at = now
                                user_has_spoken = True
                                user_activity_event.set()
                                model_turn_busy = True
                                cue = (f"The user likely answered '{answer}' with repeated head movement over several camera frames after your yes/no question. This visual reading can be wrong. Continue naturally in the user's language ({current_language}); accept it as a likely answer, and briefly confirm only if the meaning is unclear or consequential. Do not mention this internal cue.")
                                await session.send_client_content(
                                    turns=[types.Content(role="user", parts=[types.Part(text=cue)])],
                                    turn_complete=True,
                                )
                                await browser.send_json({"type": "gesture_received", "answer": answer})
                        elif command.get("type") == "camera_frame" and command.get("image"):
                            try:
                                encoded = command["image"].split(",")[-1]
                                if len(encoded) > 1_500_000:
                                    raise ValueError("Camera frame is too large")
                                frame = base64.b64decode(encoded, validate=True)
                            except (ValueError, base64.binascii.Error):
                                await browser.send_json({"type": "camera_error", "message": "Invalid camera frame."})
                                continue
                            # Keep one newest frame for local vision; never await model
                            # inference here, because this loop also forwards mic audio.
                            if vision_queue.full():
                                try:
                                    vision_queue.get_nowait()
                                    vision_queue.task_done()
                                except asyncio.QueueEmpty:
                                    pass
                            vision_queue.put_nowait(frame)

                            # Gemini Live accepts up to one image frame per second;
                            # local OpenCV receives the faster browser stream above.
                            now = asyncio.get_running_loop().time()
                            if now - last_gemini_video_at >= 1.0:
                                try:
                                    await session.send_realtime_input(
                                        video=types.Blob(data=frame, mime_type="image/jpeg")
                                    )
                                    last_gemini_video_at = now
                                    if not camera_acknowledged:
                                        camera_acknowledged = True
                                        await browser.send_json({"type": "camera_sent"})
                                except Exception as exc:
                                    log.warning("Gemini camera frame could not be forwarded: %s", exc)
                                    await browser.send_json({"type": "camera_error", "message": str(exc)[:240]})
                                    continue

                                    # Video frames alone are passive in Live. During a
                                    # quiet pause, ask Gemini for a brief spoken observation.
                        elif command.get("type") == "audio_end":
                            await session.send_realtime_input(audio_stream_end=True)
                        elif command.get("type") == "close":
                            return

            async def gemini_to_browser():
                nonlocal model_turn_busy, current_language, last_user_activity_at, user_has_spoken, safety_transcript_buffer
                # google-genai's receive() iterator ends at turn_complete. Re-enter
                # it for every turn while keeping this Live session and mic stream open.
                while True:
                    async for response in session.receive():
                        content = getattr(response, "server_content", None)
                        if content:
                            if getattr(content, "interrupted", False):
                                await browser.send_json({"type": "interrupted"})
                            input_text = getattr(getattr(content, "input_transcription", None), "text", None)
                            if input_text:
                                await review_user_text(input_text, accumulate=True)
                                last_user_activity_at = asyncio.get_running_loop().time()
                                user_has_spoken = True
                                user_activity_event.set()
                                current_language = detect_reply_language(input_text, current_language)
                                model_turn_busy = True
                                await browser.send_json({"type": "transcript", "role": "user", "text": input_text})
                            output_text = getattr(getattr(content, "output_transcription", None), "text", None)
                            if output_text:
                                await browser.send_json({"type": "transcript", "role": "assistant", "text": output_text})
                            if getattr(content, "turn_complete", False):
                                model_turn_busy = False
                            turn = getattr(content, "model_turn", None)
                            for part in getattr(turn, "parts", []) if turn else []:
                                inline = getattr(part, "inline_data", None)
                                if inline and inline.data:
                                    model_turn_busy = True
                                    # Native output audio is raw PCM16, 24 kHz mono.
                                    await browser.send_bytes(inline.data)
                            if getattr(content, "turn_complete", False):
                                model_turn_busy = False
                                safety_transcript_buffer = ""
                                await browser.send_json({"type": "turn_complete"})
                        if getattr(response, "text", None):
                            # Some SDK/API responses expose text outside server_content.
                            await browser.send_json({"type": "transcript", "role": "assistant", "text": response.text})

            async def send_proactive_turn(kind: str):
                nonlocal model_turn_busy
                if model_turn_busy:
                    return False
                model_turn_busy = True
                try:
                    await session.send_client_content(
                        turns=[types.Content(role="user", parts=[types.Part(text=proactive_turn_prompt(kind, current_language))])],
                        turn_complete=True,
                    )
                    await browser.send_json({"type": "proactive_started", "kind": kind})
                    return True
                except Exception:
                    model_turn_busy = False
                    raise

            async def proactive_manager():
                nonlocal model_turn_busy
                # Give the user time to speak first; don't greet over an opening utterance.
                try:
                    await asyncio.wait_for(user_activity_event.wait(), timeout=1.5)
                except asyncio.TimeoutError:
                    if not user_has_spoken and not model_turn_busy:
                        await send_proactive_turn("opening")
                followup_sent = False
                while not followup_sent:
                    await asyncio.sleep(5)
                    quiet_for = asyncio.get_running_loop().time() - last_user_activity_at
                    if user_has_spoken and quiet_for >= 180 and not model_turn_busy:
                        followup_sent = await send_proactive_turn("followup")

            vision_worker = asyncio.create_task(process_vision_frames())
            inbound = asyncio.create_task(browser_to_gemini())
            outbound = asyncio.create_task(gemini_to_browser())
            workers = {inbound, outbound}
            if preferences["proactive_enabled"]:
                workers.add(asyncio.create_task(proactive_manager()))
            done, pending = await asyncio.wait(workers, return_when=asyncio.FIRST_COMPLETED)
            vision_worker.cancel()
            await asyncio.gather(vision_worker, return_exceptions=True)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            for task in done:
                error = task.exception()
                if error:
                    raise error
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        log.exception("Gemini Live session failed")
        try:
            await browser.send_json({"type": "error", "message": str(exc)[:500]})
        except Exception:
            pass
    finally:
        try:
            await client.aio.aclose()
        except Exception:
            pass
        try:
            await browser.close()
        except Exception:
            pass


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host=HOST, port=PORT, reload=False)
