from __future__ import annotations

import re
from itertools import combinations

import networkx as nx
import numpy as np
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, CountVectorizer


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z][a-z-]{2,}", text.lower()) if w not in ENGLISH_STOP_WORDS]


def key_phrases(texts: list[str], top: int = 5, window: int = 4) -> list[str]:
    """TextRank: words that stand near other important words."""
    graph: nx.Graph = nx.Graph()
    for text in texts:
        tokens = words(text)
        for i in range(len(tokens)):
            for a, b in combinations(tokens[i : i + window], 2):
                if a != b:
                    weight = graph.get_edge_data(a, b, {"weight": 0})["weight"]
                    graph.add_edge(a, b, weight=weight + 1)
    if not graph:
        return []
    rank = nx.pagerank(graph)
    return sorted(rank, key=lambda w: (-rank[w], w))[:top]


def phrase_clusters(texts: list[str], clusters: int, top: int) -> list[list[str]]:
    """Class-based TF-IDF terms of text clusters."""
    if len(texts) < 4:
        return []
    counter = CountVectorizer(ngram_range=(1, 2), stop_words="english", token_pattern=r"[a-zA-Z][a-zA-Z-]{2,}")
    counts = counter.fit_transform(texts).toarray().astype(float)
    names = counter.get_feature_names_out()
    size = np.linalg.norm(counts, axis=1, keepdims=True)
    unit = counts / np.where(size > 0, size, 1)
    number = min(clusters, len(texts) // 2)
    labels = AgglomerativeClustering(number, metric="euclidean", linkage="ward").fit_predict(unit)
    by_class = np.array([counts[labels == c].sum(axis=0) for c in range(number)])
    share = by_class / np.maximum(by_class.sum(axis=1, keepdims=True), 1)
    score = share * np.log(1 + by_class.sum() / number / np.maximum(by_class.sum(axis=0), 1))
    return [[str(names[i]) for i in np.argsort(-row, kind="stable")[:top] if row[i] > 0] for row in score]
