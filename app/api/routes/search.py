from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.agents.embedding_agent import create_embedding
from app.api.routes.ask import filter_by_similarity
from app.database.connection import get_db
from app.database.repository import search_similar_chunks
from app.schemas.news import SearchResult

router = APIRouter(prefix="/search", tags=["search"])

# Minimum similarity for a /search result; separate from /ask's SIMILARITY_THRESHOLD.
SEARCH_SIMILARITY_THRESHOLD = 0.35
SEARCH_LIMIT_MAX = 20
# Chunks fetched per requested article, so that after collapsing to one chunk per
# article there are usually still `limit` distinct articles left.
OVERFETCH_FACTOR = 4


def best_chunk_per_article(results, limit: int):
    """Keep the first (best-scoring) row per news_item_id, up to `limit` articles.

    `results` must already be ordered best-first; that order is preserved.
    """
    seen = set()
    kept = []
    for chunk, news_item, distance in results:
        if news_item.id in seen:
            continue
        seen.add(news_item.id)
        kept.append((chunk, news_item, distance))
        if len(kept) == limit:
            break
    return kept


@router.get("/", response_model=list[SearchResult])
def search_news(
    q: str = Query(..., min_length=1),
    limit: int = Query(5, ge=1, le=SEARCH_LIMIT_MAX),
    source: str | None = Query(
        None, min_length=1, description="Only return results from this source, e.g. arxiv"
    ),
    db: Session = Depends(get_db),
):
    query_embedding = create_embedding(q)
    chunks = filter_by_similarity(
        search_similar_chunks(
            db, query_embedding, limit=limit * OVERFETCH_FACTOR, source=source
        ),
        SEARCH_SIMILARITY_THRESHOLD,
    )
    results = best_chunk_per_article(chunks, limit)

    return [
        SearchResult(
            news_item_id=news_item.id,
            source=news_item.source,
            title=news_item.title,
            url=news_item.url,
            chunk_content=chunk.content,
            similarity=-distance,
        )
        for chunk, news_item, distance in results
    ]