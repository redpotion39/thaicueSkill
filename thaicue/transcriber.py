"""Dual ASR transcription (standalone faster-whisper/OpenAI + D:\\Vproject\\bdub bridge), cache, and script alignment."""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from thaicue.dictionary import ThaiDictionaryBundle
from thaicue.models import WordToken
from thaicue.parsers import extract_speaker
from thaicue.segmenter import (
    _project_tokens_onto_char_timeline,
    build_char_timeline,
    refine_word_timings,
    tokenize_thai_text,
)

DEFAULT_BDUB_DIR = Path(os.environ.get("THAICUE_BDUB_DIR", r"D:\Vproject\bdub"))
DEFAULT_OPENTHAI_DIR = Path(os.environ.get("THAICUE_OPENTHAI_DIR", r"D:\project26\openThocr"))


def _ensure_nvidia_cuda_dlls() -> None:
    """Register pip-installed nvidia-cublas-cu12 / nvidia-cudnn-cu12 DLL directories on Windows."""
    if sys.platform != "win32":
        return
    try:
        import site
        roots = [Path(p) for p in site.getsitepackages()]
        user_site = site.getusersitepackages()
        if user_site:
            roots.append(Path(user_site))
        for sp in roots:
            for sub in ("nvidia/cublas/bin", "nvidia/cudnn/bin"):
                dll_dir = sp / sub
                if dll_dir.is_dir():
                    if hasattr(os, "add_dll_directory"):
                        os.add_dll_directory(str(dll_dir))
                    if str(dll_dir) not in os.environ.get("PATH", ""):
                        os.environ["PATH"] = str(dll_dir) + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass


def _compute_media_fingerprint(media_path: Path, engine: str, model: str, language: str) -> str:
    stat = media_path.stat()
    h = hashlib.sha256()
    h.update(f"{stat.st_size}:{int(stat.st_mtime)}:{engine}:{model}:{language}".encode("utf-8"))
    with media_path.open("rb") as f:
        h.update(f.read(65536))
        if stat.st_size > 65536:
            f.seek(max(0, stat.st_size - 65536))
            h.update(f.read(65536))
    return h.hexdigest()[:24]


def transcribe_media(
    media_path: Path,
    engine: str = "auto",
    model: str = "auto",
    language: str = "th",
    cache_dir: Path | None = None,
    use_cache: bool = True,
    bdub_dir: Path = DEFAULT_BDUB_DIR,
) -> dict[str, Any]:
    """Transcribe audio/video with word-level timestamps using bdub, faster-whisper, or OpenAI."""
    resolved_engine = _resolve_engine(engine, bdub_dir)
    resolved_cache_dir = cache_dir or (media_path.parent / ".thaicue_cache")
    fingerprint = _compute_media_fingerprint(media_path, resolved_engine, model, language)
    cache_file = resolved_cache_dir / f"{media_path.stem}_{fingerprint}.transcript.json"

    if use_cache and cache_file.is_file():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    if resolved_engine == "openthai":
        result = _transcribe_via_openthai(media_path, model=model)
    elif resolved_engine == "bdub":
        _ensure_nvidia_cuda_dlls()
        result = _transcribe_via_bdub(media_path, model=model, language=language, bdub_dir=bdub_dir)
    elif resolved_engine == "openai":
        result = _transcribe_via_openai(media_path, language=language)
    else:
        _ensure_nvidia_cuda_dlls()
        result = _transcribe_via_faster_whisper(media_path, model=model, language=language)

    result["engine"] = resolved_engine
    result["source_file"] = str(media_path)

    if use_cache:
        resolved_cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    return result


def _resolve_engine(engine: str, bdub_dir: Path) -> str:
    if engine != "auto":
        return engine
    if (DEFAULT_OPENTHAI_DIR / "asr.py").is_file() and (
        DEFAULT_OPENTHAI_DIR / "OpenThai2.1-ASR-Edge-20261205" / "onnx" / "encoder.onnx"
    ).is_file():
        return "openthai"
    if (bdub_dir / "bdub" / "backends" / "whisper_backend.py").is_file():
        return "bdub"
    return "faster-whisper"


def _transcribe_via_openthai(media_path: Path, model: str = "auto") -> dict[str, Any]:
    if str(DEFAULT_OPENTHAI_DIR) not in sys.path:
        sys.path.insert(0, str(DEFAULT_OPENTHAI_DIR))
    from asr import OpenThaiASR

    head = "ctc" if model == "ctc" else "tdt"
    engine = OpenThaiASR(head=head, threads=8)
    res = engine.transcribe_file(media_path)
    return {
        "text": res["text"],
        "language": "th",
        "segments": res["segments"],
        "words": res["words"],
    }


def _transcribe_via_bdub(media_path: Path, model: str, language: str, bdub_dir: Path) -> dict[str, Any]:
    if str(bdub_dir) not in sys.path:
        sys.path.insert(0, str(bdub_dir))
    from bdub.backends.whisper_backend import WhisperASRBackend

    kwargs: dict[str, Any] = {}
    if model != "auto":
        kwargs["model_id"] = model
    backend = WhisperASRBackend(**kwargs)
    asr = backend.transcribe_bytes(media_path.read_bytes(), filename=media_path.name, language=language)
    return {
        "text": asr.text,
        "language": asr.language,
        "segments": asr.segments,
        "words": asr.word_timings,
    }


def _transcribe_via_faster_whisper(media_path: Path, model: str, language: str) -> dict[str, Any]:
    import numpy as np
    from faster_whisper import WhisperModel

    device = "cpu"
    compute_type = "int8"
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            device = "cuda"
            compute_type = "float16"
    except Exception:
        pass

    target_model = model if model != "auto" else (
        "Vinxscribe/biodatlab-whisper-th-large-v3-faster" if device == "cuda" else "small"
    )
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(media_path), "-ar", "16000", "-ac", "1", "-f", "f32le", "pipe:1"],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError(f"FFmpeg audio decode failed: {proc.stderr.decode(errors='ignore')}")
    audio_f32 = np.frombuffer(proc.stdout, dtype=np.float32).copy()

    def _run_model(dev: str, ctype: str) -> dict[str, Any]:
        extra_kw: dict[str, Any] = {}
        if dev == "cpu":
            extra_kw["cpu_threads"] = os.cpu_count() or 4
        try:
            wm = WhisperModel(target_model, device=dev, compute_type=ctype, local_files_only=True, **extra_kw)
        except Exception:
            wm = WhisperModel(target_model, device=dev, compute_type=ctype, **extra_kw)
        seg_iter, info = wm.transcribe(
            audio_f32,
            language=language or None,
            beam_size=1 if dev == "cpu" else 5,
            word_timestamps=True,
            vad_filter=True,
        )
        segments: list[dict[str, Any]] = []
        words: list[dict[str, Any]] = []
        texts: list[str] = []
        for seg in seg_iter:
            st = (seg.text or "").strip()
            if st:
                texts.append(st)
                segments.append({"text": st, "start": round(float(seg.start), 3), "end": round(float(seg.end), 3)})
            for w in getattr(seg, "words", None) or []:
                wt = (w.word or "").strip()
                if wt:
                    words.append({
                        "text": wt,
                        "start": round(float(w.start), 3),
                        "end": round(max(float(w.start) + 0.02, float(w.end)), 3),
                    })
        return {
            "text": " ".join(texts).strip(),
            "language": getattr(info, "language", language) or language,
            "segments": segments,
            "words": words,
        }

    try:
        return _run_model(device, compute_type)
    except RuntimeError as exc:
        if device == "cuda" and any(k in str(exc).lower() for k in ("cublas", "cudnn", "cuda", "dll")):
            return _run_model("cpu", "int8")
        raise


def _transcribe_via_openai(media_path: Path, language: str) -> dict[str, Any]:
    from openai import OpenAI

    client = OpenAI()
    with media_path.open("rb") as f:
        resp = client.audio.transcriptions.create(
            model="whisper-1",
            file=f,
            language=language or "th",
            response_format="verbose_json",
            timestamp_granularities=["word", "segment"],
        )
    raw = resp.model_dump() if hasattr(resp, "model_dump") else dict(resp)
    words = [
        {"text": str(w.get("word", "")).strip(), "start": round(float(w["start"]), 3), "end": round(float(w["end"]), 3)}
        for w in raw.get("words", [])
        if str(w.get("word", "")).strip()
    ]
    segments = [
        {"text": str(s.get("text", "")).strip(), "start": round(float(s["start"]), 3), "end": round(float(s["end"]), 3)}
        for s in raw.get("segments", [])
        if str(s.get("text", "")).strip()
    ]
    return {
        "text": raw.get("text", ""),
        "language": raw.get("language", language),
        "segments": segments,
        "words": words,
    }


def _clean_script_lines(script_text: str) -> list[tuple[str | None, str]]:
    """Extract spoken lines from plain scripts or VoiceStudio scripts (stripping metadata/SFX lines)."""
    cleaned: list[tuple[str | None, str]] = []
    current_speaker: str | None = None
    for raw in script_text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        # Skip VoiceStudio shot headers like "[Shot 01 | 10.0s | ...]" and SFX/ASMR notes
        if line.startswith("[Shot ") or line.upper().startswith(("SFX", "ASMR", "BGM", "NOTE")):
            continue
        spk, body = extract_speaker(line)
        if spk:
            current_speaker = spk
        # Replace "/" pause separators with spaces
        body = body.replace("/", " ").strip()
        if body:
            cleaned.append((current_speaker, body))
    return cleaned


def _split_into_phrases(words: list[WordToken], gap_sec: float = 0.45) -> list[list[WordToken]]:
    if not words:
        return []
    phrases: list[list[WordToken]] = []
    cur: list[WordToken] = [words[0]]
    for w in words[1:]:
        if (w.start - cur[-1].end) >= gap_sec:
            phrases.append(cur)
            cur = [w]
        else:
            cur.append(w)
    phrases.append(cur)
    return phrases


def _match_phrase_to_script(
    asr_text: str,
    script_clauses: list[tuple[str | None, str]],
    used_indices: set[int],
    min_ratio: float = 0.72,
    max_span: int = 3,
) -> tuple[list[int], str | None, str] | None:
    """Find a high-confidence contiguous span (1..max_span) of unused script clauses for a spoken phrase."""
    asr_norm = asr_text.replace(" ", "")
    if not asr_norm:
        return None

    best_score = 0.0
    best_match: tuple[list[int], str | None, str] | None = None
    n = len(script_clauses)

    for start in range(n):
        if start in used_indices:
            continue
        combined_parts: list[str] = []
        span_indices: list[int] = []
        spk = script_clauses[start][0]
        for end in range(start, min(n, start + max_span)):
            if end in used_indices:
                break
            combined_parts.append(script_clauses[end][1])
            span_indices.append(end)
            candidate = " ".join(combined_parts)
            c_norm = candidate.replace(" ", "")
            if not c_norm:
                continue
            len_ratio = len(c_norm) / max(1, len(asr_norm))
            if not (0.70 <= len_ratio <= 1.35):
                continue
            ratio = difflib.SequenceMatcher(None, asr_norm, c_norm, autojunk=False).ratio()
            if ratio > best_score:
                best_score = ratio
                best_match = (list(span_indices), spk, candidate)

    if best_match and best_score >= min_ratio:
        return best_match
    return None


def align_words_to_script(
    asr_words: list[WordToken],
    script_text: str,
    bundle: ThaiDictionaryBundle,
) -> list[WordToken]:
    """Phrase-bounded fuzzy script alignment that corrects STT typos and NEVER drops spoken audio."""
    if not asr_words or not script_text.strip():
        return refine_word_timings(asr_words, bundle)

    cleaned_lines = _clean_script_lines(script_text)
    # Build clause-level candidates (also splitting on spaces/clauses from "/" in VoiceStudio scripts)
    script_clauses: list[tuple[str | None, str]] = []
    for raw in script_text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[Shot ") or line.upper().startswith(("SFX", "ASMR", "BGM", "NOTE")):
            continue
        spk, body = extract_speaker(line)
        parts = [p.strip() for p in body.split("/") if p.strip()]
        for part in (parts or ([body] if body else [])):
            # Also split long single clauses on spaces so mid-sentence pauses still align accurately
            sub_parts = [s.strip() for s in part.split(" ") if s.strip()] if len(part) > 22 and " " in part else [part]
            for sp in sub_parts:
                script_clauses.append((spk, sp))

    if not script_clauses and not cleaned_lines:
        return refine_word_timings(asr_words, bundle)

    phrases = _split_into_phrases(asr_words, gap_sec=0.45)
    # If there is only 1 contiguous phrase (e.g. short clip / unit test), align directly to full script
    if len(phrases) == 1:
        src_text, src_spans = build_char_timeline(phrases[0])
        full_tokens: list[tuple[str, str | None]] = []
        for spk, body in cleaned_lines:
            for tok in tokenize_thai_text(body, bundle):
                full_tokens.append((tok, spk))
        if not full_tokens:
            return refine_word_timings(asr_words, bundle)
        aligned = _project_tokens_onto_char_timeline([t[0] for t in full_tokens], src_text, src_spans)
        for wt, (_, spk) in zip(aligned, full_tokens):
            if spk:
                wt.speaker = spk
        return aligned

    used_indices: set[int] = set()
    aligned_all: list[WordToken] = []

    for phrase in phrases:
        src_text, src_spans = build_char_timeline(phrase)
        if not src_text or not src_spans:
            continue
        match = _match_phrase_to_script(src_text, script_clauses, used_indices)
        if match is not None:
            matched_indices, spk, matched_clause = match
            toks = tokenize_thai_text(matched_clause, bundle)
            aligned_phrase = _project_tokens_onto_char_timeline(toks, src_text, src_spans, speaker=spk)
            # Zero-Drop Coverage Guard: reject partial script match if it leaves >0.50s of speech uncovered
            phrase_start, phrase_end = phrase[0].start, phrase[-1].end
            if (
                aligned_phrase
                and (aligned_phrase[0].start - phrase_start) < 0.50
                and (phrase_end - aligned_phrase[-1].end) < 0.50
            ):
                used_indices.update(matched_indices)
                aligned_all.extend(aligned_phrase)
                continue
        # Spoken audio not cleanly matched by script -> KEEP 100% of ASR-reconstructed Thai words!
        aligned_all.extend(refine_word_timings(phrase, bundle))

    return aligned_all
