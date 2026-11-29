import os
import unittest
from unittest import mock

# connection.py calls create_engine() at import time; a dummy URL avoids needing
# a real database (create_engine doesn't connect until first use).
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:1/test")

from sqlalchemy.dialects import postgresql  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.api.routes import news  # noqa: E402
from app.database import repository  # noqa: E402


class CapturingSession(Session):
    """A Session with no engine that records the query instead of running it."""

    def __init__(self, result):
        super().__init__()
        self.captured = None
        self.result = result

    def query(self, *entities):
        query = super().query(*entities)
        session = self

        class Capturing(type(query)):
            def scalar(self):
                session.captured = self
                return session.result

        query.__class__ = Capturing
        return query


class CountNewsItemsTests(unittest.TestCase):
    def test_counts_distinct_items_with_chunks_without_limit(self):
        db = CapturingSession(result=170)
        self.assertEqual(repository.count_news_items(db), 170)

        sql = str(db.captured.statement.compile(dialect=postgresql.dialect())).lower()
        self.assertIn("count(distinct news_chunks.news_item_id)", sql)
        self.assertIn("from news_chunks", sql)
        # Items without chunks aren't searchable, so news_items isn't counted directly.
        self.assertNotIn("news_items", sql)
        self.assertNotIn("limit", sql)

    def test_empty_table_returns_zero(self):
        self.assertEqual(repository.count_news_items(CapturingSession(result=None)), 0)


class CountRouteTests(unittest.TestCase):
    def test_returns_total(self):
        with mock.patch.object(news, "count_news_items", return_value=184):
            self.assertEqual(news.count_news(db="db").total, 184)

    def test_count_route_is_matched_before_item_id(self):
        paths = [route.path for route in news.router.routes]
        self.assertLess(paths.index("/news/count"), paths.index("/news/{item_id}"))


if __name__ == "__main__":
    unittest.main()
