import datetime
import json
import os
import re
import statistics
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import winreg
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image

from i18n import tr
from storage import DATA_DIR, ensure_dirs

TRANSLATE_LOG_FILE = DATA_DIR / "translate.log"

# Matches Unicode emoji sequences (flags, keycaps, ZWJ sequences, skin tones, variation selectors)
_EMOJI_BASE = (
    r"[\U0001F1E6-\U0001F1FF]{2}"
    r"|[0-9#*]\uFE0F?\u20E3"
    r"|[\U0001F000-\U0001FAFF\u2600-\u27BF\u2300-\u23FF\u2B00-\u2BFF]"
    r"(?:\uFE0F|\uFE0E|[\U0001F3FB-\U0001F3FF])?"
)
_EMOJI_RE = re.compile(rf"(?:{_EMOJI_BASE})(?:\u200D(?:{_EMOJI_BASE}))*")

# PowerShell WinRT script for local Windows 10/11 OCR with word bounding boxes for visual ordering
_PS_OCR_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}

function Extract-OcrLines($ocrResult) {
    $items = @()
    foreach ($line in $ocrResult.Lines) {
        $words = @($line.Words)
        if ($words.Count -eq 0) { continue }
        $minX = [double]::PositiveInfinity
        $minY = [double]::PositiveInfinity
        $maxX = [double]::NegativeInfinity
        $maxY = [double]::NegativeInfinity
        foreach ($w in $words) {
            $r = $w.BoundingRect
            if ($r.X -lt $minX) { $minX = $r.X }
            if ($r.Y -lt $minY) { $minY = $r.Y }
            if (($r.X + $r.Width) -gt $maxX) { $maxX = $r.X + $r.Width }
            if (($r.Y + $r.Height) -gt $maxY) { $maxY = $r.Y + $r.Height }
        }
        $items += [PSCustomObject]@{
            text = $line.Text
            x = [math]::Round($minX, 2)
            y = [math]::Round($minY, 2)
            w = [math]::Round($maxX - $minX, 2)
            h = [math]::Round($maxY - $minY, 2)
        }
    }
    return $items
}

$imgPath = $env:AURA_OCR_IMG
$targetLang = ($env:AURA_OCR_TARGET_LANG | Out-String).Trim().ToLower()
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($imgPath)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])

$engine = $null
$fallbackEngine = $null
if ($targetLang -eq 'en' -or $targetLang.StartsWith('en-')) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    try {
        $enLang = [Windows.Globalization.Language]::new('en-US')
        if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($enLang)) {
            $fallbackEngine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($enLang)
        }
    } catch {}
} else {
    try {
        $enLang = [Windows.Globalization.Language]::new('en-US')
        if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($enLang)) {
            $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($enLang)
        }
    } catch {}
    $fallbackEngine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
}
if ($null -eq $engine) {
    $engine = $fallbackEngine
    $fallbackEngine = $null
}

$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$items = @(Extract-OcrLines $result)

if ($items.Count -eq 0 -and $null -ne $fallbackEngine) {
    $result2 = Await ($fallbackEngine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    $items = @(Extract-OcrLines $result2)
}

ConvertTo-Json -InputObject @($items) -Compress -Depth 4
"""


def _append_log(line: str) -> None:
    try:
        ensure_dirs()
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with TRANSLATE_LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(f"[{ts}] {line}\n")
    except Exception:
        pass


def get_windows_system_proxies() -> Dict[str, str]:
    """Read live Windows system proxy directly from Registry (ignoring stale inherited env vars)."""
    try:
        reg_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_READ) as key:
            enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
            if not enabled:
                return {}
            server, _ = winreg.QueryValueEx(key, "ProxyServer")
            server = str(server).strip()
            if not server:
                return {}
            # ProxyServer can be "127.0.0.1:10809" or "http=127.0.0.1:8080;https=127.0.0.1:8080"
            if "=" in server:
                proxies: Dict[str, str] = {}
                for part in server.split(";"):
                    if "=" in part:
                        k, v = part.split("=", 1)
                        k = k.strip().lower()
                        v = v.strip()
                        if k in {"http", "https"} and v:
                            proxies[k] = v if "://" in v else f"http://{v}"
                return proxies
            url = server if "://" in server else f"http://{server}"
            return {"http": url, "https": url}
    except Exception:
        return {}


def _sanitize_url(url: str) -> str:
    """Return URL without sensitive query params (like API keys or long text)."""
    parsed = urllib.parse.urlsplit(url)
    qs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    safe_qs = [
        (k, v)
        for k, v in qs
        if k.lower() not in {"key", "api_key", "apikey", "token", "auth", "q"}
    ]
    query_str = urllib.parse.urlencode(safe_qs)
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, query_str, ""))


def _http_get_json(url: str, proxies: Dict[str, str], timeout: float = 12.0) -> Tuple[Optional[dict | list], Optional[int], str]:
    """Perform HTTP GET with explicit proxy map. Returns (json_data, http_code, error_text)."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(proxies))
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json, text/plain, */*",
        },
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            body = resp.read().decode("utf-8", errors="replace")
            return json.loads(body), int(status), ""
    except urllib.error.HTTPError as exc:
        return None, int(exc.code), f"HTTPError {exc.code}: {exc.reason}"
    except Exception as exc:
        return None, None, f"{type(exc).__name__}: {exc}"


def _prepare_image_for_ocr(image_path: str) -> str:
    """Upscale small screenshots 2x with LANCZOS so Windows OCR reads small UI/game text accurately."""
    img = Image.open(image_path).convert("RGB")
    w, h = img.size
    if w < 1000 and h < 600:
        img = img.resize((w * 2, h * 2), Image.Resampling.LANCZOS)
    tmp = Path(tempfile.gettempdir()) / "aura_ocr_prep.png"
    img.save(str(tmp), "PNG")
    return str(tmp)


def _order_ocr_lines(raw_output: str) -> str:
    """Reconstruct strict top-to-bottom, left-to-right visual reading order from OCR JSON."""
    raw = raw_output.strip()
    if not raw:
        return ""
    try:
        parsed = json.loads(raw)
    except Exception:
        return raw

    if isinstance(parsed, dict):
        items = [parsed]
    elif isinstance(parsed, list):
        items = parsed
    else:
        return raw

    valid = []
    for it in items:
        if not isinstance(it, dict):
            continue
        text = str(it.get("text", "")).strip()
        if not text:
            continue
        x = float(it.get("x", 0.0))
        y = float(it.get("y", 0.0))
        w = max(0.0, float(it.get("w", 0.0)))
        h = max(1.0, float(it.get("h", 1.0)))
        valid.append({"text": text, "x": x, "y": y, "w": w, "h": h, "cy": y + h / 2.0, "bottom": y + h})

    if not valid:
        return ""

    # Sort roughly top-to-bottom, then left-to-right before row clustering
    valid.sort(key=lambda item: (item["y"], item["x"]))

    rows: List[List[dict]] = []
    row_cys: List[float] = []
    row_hs: List[float] = []
    for item in valid:
        placed = False
        for idx, (ry, rh) in enumerate(zip(row_cys, row_hs)):
            tol = max(item["h"], rh) * 0.45
            if abs(item["cy"] - ry) <= tol:
                rows[idx].append(item)
                n = len(rows[idx])
                row_cys[idx] = sum(x["cy"] for x in rows[idx]) / n
                row_hs[idx] = sum(x["h"] for x in rows[idx]) / n
                placed = True
                break
        if not placed:
            rows.append([item])
            row_cys.append(item["cy"])
            row_hs.append(item["h"])

    # Compute row bounds and sort rows strictly top-to-bottom
    row_records = []
    for r in rows:
        r.sort(key=lambda item: item["x"])
        top = min(item["y"] for item in r)
        bottom = max(item["bottom"] for item in r)
        height = max(1.0, bottom - top)
        row_text = " ".join(item["text"] for item in r).strip()
        row_records.append((top, bottom, height, row_text))

    row_records.sort(key=lambda rec: rec[0])

    median_h = statistics.median(rec[2] for rec in row_records) if row_records else 12.0
    out_lines: List[str] = []
    prev_bottom: Optional[float] = None
    for top, bottom, _height, row_text in row_records:
        if prev_bottom is not None and (top - prev_bottom) > median_h * 1.15:
            out_lines.append("")
        out_lines.append(row_text)
        prev_bottom = bottom

    return "\n".join(out_lines).strip()


def recognize_text_windows_ocr(image_path: str, target_lang: str = "en") -> str:
    """Run local Windows 10/11 OCR on the given image file preserving visual reading order."""
    prep_path = _prepare_image_for_ocr(image_path)
    try:
        env = dict(os.environ)
        env["AURA_OCR_IMG"] = prep_path
        env["AURA_OCR_TARGET_LANG"] = (target_lang or "en").strip()
        res = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", _PS_OCR_SCRIPT],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return _order_ocr_lines(res.stdout)
    finally:
        Path(prep_path).unlink(missing_ok=True)


def _protect_emojis(text: str) -> Tuple[str, List[str]]:
    """Replace Unicode emoji sequences with stable placeholders so translators don't drop/corrupt them."""
    emojis: List[str] = []

    def _repl(match: re.Match) -> str:
        idx = len(emojis)
        emojis.append(match.group(0))
        return f"[[EM{idx}]]"

    return _EMOJI_RE.sub(_repl, text), emojis


def _restore_emojis(text: str, emojis: List[str]) -> str:
    """Restore previously protected emoji placeholders (tolerant to translator whitespace changes)."""
    if not emojis:
        return text
    out = text
    for idx, emo in enumerate(emojis):
        pattern = re.compile(rf"\[\[\s*EM\s*{idx}\s*\]\]", re.IGNORECASE)
        out = pattern.sub(lambda _m, e=emo: e, out)
    return out


def _align_lines_to_template(original_lines: List[str], translated_text: str) -> Optional[str]:
    """Re-apply exact blank-line structure from original when non-empty line counts match."""
    orig_non_empty = [ln for ln in original_lines if ln.strip()]
    trans_non_empty = [ln.strip() for ln in translated_text.replace("\r\n", "\n").replace("\r", "\n").split("\n") if ln.strip()]
    if len(trans_non_empty) != len(orig_non_empty):
        return None
    rebuilt: List[str] = []
    t_idx = 0
    for ln in original_lines:
        if ln.strip():
            rebuilt.append(trans_non_empty[t_idx])
            t_idx += 1
        else:
            rebuilt.append("")
    return "\n".join(rebuilt).strip()


def _parse_google_response(data) -> str:
    if isinstance(data, dict) and "sentences" in data:
        chunks = [s.get("trans", "") for s in data["sentences"] if isinstance(s, dict)]
        return "".join(chunks).strip()
    if isinstance(data, list) and data and isinstance(data[0], list):
        chunks = [part[0] for part in data[0] if isinstance(part, list) and part and part[0]]
        return "".join(chunks).strip()
    return ""


def _parse_mymemory_response(data) -> str:
    if isinstance(data, dict):
        return (data.get("responseData") or {}).get("translatedText", "").strip()
    return ""


def _call_provider(
    prov_name: str,
    text_chunk: str,
    proxy_map: Dict[str, str],
    timeout: float = 12.0,
    target_lang: str = "ru",
) -> Tuple[str, str, Optional[int], str]:
    """Call a single translation provider. Returns (translated, safe_url, http_code, err)."""
    q_enc = urllib.parse.quote(text_chunk)
    tl = urllib.parse.quote(target_lang or "ru")
    if prov_name == "google_dict":
        url = f"https://translate.googleapis.com/translate_a/single?client=dict-chrome-ex&sl=auto&tl={tl}&dt=t&q={q_enc}"
        parser = _parse_google_response
    elif prov_name == "google_gtx":
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl={tl}&dt=t&q={q_enc}"
        parser = _parse_google_response
    else:
        url = f"https://api.mymemory.translated.net/get?q={q_enc}&langpair=Autodetect|{tl}"
        parser = _parse_mymemory_response

    safe_url = _sanitize_url(url)
    data, http_code, err = _http_get_json(url, proxies=proxy_map, timeout=timeout)
    if data is not None and not err:
        translated = parser(data)
        if translated:
            return translated, safe_url, http_code, ""
        err = tr("tr.empty_response")
    return "", safe_url, http_code, err


def _chunk_lines_for_limit(lines: List[str], max_chars: int = 420) -> List[str]:
    """Group non-empty lines into chunks within max_chars for providers with length limits (MyMemory)."""
    chunks: List[str] = []
    current: List[str] = []
    cur_len = 0
    for ln in lines:
        add_len = len(ln) + (1 if current else 0)
        if current and cur_len + add_len > max_chars:
            chunks.append("\n".join(current))
            current = [ln]
            cur_len = len(ln)
        else:
            current.append(ln)
            cur_len += add_len
    if current:
        chunks.append("\n".join(current))
    return chunks


def translate_to_russian(text: str, target_lang: str = "en") -> Tuple[str, bool, str]:
    """Translate text from any language (auto-detected) to target_lang preserving emoji and line order.

    Returns (translated_text, ok, diagnostic_details).
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return "", False, tr("tr.empty_text")

    # Protect Unicode emojis before sending text to external translation APIs
    protected, emojis = _protect_emojis(normalized)
    text_without_placeholders = re.sub(r"\[\[EM\d+\]\]", "", protected)
    if not any(ch.isalnum() for ch in text_without_placeholders):
        return normalized, True, ""

    orig_lines = normalized.split("\n")
    protected_lines = protected.split("\n")
    protected_non_empty = [ln for ln in protected_lines if ln.strip()]

    sys_proxies = get_windows_system_proxies()
    proxy_modes: List[Tuple[str, Dict[str, str]]] = []
    if sys_proxies:
        proxy_modes.append((f"system_proxy({sys_proxies.get('https') or sys_proxies.get('http')})", sys_proxies))
    proxy_modes.append(("direct", {}))

    provider_names = ["google_dict", "google_gtx", "mymemory"]
    diag_lines: List[str] = []

    for mode_label, proxy_map in proxy_modes:
        for prov_name in provider_names:
            if prov_name == "mymemory" and len(protected) > 420:
                chunks = _chunk_lines_for_limit(protected_non_empty, max_chars=420)
                chunk_results: List[str] = []
                failed = False
                last_safe_url = ""
                last_http: Optional[int] = None
                last_err = ""
                for ch in chunks:
                    part, safe_url, http_code, err = _call_provider(prov_name, ch, proxy_map, timeout=12.0, target_lang=target_lang)
                    last_safe_url, last_http, last_err = safe_url, http_code, err
                    if not part or err:
                        failed = True
                        break
                    chunk_results.append(part)
                if not failed:
                    translated_raw = "\n".join(chunk_results)
                    restored = _restore_emojis(translated_raw, emojis)
                    aligned = _align_lines_to_template(orig_lines, restored) or restored
                    _append_log(f"OK | {prov_name} | {mode_label} | HTTP={last_http} | URL={last_safe_url}")
                    return aligned, True, ""
                safe_url, http_code, err = last_safe_url, last_http, last_err
            else:
                translated_raw, safe_url, http_code, err = _call_provider(prov_name, protected, proxy_map, timeout=12.0, target_lang=target_lang)
                if translated_raw and not err:
                    restored = _restore_emojis(translated_raw, emojis)
                    aligned = _align_lines_to_template(orig_lines, restored)
                    if aligned is not None:
                        _append_log(f"OK | {prov_name} | {mode_label} | HTTP={http_code} | URL={safe_url}")
                        return aligned, True, ""

                    # Provider merged/reordered line breaks: retry line-by-line to keep exact visual order
                    if 1 < len(protected_non_empty) <= 25:
                        per_line_out: List[str] = []
                        per_line_ok = True
                        for ln in protected_non_empty:
                            ln_no_ph = re.sub(r"\[\[EM\d+\]\]", "", ln)
                            if not any(ch.isalnum() for ch in ln_no_ph):
                                per_line_out.append(_restore_emojis(ln, emojis))
                                continue
                            ln_tr, _u, _h, ln_err = _call_provider(prov_name, ln, proxy_map, timeout=8.0, target_lang=target_lang)
                            if not ln_tr or ln_err:
                                per_line_ok = False
                                break
                            per_line_out.append(_restore_emojis(ln_tr.replace("\n", " ").strip(), emojis))
                        if per_line_ok:
                            aligned_lines = _align_lines_to_template(orig_lines, "\n".join(per_line_out))
                            if aligned_lines is not None:
                                _append_log(f"OK(lines) | {prov_name} | {mode_label} | HTTP={http_code} | URL={safe_url}")
                                return aligned_lines, True, ""

                    _append_log(f"OK | {prov_name} | {mode_label} | HTTP={http_code} | URL={safe_url}")
                    return restored, True, ""

            line = f"FAIL | {prov_name} | {mode_label} | URL={safe_url} | HTTP={http_code} | {err}"
            _append_log(line)
            diag_lines.append(
                f"• {prov_name} [{mode_label}]\n  URL: {safe_url}\n  HTTP: {http_code} | {err}"
            )

    diag_summary = "\n".join(diag_lines[:4]) + "\n\n" + tr("tr.log_prefix", path=TRANSLATE_LOG_FILE)
    return normalized, False, diag_summary


translate_text = translate_to_russian
