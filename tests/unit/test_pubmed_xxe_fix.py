"""TDD for XXE / billion-laughs fix in PubMed XML parsing."""

from __future__ import annotations

import pytest

from ai_tutor.app.search.pubmed import PubMedProvider

XXE_PAYLOAD = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE foo [
  <!ENTITY xxe SYSTEM "file:///etc/passwd">
]>
<PubmedArticleSet>
  <PubmedArticle>
    <PMID>1</PMID>
    <ArticleTitle>Title</ArticleTitle>
    <Abstract><AbstractText>&xxe;</AbstractText></Abstract>
  </PubmedArticle>
</PubmedArticleSet>"""


BILLION_LAUGHS = """<?xml version="1.0"?>
<!DOCTYPE lolz [
  <!ENTITY lol "lol">
  <!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">
]>
<PubmedArticleSet>
  <PubmedArticle>
    <PMID>1</PMID>
    <ArticleTitle>&lol2;</ArticleTitle>
  </PubmedArticle>
</PubmedArticleSet>"""


def test_pubmed_parse_rejects_xxe() -> None:
    """XXE payloads must raise a security exception, not parse silently."""
    with pytest.raises(Exception):  # noqa: B017 - any exception proves non-silent rejection
        PubMedProvider._parse(XXE_PAYLOAD, ["1"])


def test_pubmed_parse_rejects_billion_laughs() -> None:
    """Exponential entity expansion must be blocked."""
    with pytest.raises(Exception):  # noqa: B017 - any exception proves non-silent rejection
        PubMedProvider._parse(BILLION_LAUGHS, ["1"])


def test_pubmed_parse_valid_xml() -> None:
    """Normal PubMed XML should still parse correctly after the fix."""
    xml = """<PubmedArticleSet>
      <PubmedArticle>
        <PMID>12345</PMID>
        <ArticleTitle>Test Title</ArticleTitle>
        <Abstract><AbstractText>Test abstract.</AbstractText></Abstract>
      </PubmedArticle>
    </PubmedArticleSet>"""
    results = PubMedProvider._parse(xml, ["12345"])
    assert len(results) == 1
    assert results[0].title == "Test Title"
    assert results[0].url == "https://pubmed.ncbi.nlm.nih.gov/12345/"
