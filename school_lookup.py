from __future__ import annotations

import math
import re
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote_plus

import requests
from bs4 import BeautifulSoup

USER_AGENT = "Mozilla/5.0 (compatible; MedSchoolScoringApp/1.0; +https://streamlit.io)"
TIMEOUT = 20

USNEWS_GLOBAL_URL = "https://www.usnews.com/education/best-global-universities/rankings"
USNEWS_CLINICAL_URL = "https://www.usnews.com/education/best-global-universities/clinical-medicine"
QS_MEDICINE_URL = "https://www.topuniversities.com/university-subject-rankings/medicine"
THE_MEDICAL_URL = "https://www.timeshighereducation.com/world-university-rankings/2026/subject-ranking/clinical-pre-clinical-health"
PUBMED_ESEARCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"

MAX_RANKS = {
    "usnews_global": 2250,
    "usnews_clinical": 1001,
    "qs_medicine": 847,
    "the_medical": 1230,
}

MEDICAL_FACULTY_PATTERNS = [
    r"\bfaculty of medicine\b",
    r"\bschool of medicine\b",
    r"\bcollege of medicine\b",
    r"\bmedical school\b",
    r"\bfaculty of medical sciences\b",
    r"\bcollege of medicine and health sciences\b",
    r"\binstitute of medicine\b",
]

ALIAS_REPLACEMENTS = {
    "ucsf": "university of california san francisco",
    "ucla": "university of california los angeles",
    "ucsd": "university of california san diego",
    "nus": "national university of singapore",
    "hku": "university of hong kong",
}


def normalize_name(name: str) -> str:
    text = (name or "").strip().lower()
    for a, b in ALIAS_REPLACEMENTS.items():
        text = re.sub(rf"\b{re.escape(a)}\b", b, text)
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def parent_university_candidates(school_name: str) -> List[str]:
    norm = normalize_name(school_name)
    candidates = [school_name.strip()]
    stripped = norm
    for pattern in MEDICAL_FACULTY_PATTERNS:
        stripped = re.sub(pattern, "", stripped).strip(" ,-")
    if stripped and stripped != norm:
        pretty = " ".join(word.capitalize() for word in stripped.split())
        candidates.append(pretty)
    return unique_preserve_order(candidates)


def unique_preserve_order(items: List[str]) -> List[str]:
    seen = set()
    out = []
    for item in items:
        key = normalize_name(item)
        if key and key not in seen:
            out.append(item)
            seen.add(key)
    return out


def sequence_score(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize_name(a), normalize_name(b)).ratio()


def fetch_text(url: str) -> Tuple[Optional[str], Optional[str]]:
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
        r.raise_for_status()
        return r.text, None
    except Exception as e:
        return None, str(e)


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text)
    return text


def parse_rank_from_page(page_text: str, aliases: List[str], system_key: str) -> Tuple[Optional[int], str, float]:
    best_rank = None
    best_alias = ""
    best_quality = 0.0
    cleaned = html_to_text(page_text)

    for alias in aliases:
        alias_patterns = [alias, normalize_name(alias)]
        for pat_alias in alias_patterns:
            escaped = re.escape(pat_alias)
            # Patterns intended to be forgiving across ranking pages.
            patterns = [
                rf"Rank\s*=*\s*(\d{{1,4}})\s+[^\n]{{0,120}}?{escaped}",
                rf"#\s*(\d{{1,4}})\s+[^\n]{{0,120}}?{escaped}",
                rf"(?:^| )=?(\d{{1,4}})\s+{escaped}(?: |,|\))",
            ]
            for pattern in patterns:
                match = re.search(pattern, cleaned, flags=re.IGNORECASE)
                if match:
                    try:
                        rank = int(match.group(1).replace("=", ""))
                    except Exception:
                        continue
                    quality = 1.0 if normalize_name(alias) == normalize_name(alias) else 0.9
                    if best_rank is None or rank < best_rank:
                        best_rank = rank
                        best_alias = alias
                        best_quality = quality

    # fallback: line scanning with token proximity
    if best_rank is None:
        for alias in aliases:
            norm_alias = normalize_name(alias)
            if norm_alias in cleaned.lower():
                idx = cleaned.lower().find(norm_alias)
                window = cleaned[max(0, idx - 80): idx + len(norm_alias) + 20]
                line_match = re.search(r"(?:rank\s*=*\s*|#|\b)(\d{1,4})\b", window, flags=re.IGNORECASE)
                if line_match:
                    best_rank = int(line_match.group(1))
                    best_alias = alias
                    best_quality = 0.75
                    break

    return best_rank, best_alias, best_quality


def rank_to_score(rank: Optional[int], max_rank: int) -> Optional[float]:
    if rank is None:
        return None
    if rank < 1:
        rank = 1
    if rank > max_rank:
        rank = max_rank
    return max(0.0, min(100.0, 100.0 * (max_rank + 1 - rank) / max_rank))


def weighted_mean(values: Dict[str, Optional[float]], weights: Dict[str, float]) -> Optional[float]:
    total = 0.0
    total_weight = 0.0
    for key, weight in weights.items():
        value = values.get(key)
        if value is None:
            continue
        total += value * weight
        total_weight += weight
    if total_weight == 0:
        return None
    return total / total_weight


def pubmed_count(query_term: str) -> Tuple[Optional[int], Optional[str]]:
    params = {
        "db": "pubmed",
        "retmode": "json",
        "retmax": 0,
        "term": f'("{query_term}"[Affiliation] OR "{query_term}"[All Fields])',
    }
    try:
        r = requests.get(PUBMED_ESEARCH, params=params, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
        count = int(data["esearchresult"]["count"])
        return count, None
    except Exception as e:
        return None, str(e)


def pubmed_score_from_count(count: Optional[int]) -> Optional[float]:
    if count is None:
        return None
    # log scaling: 1 paper ~ 12, 10 ~ 37, 100 ~ 62, 1000 ~ 87
    score = min(100.0, 25.0 * math.log10(count + 1) + 12.0)
    return round(score, 1)


def evaluate_school(school_name: str, country: Optional[str] = None) -> Dict[str, object]:
    aliases = parent_university_candidates(school_name)
    matched_entity = aliases[0]
    ranking_pages = {
        "usnews_global": USNEWS_GLOBAL_URL,
        "usnews_clinical": USNEWS_CLINICAL_URL,
        "qs_medicine": QS_MEDICINE_URL,
        "the_medical": THE_MEDICAL_URL,
    }

    ranking_results = {}
    ranking_scores = {}
    ranking_match_qualities = []
    notes = []

    for key, url in ranking_pages.items():
        html, err = fetch_text(url)
        if err:
            ranking_results[key] = {
                "rank": None,
                "display": "Not found",
                "note": f"Could not load page: {err}",
                "match_quality": 0.0,
            }
            continue
        rank, matched_alias, quality = parse_rank_from_page(html, aliases, key)
        if rank is not None:
            matched_entity = matched_alias or matched_entity
            ranking_scores[key] = rank_to_score(rank, MAX_RANKS[key])
            ranking_match_qualities.append(quality)
            note = "Direct university match" if normalize_name(matched_alias) == normalize_name(aliases[0]) else f"Matched via parent university: {matched_alias}"
            ranking_results[key] = {
                "rank": rank,
                "display": f"#{rank}",
                "note": note,
                "match_quality": quality,
            }
        else:
            ranking_scores[key] = None
            ranking_results[key] = {
                "rank": None,
                "display": "Not found",
                "note": "No confident match found on the fetched page.",
                "match_quality": 0.0,
            }

    external_rankings_score = weighted_mean(
        ranking_scores,
        {
            "qs_medicine": 0.25,
            "the_medical": 0.25,
            "usnews_clinical": 0.30,
            "usnews_global": 0.20,
        },
    )

    pubmed_count_value, pubmed_err = pubmed_count(matched_entity)
    research_score = pubmed_score_from_count(pubmed_count_value)
    if pubmed_err:
        notes.append(f"PubMed query error: {pubmed_err}")

    match_quality_score = None
    if ranking_match_qualities:
        match_quality_score = round(sum(ranking_match_qualities) / len(ranking_match_qualities) * 100, 1)

    found_rankings = sum(1 for v in ranking_scores.values() if v is not None)
    data_completeness_score = round(((found_rankings / 4) * 70) + (30 if research_score is not None else 0), 1)

    overall_score = weighted_mean(
        {
            "external": external_rankings_score,
            "research": research_score,
            "match": match_quality_score,
            "completeness": data_completeness_score,
        },
        {"external": 0.60, "research": 0.20, "match": 0.10, "completeness": 0.10},
    )

    confidence_inputs = [
        found_rankings / 4,
        (match_quality_score or 0) / 100,
        1.0 if research_score is not None else 0.0,
    ]
    confidence_score = round((sum(confidence_inputs) / len(confidence_inputs)) * 100, 1)

    interpretation = interpret_score(overall_score, confidence_score, found_rankings)
    coverage_summary = f"Found {found_rankings} of 4 external ranking signals; PubMed {'found' if research_score is not None else 'not found'}."
    pubmed_summary = (
        f"Approximate PubMed count for '{matched_entity}': {pubmed_count_value}"
        if pubmed_count_value is not None
        else "PubMed count not available from the current query."
    )

    if country:
        notes.append(f"Country entered by user: {country} (not yet used in the current lookup logic).")
    if found_rankings == 0:
        notes.append("No ranking-page matches were found. This may happen for less prominent institutions, page-layout changes, or faculty-level names that do not map cleanly to a parent university.")
    if found_rankings < 2:
        notes.append("Use caution: low coverage means the overall score is more tentative.")
    notes.append("This MVP emphasizes public academic-strength signals. Full school-specific IMG-pathway verification should still be done separately.")

    return {
        "school_name": school_name,
        "matched_entity": matched_entity,
        "rankings": ranking_results,
        "external_rankings_score": round(external_rankings_score, 1) if external_rankings_score is not None else None,
        "external_rankings_score_display": format_score(external_rankings_score),
        "research_score": research_score,
        "research_score_display": format_score(research_score),
        "match_quality_score": match_quality_score,
        "match_quality_score_display": format_score(match_quality_score),
        "data_completeness_score": data_completeness_score,
        "data_completeness_score_display": format_score(data_completeness_score),
        "overall_score": round(overall_score, 1) if overall_score is not None else None,
        "overall_score_display": format_score(overall_score),
        "confidence_score": confidence_score,
        "confidence_score_display": format_score(confidence_score),
        "interpretation": interpretation,
        "coverage_summary": coverage_summary,
        "pubmed_summary": pubmed_summary,
        "notes": notes,
    }


def format_score(value: Optional[float]) -> str:
    return "N/A" if value is None else f"{value:.1f}/100"


def interpret_score(score: Optional[float], confidence: float, found_rankings: int) -> str:
    if score is None:
        return "Insufficient public evidence to produce an academic-strength score."
    if score >= 85 and confidence >= 75:
        return "Strong academic-strength signal with reasonably good public evidence coverage."
    if score >= 70:
        return "Favorable academic-strength signal, but review the evidence coverage before relying on it heavily."
    if score >= 55:
        return "Moderate / mixed academic-strength signal."
    return "Limited public evidence of strong external academic standing."


def build_source_links(school_name: str, matched_entity: str) -> Dict[str, str]:
    term = quote_plus(matched_entity or school_name)
    return {
        "WDOMS search homepage": "https://search.wdoms.org/",
        "ECFMG Pathways school search": "https://www.ecfmg.org/certification-pathways/pathway-schools.html",
        "PubMed search": f"https://pubmed.ncbi.nlm.nih.gov/?term={term}",
        "U.S. News Best Global Universities": USNEWS_GLOBAL_URL,
        "U.S. News Clinical Medicine": USNEWS_CLINICAL_URL,
        "QS Medicine": QS_MEDICINE_URL,
        "THE Medical & Health": THE_MEDICAL_URL,
    }