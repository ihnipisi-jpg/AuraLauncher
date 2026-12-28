import base64
import datetime
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image

from i18n import get_ui_lang, tr
from ocr_translate import get_windows_system_proxies
from storage import DATA_DIR, ensure_dirs

AI_LOG_FILE = DATA_DIR / "ai.log"

GEMINI_MODELS: Dict[str, str] = {
    "gemini-3.5-flash-lite": "Gemini 3.5 Flash-Lite",
    "gemini-3.5-flash": "Gemini 3.5 Flash",
    "gemini-3.0-flash": "Gemini 3.0 Flash",
}


def get_gemini_models_localized() -> Dict[str, str]:
    return {
        "gemini-3.5-flash-lite": tr("ai.model.lite"),
        "gemini-3.5-flash": tr("ai.model.flash"),
        "gemini-3.0-flash": tr("ai.model.30flash"),
    }


def _default_system_prompt() -> str:
    if get_ui_lang() == "ru":
        return (
            "Ты полезный ИИ-помощник. Отвечай чётко, кратко и по делу на русском языке, "
            "если пользователь не попросил другой язык. Отвечай строго по сути вопроса или содержимому скриншота."
        )
    return (
        "You are a helpful AI assistant. Respond clearly, concisely, and directly in English "
        "unless the user asks for another language. Answer strictly based on the question or screenshot content."
    )


DEFAULT_SYSTEM_PROMPT = _default_system_prompt()


def _append_ai_log(line: str) -> None:
    try:
        ensure_dirs()
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with AI_LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(f"[{ts}] {line}\n")
    except Exception:
        pass


def _extract_error_message(body: str) -> str:
    try:
        data = json.loads(body)
        if isinstance(data, dict) and isinstance(data.get("error"), dict):
            msg = str(data["error"].get("message", "")).strip()
            if msg:
                return msg
    except Exception:
        pass
    return body.strip()[:240]


def _http_post_json(
    url: str,
    payload: dict,
    proxies: Dict[str, str],
    timeout: float = 25.0,
) -> Tuple[Optional[dict], Optional[int], str]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(proxies))
    raw_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=raw_body,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "AURA-Launcher/0.9.0",
        },
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            body = resp.read().decode("utf-8", errors="replace")
            return json.loads(body), int(status), ""
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        detail = _extract_error_message(err_body) or str(exc.reason)
        return None, int(exc.code), f"HTTP {exc.code}: {detail}"
    except Exception as exc:
        return None, None, f"{type(exc).__name__}: {exc}"


def _extract_gemini_text(data: dict) -> str:
    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return ""
    content = candidates[0].get("content") if isinstance(candidates[0], dict) else None
    if not isinstance(content, dict):
        return ""
    parts = content.get("parts")
    if not isinstance(parts, list):
        return ""
    chunks = [str(p.get("text", "")) for p in parts if isinstance(p, dict) and p.get("text")]
    return "".join(chunks).strip()


def ask_gemini(
    prompt: str,
    api_key: str,
    model: str = "gemini-3.5-flash-lite",
    image_path: Optional[str] = None,
    system_instruction: Optional[str] = None,
) -> Tuple[str, bool, str]:
    """Query Google Gemini API (text and/or PNG screenshot) using live Windows proxy with direct fallback.

    Returns (response_text, ok, diagnostic_error).
    """
    key = (api_key or "").strip()
    if not key:
        return "", False, tr("ai.err_no_key")

    if system_instruction is None:
        system_instruction = _default_system_prompt()

    model_id = (model or "gemini-3.5-flash-lite").strip()
    parts: List[dict] = []

    clean_prompt = (prompt or "").strip()
    if image_path and Path(image_path).exists():
        try:
            img_bytes = Path(image_path).read_bytes()
            b64 = base64.b64encode(img_bytes).decode("ascii")
            parts.append({"inlineData": {"mimeType": "image/png", "data": b64}})
        except Exception as exc:
            return "", False, tr("ai.err_read_img", exc=exc)
        if not clean_prompt:
            if get_ui_lang() == "ru":
                clean_prompt = (
                    "Проанализируй этот скриншот: объясни суть, переведи важный текст или подскажи решение, "
                    "если на изображении ошибка или интерфейс."
                )
            else:
                clean_prompt = (
                    "Analyze this screenshot: explain what is shown, translate important text, or suggest a fix "
                    "if there is an error or UI shown."
                )

    if not clean_prompt:
        return "", False, tr("ai.err_empty_prompt")

    parts.append({"text": clean_prompt})

    payload: dict = {
        "contents": [{"role": "user", "parts": parts}],
    }
    if system_instruction:
        payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}

    safe_url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model_id)}:generateContent"
    full_url = f"{safe_url}?key={urllib.parse.quote(key)}"

    sys_proxies = get_windows_system_proxies()
    proxy_modes: List[Tuple[str, Dict[str, str]]] = []
    if sys_proxies:
        proxy_modes.append((f"system_proxy({sys_proxies.get('https') or sys_proxies.get('http')})", sys_proxies))
    proxy_modes.append(("direct", {}))

    diag_lines: List[str] = []
    for mode_label, proxy_map in proxy_modes:
        data, http_code, err = _http_post_json(full_url, payload, proxies=proxy_map, timeout=25.0)
        if data is not None and not err:
            text = _extract_gemini_text(data)
            if text:
                _append_ai_log(f"OK | {model_id} | {mode_label} | HTTP={http_code} | img={bool(image_path)}")
                return text, True, ""
            err = tr("ai.err_empty_resp")

        _append_ai_log(f"FAIL | {model_id} | {mode_label} | URL={safe_url} | HTTP={http_code} | {err}")
        diag_lines.append(f"• {model_id} [{mode_label}]\n  {err}")

        if http_code in {400, 401, 403} and "location is not supported" not in err.lower():
            break

    return "", False, "\n".join(diag_lines[:3])


def _encode_image_fast(image_path: str, max_side: int = 720) -> Optional[Tuple[str, str]]:
    """Downscale screenshot in memory to JPEG for ultra-fast suggestion generation."""
    try:
        img = Image.open(image_path).convert("RGB")
        w, h = img.size
        if max(w, h) > max_side:
            scale = max_side / float(max(w, h))
            img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.BILINEAR)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=78)
        return "image/jpeg", base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return None


def generate_screenshot_questions(
    image_path: str,
    api_key: str,
    model: str = "gemini-3.5-flash-lite",
) -> List[str]:
    """Quickly generate 3-4 concrete Russian questions tailored to the cropped screenshot."""
    key = (api_key or "").strip()
    if not key or not image_path or not Path(image_path).exists():
        return []

    encoded = _encode_image_fast(image_path, max_side=720)
    if encoded is None:
        return []
    mime, b64 = encoded

    model_id = (model or "gemini-3.5-flash-lite").strip()
    if get_ui_lang() == "ru":
        prompt = (
            "Посмотри на этот скриншот и придумай ровно 4 очень коротких, конкретных вопроса (до 6 слов каждый) "
            "на русском языке, которые пользователь скорее всего захочет задать именно про это изображение. "
            "Верни ТОЛЬКО сами вопросы, каждый с новой строки, без нумерации, без маркеров и без пояснений."
        )
    else:
        prompt = (
            "Look at this screenshot and come up with exactly 4 very short, specific questions (up to 6 words each) "
            "in English that a user would most likely ask about this image. "
            "Return ONLY the questions themselves, one per line, with no numbering, bullets, or explanations."
        )
    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"inlineData": {"mimeType": mime, "data": b64}},
                    {"text": prompt},
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0.4,
            "maxOutputTokens": 120,
        },
    }

    full_url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{urllib.parse.quote(model_id)}:generateContent?key={urllib.parse.quote(key)}"
    )

    sys_proxies = get_windows_system_proxies()
    proxy_modes: List[Tuple[str, Dict[str, str]]] = []
    if sys_proxies:
        proxy_modes.append(("system_proxy", sys_proxies))
    proxy_modes.append(("direct", {}))

    for _mode, proxy_map in proxy_modes:
        data, http_code, err = _http_post_json(full_url, payload, proxies=proxy_map, timeout=10.0)
        if data is not None and not err:
            raw = _extract_gemini_text(data)
            questions: List[str] = []
            for line in raw.splitlines():
                clean = re.sub(r"^\s*(?:[-•*]+|\d+[.)])\s*", "", line).strip().strip('"\'«»')
                if len(clean) >= 4:
                    questions.append(clean)
            if questions:
                return questions[:4]
        if http_code in {400, 401, 403}:
            break
    return []
