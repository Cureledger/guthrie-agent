"""The inverted BM25 index must score exactly as rank_bm25's BM25Okapi."""
import os
import random
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import kernel  # noqa: E402


def test_scores_match_rank_bm25():
    okapi = pytest.importorskip("rank_bm25").BM25Okapi
    rng = random.Random(1)
    words = [f"w{i}" for i in range(60)]
    # "common" is in every document, so its raw idf is negative
    docs = [["common"] + rng.choices(words, k=rng.randint(1, 40)) for _ in range(300)]
    ours, theirs = kernel.bm25_build(iter(docs)), okapi(docs)
    for query in (["w1", "w2"], ["common"], ["w3", "w3", "w3", "common"], ["absent"], []):
        assert np.allclose(kernel.bm25_scores(ours, query), theirs.get_scores(query), atol=1e-4)


def test_only_the_first_terms_count():
    docs = [[f"t{i}"] for i in range(kernel.MAX_QUERY_TERMS + 10)]
    scores = kernel.bm25_scores(kernel.bm25_build(docs), [d[0] for d in docs])
    assert (scores > 0).sum() == kernel.MAX_QUERY_TERMS


@pytest.mark.parametrize("ref,query", [
    ("12345678", "EXT_ID:12345678 AND SRC:MED"),
    ("PMID: 12345678", "EXT_ID:12345678 AND SRC:MED"),
    ("pmc1234567", "PMCID:PMC1234567"),
    ("10.1016/j.ymgme.2020.01.001", 'DOI:"10.1016/j.ymgme.2020.01.001"'),
    ("https://doi.org/10.1002/(SICI)1096-8628", 'DOI:"10.1002/(SICI)1096-8628"'),
])
def test_paper_references(ref, query):
    assert kernel.paper_query(ref) == query


@pytest.mark.parametrize("ref", [
    'x" OR TITLE:"cancer', "PMC1 OR SRC:MED", "10.1000/a b", '10.1000/a"', "", "1234567890",
    "PMC123\n", "١٢٣",
])
def test_other_references_never_reach_the_query(ref):
    if ref == "PMC123\n":  # surrounding whitespace is stripped, not searched
        assert kernel.paper_query(ref) == "PMCID:PMC123"
    else:
        assert kernel.paper_query(ref) is None
