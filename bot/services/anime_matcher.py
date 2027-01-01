"""Filename/caption parser and normalized anime-to-channel matcher."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Optional

from bot.database.models import normalize_anime_name, normalize_quality

# Video extensions stripped before parsing title.
_EXT_RE = re.compile(r"\.(mkv|mp4|avi|mov|webm|m4v|ts|flv)$", re.IGNORECASE)
# Release group or tag blocks like [SubsPlease], [E2273F41], (@Channel).
_HASH_TAG_RE = re.compile(r"\[[0-9A-Fa-f]{6,10}\]")
_HANDLE_RE = re.compile(r"@[A-Za-z0-9_]+")
_SEASON_EP_COMBO_RE = re.compile(r"\bS[\s\-_]?(\d{1,2})[\s\-_.]?E(?:P)?[\s\-_]?(\d{1,4})\b", re.IGNORECASE)
_SEASON_RE = re.compile(r"(?:\[\s*|(?<!\w))S(?:EASON)?[\s\-_]?(\d{1,2})(?!\w)", re.IGNORECASE)
_EPISODE_RE = re.compile(r"(?:\[\s*|(?<!\w))E(?:P(?:ISODE)?)?[\s\-_]?(\d{1,4})(?!\w)", re.IGNORECASE)
_TRAIL_EP_RE = re.compile(r"(?:[\s\-–—]+)(\d{1,4})(?=\s*(?:[\[(]|$))")
_QUALITY_RE = re.compile(r"(?<!\d)(2160p|1440p|1080p|720p|480p|360p|4k|uhd|fhd)(?!\d)", re.IGNORECASE)

_AUDIO_TAGS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bdual[\s\-_]?audio\b", re.IGNORECASE), "Dual Audio"),
    (re.compile(r"\bmulti[\s\-_]?audio\b", re.IGNORECASE), "Multi Audio"),
    (re.compile(r"\bhindi\b.*\beng(?:lish)?\s*sub", re.IGNORECASE), "Hindi [Eng Sub]"),
    (re.compile(r"\bhindi\b", re.IGNORECASE), "Hindi"),
    (re.compile(r"\b(?:eng(?:lish)?\s*)?sub(?:bed|s)?\b", re.IGNORECASE), "Subbed"),
    (re.compile(r"\bdub(?:bed|s)?\b", re.IGNORECASE), "Dubbed"),
    (re.compile(r"\braw\b", re.IGNORECASE), "RAW"),
    (re.compile(r"\bjap(?:anese)?\b", re.IGNORECASE), "Japanese"),
    (re.compile(r"\benglish\b", re.IGNORECASE), "English"),
    (re.compile(r"\btamil\b", re.IGNORECASE), "Tamil"),
    (re.compile(r"\btelugu\b", re.IGNORECASE), "Telugu"),
)

# Noise tokens removed when isolating the anime title.
_NOISE_PATTERNS = (
    re.compile(r"\[[^\]]*\]"),
    re.compile(r"\([^)]*\)"),
    re.compile(r"\b(?:x264|x265|hevc|h\.?264|h\.?265|10bit|8bit|aac|flac|opus|web[\s\-]?dl|webrip|bluray|bdrip|dvdrip|hdrip|remux)\b", re.IGNORECASE),
)

_LEADING_ARTICLES = ("the ", "a ", "an ")


@dataclass(frozen=True, slots=True)
class ParsedMediaInfo:
    anime_name: str
    season: int
    episode: int
    quality: str
    audio: str
    raw_text: str


@dataclass(frozen=True, slots=True)
class MatchResult:
    channel_doc: dict[str, Any]
    matched_alias: str
    score: float
    method: str  # "exact" | "alias" | "contained" | "token_overlap"


def _fold_unicode(text: str) -> str:
    """Convert mathematical bold/italic/small-caps Unicode letters back to ASCII."""
    return unicodedata.normalize("NFKC", text or "")


def _strip_article(norm: str) -> str:
    for art in _LEADING_ARTICLES:
        if norm.startswith(art) and len(norm) > len(art) + 2:
            return norm[len(art) :].strip()
    return norm


def _extract_audio(text: str) -> str:
    folded = _fold_unicode(text)
    for pattern, label in _AUDIO_TAGS:
        if pattern.search(folded):
            return label
    return "Subbed"


def _extract_quality(text: str) -> str:
    folded = _fold_unicode(text)
    m = _QUALITY_RE.search(folded)
    if m:
        return normalize_quality(m.group(1))
    return "720p"


def _extract_season_episode(text: str) -> tuple[int, int]:
    folded = _fold_unicode(text)
    season = 1
    episode = 1

    combo = _SEASON_EP_COMBO_RE.search(folded)
    if combo:
        return max(1, int(combo.group(1))), max(0, int(combo.group(2)))

    s_match = _SEASON_RE.search(folded)
    if s_match:
        season = max(1, int(s_match.group(1)))

    ep_match = _EPISODE_RE.search(folded)
    if ep_match:
        episode = max(0, int(ep_match.group(1)))
        return season, episode

    # Fallback: "Detective Conan - 1224 (1080p)"
    stripped = _QUALITY_RE.sub("", _HASH_TAG_RE.sub("", folded))
    stripped = _EXT_RE.sub("", stripped)
    trail = _TRAIL_EP_RE.findall(stripped)
    if trail:
        try:
            candidate = int(trail[-1])
            if 0 <= candidate <= 5000:
                episode = candidate
        except ValueError:
            pass
    return season, episode


def _clean_title(text: str) -> str:
    cleaned = _fold_unicode(text)
    cleaned = _EXT_RE.sub("", cleaned)
    cleaned = _HANDLE_RE.sub("", cleaned)
    cleaned = _HASH_TAG_RE.sub("", cleaned)
    cleaned = _SEASON_EP_COMBO_RE.sub(" ", cleaned)
    cleaned = _SEASON_RE.sub(" ", cleaned)
    cleaned = _EPISODE_RE.sub(" ", cleaned)
    cleaned = _QUALITY_RE.sub(" ", cleaned)
    for pat in _NOISE_PATTERNS:
        cleaned = pat.sub(" ", cleaned)
    # Remove trailing episode numbers like "Detective Conan - 1224".
    cleaned = re.sub(r"[\s\-–—]+\d{1,4}\s*$", "", cleaned)
    # Remove audio words left outside brackets.
    for pat, _ in _AUDIO_TAGS:
        cleaned = pat.sub(" ", cleaned)
    cleaned = re.sub(r"[_\-]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -–—:;|.,")
    return cleaned


def parse_media_metadata(filename: str, caption: str = "") -> ParsedMediaInfo:
    """Extract anime name, season, episode, quality, and audio from filename/caption."""
    # Prefer filename for technical tags; combine with caption for missing info.
    combined = f"{filename or ''} {caption or ''}".strip()
    source_for_se = filename if filename else caption
    season, episode = _extract_season_episode(source_for_se)
    if season == 1 and episode == 1 and caption:
        c_season, c_ep = _extract_season_episode(caption)
        if c_season != 1 or c_ep != 1:
            season, episode = c_season, c_ep

    quality = _extract_quality(filename or "")
    if quality == "720p" and caption and not _QUALITY_RE.search(_fold_unicode(filename or "")):
        quality = _extract_quality(caption)

    audio = _extract_audio(combined)

    # Extract title from filename first, fallback to first meaningful line of caption.
    title = _clean_title(filename or "")
    if not title and caption:
        first_line = caption.splitlines()[0]
        title = _clean_title(first_line)
    if not title:
        title = "Unknown Anime"

    return ParsedMediaInfo(
        anime_name=title,
        season=season,
        episode=episode,
        quality=quality,
        audio=audio,
        raw_text=combined,
    )


def _token_jaccard(a: str, b: str) -> float:
    ta = {t for t in a.split() if len(t) > 1 or t.isdigit()}
    tb = {t for t in b.split() if len(t) > 1 or t.isdigit()}
    if not ta or not tb:
        return 0.0
    inter = ta & tb
    union = ta | tb
    return len(inter) / len(union)


def match_anime_channel(
    *,
    parsed_title: str,
    filename: str,
    caption: str,
    channels: list[dict[str, Any]],
    aliases: Optional[list[dict[str, Any]]] = None,
    min_confidence: float = 0.80,
) -> Optional[MatchResult]:
    """Find a reliable anime-channel mapping using normalized exact, alias, and contained matching.

    Returns None when no match meets `min_confidence` or if two different channels tie.
    """
    enabled_channels = [c for c in channels if c.get("enabled", True)]
    if not enabled_channels:
        return None

    by_channel_id: dict[int, dict[str, Any]] = {int(c["channel_id"]): c for c in enabled_channels}

    # Build lookup entries: (normalized_term, display_term, channel_doc, method)
    entries: list[tuple[str, str, dict[str, Any], str]] = []
    for ch in enabled_channels:
        primary = ch.get("anime_name", "")
        norm_p = normalize_anime_name(primary)
        if norm_p:
            entries.append((norm_p, primary, ch, "exact"))
        for alias in ch.get("aliases") or []:
            norm_a = normalize_anime_name(alias)
            if norm_a and norm_a != norm_p:
                entries.append((norm_a, alias, ch, "alias"))

    if aliases:
        for al in aliases:
            cid = int(al.get("channel_id", 0))
            if cid not in by_channel_id:
                continue
            term = al.get("alias", "")
            norm_t = normalize_anime_name(term)
            if norm_t:
                entries.append((norm_t, term, by_channel_id[cid], "alias"))

    norm_title = normalize_anime_name(_fold_unicode(parsed_title))
    norm_title_no_art = _strip_article(norm_title)
    norm_filename = normalize_anime_name(_fold_unicode(filename))
    norm_caption = normalize_anime_name(_fold_unicode(caption))
    full_haystack = f" {norm_filename} {norm_caption} "

    # 1. Exact or article-insensitive match on parsed title.
    exact_matches: dict[int, MatchResult] = {}
    for norm_term, display, ch, method in entries:
        cid = int(ch["channel_id"])
        norm_term_no_art = _strip_article(norm_term)
        if norm_title and (norm_title == norm_term or norm_title_no_art == norm_term_no_art):
            score = 1.0 if method == "exact" else 0.99
            if cid not in exact_matches or score > exact_matches[cid].score:
                exact_matches[cid] = MatchResult(ch, display, score, method)

    if len(exact_matches) == 1:
        return next(iter(exact_matches.values()))
    if len(exact_matches) > 1:
        # Ambiguous exact collision across distinct channels — refuse to guess.
        return None

    # 2. Word-boundary contained match against filename/caption (longest term wins).
    contained_candidates: dict[int, MatchResult] = {}
    for norm_term, display, ch, method in entries:
        if len(norm_term) < 3:
            continue
        padded_term = f" {norm_term} "
        if padded_term in full_haystack:
            cid = int(ch["channel_id"])
            # Score prefers longer, more specific anime names.
            length_bonus = min(len(norm_term) / 40.0, 0.08)
            score = 0.88 + length_bonus
            prev = contained_candidates.get(cid)
            if prev is None or len(norm_term) > len(normalize_anime_name(prev.matched_alias)):
                contained_candidates[cid] = MatchResult(ch, display, score, "contained")

    if contained_candidates:
        ranked = sorted(
            contained_candidates.values(),
            key=lambda r: (len(normalize_anime_name(r.matched_alias)), r.score),
            reverse=True,
        )
        # Ensure unambiguous top match.
        if len(ranked) == 1:
            return ranked[0]
        top_len = len(normalize_anime_name(ranked[0].matched_alias))
        second_len = len(normalize_anime_name(ranked[1].matched_alias))
        if top_len > second_len:
            return ranked[0]
        return None

    # 3. High-confidence token Jaccard overlap against parsed title.
    scored: dict[int, MatchResult] = {}
    for norm_term, display, ch, _ in entries:
        if not norm_title:
            continue
        s1 = _token_jaccard(norm_title, norm_term)
        s2 = _token_jaccard(norm_title_no_art, _strip_article(norm_term))
        score = max(s1, s2)
        if score >= min_confidence:
            cid = int(ch["channel_id"])
            prev = scored.get(cid)
            if prev is None or score > prev.score:
                scored[cid] = MatchResult(ch, display, score, "token_overlap")

    if not scored:
        return None
    ranked = sorted(scored.values(), key=lambda r: r.score, reverse=True)
    if len(ranked) > 1 and abs(ranked[0].score - ranked[1].score) < 0.05:
        return None
    return ranked[0]
