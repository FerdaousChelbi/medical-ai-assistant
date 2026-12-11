"""Europe PMC client (official REST API): search + open-access full text."""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET

from app.core.config import get_settings
from app.core.exceptions import ExternalAPIError
from app.research.http import RateLimitedClient
from app.research.publication import Publication, classify_publication_types

BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest"
_client = RateLimitedClient(min_interval_s=0.2)

# Licences under which we allow importing full text into the knowledge base.
REUSABLE_LICENSES = {"cc by", "cc0", "cc by-sa", "cc by-nc", "cc by-nc-sa", "cc by-nd", "cc by-nc-nd"}

_TAG = re.compile(r"<[^>]+>")


def _strip_html(text: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", text or ""))).strip()


def _to_publication(r: dict) -> Publication:
    pub_types = (r.get("pubTypeList") or {}).get("pubType") or []
    if r.get("source") == "PPR" and "Preprint" not in pub_types:
        pub_types = [*pub_types, "Preprint"]
    title = _strip_html(r.get("title")).rstrip(".")
    pmid, pmcid, doi = r.get("pmid"), r.get("pmcid"), r.get("doi")
    if pmid:
        url = f"https://europepmc.org/article/MED/{pmid}"
    elif pmcid:
        url = f"https://europepmc.org/article/PMC/{pmcid}"
    elif doi:
        url = f"https://doi.org/{doi}"
    else:
        url = f"https://europepmc.org/article/{r.get('source')}/{r.get('id')}"
    journal = ((r.get("journalInfo") or {}).get("journal") or {}).get("title")
    year = r.get("pubYear")
    return Publication(
        source="europepmc",
        title=title,
        abstract=_strip_html(r.get("abstractText")),
        authors=[a.strip() for a in (r.get("authorString") or "").rstrip(".").split(",") if a.strip()][:20],
        journal=journal,
        year=int(year) if year and str(year).isdigit() else None,
        publication_date=r.get("firstPublicationDate"),
        pmid=pmid,
        pmcid=pmcid,
        doi=doi,
        url=url,
        publication_types=pub_types,
        evidence_type=classify_publication_types(pub_types, title),
        is_open_access=r.get("isOpenAccess") == "Y",
        license=r.get("license"),
    )


def search(query: str, max_results: int | None = None, open_access_only: bool = False) -> list[Publication]:
    n = max_results or get_settings().research_max_results
    q = f"({query}) AND OPEN_ACCESS:Y" if open_access_only else query
    params = {"query": q, "format": "json", "resultType": "core", "pageSize": str(n)}
    data = _client.get(f"{BASE}/search", params).json()
    results = (data.get("resultList") or {}).get("result") or []
    return [_to_publication(r) for r in results if r.get("title")]


def get_by_pmcid(pmcid: str) -> Publication | None:
    params = {"query": f"PMCID:{pmcid}", "format": "json", "resultType": "core", "pageSize": "1"}
    results = (_client.get(f"{BASE}/search", params).json().get("resultList") or {}).get("result") or []
    return _to_publication(results[0]) if results else None


def _section_text(sec: ET.Element, depth: int = 0) -> list[str]:
    lines: list[str] = []
    title = sec.findtext("title")
    if title:
        lines.append("")
        lines.append(title.strip().upper())
        lines.append("")
    for child in sec:
        if child.tag == "p":
            txt = re.sub(r"\s+", " ", "".join(child.itertext())).strip()
            if txt:
                lines.append(txt)
                lines.append("")
        elif child.tag == "sec":
            lines.extend(_section_text(child, depth + 1))
    return lines


def fetch_full_text(pmcid: str) -> str:
    """Return the article body (abstract + sections) as plain text with section headings."""
    # Full-text XML can take 30-60 s to be served by Europe PMC.
    resp = _client.get(f"{BASE}/{pmcid}/fullTextXML", {}, retries=1, timeout=90)
    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError as exc:
        raise ExternalAPIError(f"Europe PMC returned invalid XML for {pmcid}") from exc
    lines: list[str] = []
    abstract = root.find(".//front//abstract")
    if abstract is not None:
        lines += ["ABSTRACT", ""]
        lines.append(re.sub(r"\s+", " ", "".join(abstract.itertext())).strip())
        lines.append("")
    body = root.find(".//body")
    if body is not None:
        for sec in body.findall("sec"):
            lines.extend(_section_text(sec))
        for p in body.findall("p"):
            lines.append(re.sub(r"\s+", " ", "".join(p.itertext())).strip())
            lines.append("")
    text = "\n".join(lines).strip()
    if len(text) < 200:
        raise ExternalAPIError(f"No usable open-access full text for {pmcid}")
    return text


def is_reusable_license(license_value: str | None) -> bool:
    return bool(license_value) and license_value.strip().lower() in REUSABLE_LICENSES
