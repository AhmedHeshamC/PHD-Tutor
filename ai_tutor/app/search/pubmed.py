"""NCBI PubMed (E-utilities) provider (Strategy, no API key required)."""

from __future__ import annotations

import logging
from typing import List

import httpx
from defusedxml import ElementTree as ET

from ai_tutor.app.config import Settings
from ai_tutor.app.schemas import SearchResult
from ai_tutor.app.search.base import SearchProvider

_ESEARCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
_EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"

# Connection pooling limits: max 10 concurrent connections, 5 keepalive
_CONNECTION_LIMITS = httpx.Limits(max_connections=10, max_keepalive_connections=5)
_DEFAULT_TIMEOUT = 10.0

logger = logging.getLogger("ai_tutor.search.pubmed")


class PubMedProvider(SearchProvider):
    name = "pubmed"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = httpx.AsyncClient(limits=_CONNECTION_LIMITS, timeout=_DEFAULT_TIMEOUT)

    @property
    def available(self) -> bool:
        # E-utilities require no key; always available.
        return True

    async def search(self, query: str, max_results: int, timeout_s: float) -> List[SearchResult]:
        headers = {"User-Agent": f"AI-Tutor/1.0 ({self._settings.ncbi_tool_email})"}
        es = await self._client.get(
            _ESEARCH,
            params={
                "db": "pubmed",
                "term": query,
                "retmode": "json",
                "retmax": min(max_results, 50),
            },
            headers=headers,
            timeout=timeout_s,
        )
        es.raise_for_status()
        ids = es.json().get("esearchresult", {}).get("idlist", [])
        if not ids:
            return []
        fe = await self._client.get(
            _EFETCH,
            params={
                "db": "pubmed",
                "id": ",".join(ids),
                "rettype": "abstract",
                "retmode": "xml",
            },
            headers=headers,
            timeout=timeout_s,
        )
        fe.raise_for_status()
        xml = fe.text
        return self._parse(xml, ids)
    
    async def close(self) -> None:
        """Clean up the httpx client."""
        await self._client.aclose()

    @staticmethod
    def _parse(xml: str, ids: List[str]) -> List[SearchResult]:
        """Parse PubMed abstracts XML into SearchResult objects (no external deps)."""
        results: List[SearchResult] = []
        try:
            root = ET.fromstring(xml)
        except ET.ParseError as exc:
            logger.warning("PubMed XML parse failed: %s", exc)
            return results
        for article in root.findall(".//PubmedArticle"):
            pmid_el = article.find(".//PMID")
            pmid = pmid_el.text if pmid_el is not None else ""
            title_el = article.find(".//ArticleTitle")
            title = (title_el.text or "") if title_el is not None else ""
            abstract_parts = [ab.text or "" for ab in article.findall(".//Abstract/AbstractText")]
            snippet = " ".join(p for p in abstract_parts if p).strip()
            if not snippet:
                snippet = title
            url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else ""
            results.append(
                SearchResult(
                    title=title or f"PubMed {pmid}",
                    url=url,
                    snippet=snippet[:400],
                    source="pubmed",
                    score=1.0,
                )
            )
        return results
