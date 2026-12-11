"""PubMed client using the official NCBI E-utilities API (esearch + efetch)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from app.core.config import get_settings
from app.research.http import RateLimitedClient
from app.research.publication import Publication, classify_publication_types

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

# NCBI allows 3 req/s without an API key, 10 req/s with one.
_client_no_key = RateLimitedClient(min_interval_s=0.4)
_client_key = RateLimitedClient(min_interval_s=0.12)


def _client() -> RateLimitedClient:
    return _client_key if get_settings().ncbi_api_key else _client_no_key


def _base_params() -> dict[str, str]:
    s = get_settings()
    params = {"tool": "medical-ai-assistant"}
    if s.ncbi_api_key:
        params["api_key"] = s.ncbi_api_key
    if s.ncbi_email:
        params["email"] = s.ncbi_email
    return params


def search_ids(term: str, max_results: int) -> list[str]:
    params = {**_base_params(), "db": "pubmed", "term": term, "retmode": "json",
              "retmax": str(max_results), "sort": "relevance"}
    data = _client().get(f"{EUTILS}/esearch.fcgi", params).json()
    return list(data.get("esearchresult", {}).get("idlist", []))


def _text(el: ET.Element | None) -> str:
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip() if el is not None else ""


def _year(article: ET.Element) -> tuple[int | None, str | None]:
    pub_date = article.find(".//Article/Journal/JournalIssue/PubDate")
    if pub_date is None:
        return None, None
    year = pub_date.findtext("Year")
    if not year:
        medline = pub_date.findtext("MedlineDate") or ""
        m = re.search(r"(19|20)\d{2}", medline)
        year = m.group(0) if m else None
    month = pub_date.findtext("Month") or ""
    return (int(year) if year else None), " ".join(x for x in (year, month) if x) or None


def parse_efetch_xml(xml_text: str) -> list[Publication]:
    root = ET.fromstring(xml_text)
    pubs: list[Publication] = []
    for article in root.findall(".//PubmedArticle"):
        pmid = article.findtext(".//MedlineCitation/PMID")
        title = _text(article.find(".//Article/ArticleTitle"))
        parts = []
        for ab in article.findall(".//Article/Abstract/AbstractText"):
            label = ab.get("Label")
            txt = _text(ab)
            if txt:
                parts.append(f"{label}: {txt}" if label else txt)
        authors = []
        for au in article.findall(".//Article/AuthorList/Author"):
            last, initials = au.findtext("LastName"), au.findtext("Initials")
            if last:
                authors.append(f"{last} {initials or ''}".strip())
            elif au.findtext("CollectiveName"):
                authors.append(au.findtext("CollectiveName") or "")
        pub_types = [_text(p) for p in article.findall(".//Article/PublicationTypeList/PublicationType")]
        doi = pmcid = None
        for aid in article.findall(".//PubmedData/ArticleIdList/ArticleId"):
            if aid.get("IdType") == "doi":
                doi = (aid.text or "").strip() or None
            elif aid.get("IdType") == "pmc":
                pmcid = (aid.text or "").strip() or None
        year, pub_date = _year(article)
        if not pmid or not title:
            continue
        pubs.append(
            Publication(
                source="pubmed",
                title=title,
                abstract=" ".join(parts),
                authors=authors,
                journal=article.findtext(".//Article/Journal/Title"),
                year=year,
                publication_date=pub_date,
                pmid=pmid,
                pmcid=pmcid,
                doi=doi,
                url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                publication_types=pub_types,
                evidence_type=classify_publication_types(pub_types, title),
            )
        )
    return pubs


def fetch_details(pmids: list[str]) -> list[Publication]:
    if not pmids:
        return []
    params = {**_base_params(), "db": "pubmed", "id": ",".join(pmids), "retmode": "xml"}
    resp = _client().get(f"{EUTILS}/efetch.fcgi", params)
    by_id = {p.pmid: p for p in parse_efetch_xml(resp.text)}
    return [by_id[i] for i in pmids if i in by_id]  # keep relevance order


def search(term: str, max_results: int | None = None) -> list[Publication]:
    n = max_results or get_settings().research_max_results
    return fetch_details(search_ids(term, n))
