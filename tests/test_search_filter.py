import os
import unittest
from types import SimpleNamespace
from unittest import mock

# connection.py calls create_engine() at import time; a dummy URL avoids needing
# a real database (create_engine doesn't connect until first use).
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:1/test")
# embedding_agent.py builds an OpenAI() client at import time; it is never called here.
os.environ.setdefault("OPENAI_API_KEY", "test-placeholder")

from sqlalchemy.dialects import postgresql  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.api.routes import search  # noqa: E402
from app.database import repository  # noqa: E402

EMBEDDING = [0.1, 0.2, 0.3]


class CapturingSession(Session):
    """A Session with no engine that records the query instead of running it."""

    def __init__(self):
        super().__init__()
        self.captured = None

    def query(self, *entities):
        query = super().query(*entities)
        session = self

        class Capturing(type(query)):
            def all(self):
                session.captured = self
                return []

        query.__class__ = Capturing
        return query


def compiled(query):
    return query.statement.compile(dialect=postgresql.dialect())


class RepositorySourceFilterTests(unittest.TestCase):
    def test_source_filter_uses_bound_parameter(self):
        db = CapturingSession()
        repository.search_similar_chunks(db, EMBEDDING, limit=5, source="arxiv'; DROP TABLE x;--")

        sql = compiled(db.captured)
        text = str(sql)
        self.assertIn("news_items.source = %(source_1)s", text)
        self.assertEqual(sql.params["source_1"], "arxiv'; DROP TABLE x;--")
        # The value is never interpolated into the SQL string
        self.assertNotIn("DROP TABLE", text)

    def test_no_source_means_no_filter(self):
        db = CapturingSession()
        repository.search_similar_chunks(db, EMBEDDING, limit=5)
        self.assertNotIn("news_items.source =", str(compiled(db.captured)))


class SearchRouteTests(unittest.TestCase):
    def fake_rows(self, *similarities):
        chunk = SimpleNamespace(content="chunk text")
        rows = []
        for i, similarity in enumerate(similarities or (0.8,), start=1):
            item = SimpleNamespace(
                id=i, source="arxiv", title=f"Paper {i}", url="https://arxiv.org/abs/2611.31240"
            )
            rows.append((chunk, item, -similarity))  # distance is negated similarity
        return rows

    def run_search(self, rows):
        with mock.patch.object(search, "create_embedding", return_value=EMBEDDING), \
                mock.patch.object(search, "search_similar_chunks", return_value=rows):
            return search.search_news(q="agents", limit=5, source=None, db="db")

    def test_search_cutoff_is_its_own_constant(self):
        from app.api.routes import ask

        self.assertEqual(search.SEARCH_SIMILARITY_THRESHOLD, 0.35)
        self.assertEqual(ask.SIMILARITY_THRESHOLD, 0.3)

    def test_drops_results_below_cutoff_and_keeps_boundary(self):
        results = self.run_search(self.fake_rows(0.8, 0.35, 0.34, 0.31))
        self.assertEqual([r.similarity for r in results], [0.8, 0.35])

    def test_returns_empty_list_when_nothing_passes(self):
        self.assertEqual(self.run_search(self.fake_rows(0.34, 0.2)), [])

    def test_passes_source_and_returns_label(self):
        with mock.patch.object(search, "create_embedding", return_value=EMBEDDING), \
                mock.patch.object(
                    search, "search_similar_chunks", return_value=self.fake_rows()
                ) as fake_search:
            results = search.search_news(q="agents", limit=3, source="arxiv", db="db")

        # Over-fetches chunks so duplicates can be collapsed and still fill `limit`.
        fake_search.assert_called_once_with(
            "db", EMBEDDING, limit=3 * search.OVERFETCH_FACTOR, source="arxiv"
        )
        self.assertEqual(results[0].source, "arxiv")
        self.assertAlmostEqual(results[0].similarity, 0.8)

    def test_source_defaults_to_none(self):
        with mock.patch.object(search, "create_embedding", return_value=EMBEDDING), \
                mock.patch.object(search, "search_similar_chunks", return_value=[]) as fake_search:
            search.search_news(q="agents", limit=5, source=None, db="db")

        self.assertIsNone(fake_search.call_args.kwargs["source"])


def row(item_id, similarity, content=None):
    """A (chunk, news_item, distance) row; distance is negated similarity."""
    chunk = SimpleNamespace(content=content or f"chunk of {item_id} at {similarity}")
    item = SimpleNamespace(
        id=item_id, source="arxiv", title=f"Paper {item_id}", url="https://arxiv.org/abs/1"
    )
    return (chunk, item, -similarity)


class OneResultPerArticleTests(unittest.TestCase):
    def run_search(self, rows, limit=5):
        with mock.patch.object(search, "create_embedding", return_value=EMBEDDING),                 mock.patch.object(search, "search_similar_chunks", return_value=rows):
            return search.search_news(q="agents", limit=limit, source=None, db="db")

    def test_duplicates_collapse_to_best_chunk(self):
        rows = [row(1, 0.9, "best of 1"), row(1, 0.8), row(2, 0.7), row(1, 0.6)]
        results = self.run_search(rows)
        self.assertEqual([r.news_item_id for r in results], [1, 2])
        self.assertEqual(results[0].chunk_content, "best of 1")
        self.assertAlmostEqual(results[0].similarity, 0.9)

    def test_order_is_preserved(self):
        rows = [row(3, 0.9), row(1, 0.85), row(3, 0.8), row(2, 0.7), row(1, 0.6)]
        self.assertEqual([r.news_item_id for r in self.run_search(rows)], [3, 1, 2])

    def test_limit_counts_distinct_articles(self):
        rows = [row(1, 0.9), row(1, 0.89), row(2, 0.88), row(2, 0.87), row(3, 0.86), row(4, 0.85)]
        results = self.run_search(rows, limit=3)
        self.assertEqual([r.news_item_id for r in results], [1, 2, 3])

    def test_cutoff_applies_before_dedupe(self):
        # Article 2's only chunk is below the 0.35 cutoff, so it never appears,
        # and article 1's below-cutoff chunk doesn't matter either.
        rows = [row(1, 0.5), row(1, 0.2), row(2, 0.34)]
        self.assertEqual([r.news_item_id for r in self.run_search(rows)], [1])

    def test_limit_is_capped(self):
        import inspect

        default = inspect.signature(search.search_news).parameters["limit"].default
        bounds = {type(m).__name__: m for m in default.metadata}
        self.assertEqual(bounds["Ge"].ge, 1)
        self.assertEqual(bounds["Le"].le, search.SEARCH_LIMIT_MAX)
        self.assertEqual(search.SEARCH_LIMIT_MAX, 20)

    def test_helper_on_empty_input(self):
        self.assertEqual(search.best_chunk_per_article([], 5), [])


if __name__ == "__main__":
    unittest.main()
