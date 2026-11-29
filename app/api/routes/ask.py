from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.agents.answer_agent import answer_from_context
from app.agents.embedding_agent import create_embedding
from app.database.connection import get_db
from app.database.repository import search_similar_chunks
from app.schemas.news import AnswerCitation, AskRequest, AskResponse

router = APIRouter(prefix="/ask", tags=["ask"])

# Minimum similarity (negated max-inner-product distance) for a chunk to count as evidence.
SIMILARITY_THRESHOLD = 0.3


def filter_by_similarity(results, threshold: float = SIMILARITY_THRESHOLD):
    """Keep (chunk, news_item, distance) rows whose similarity is at least threshold."""

    return [
        (chunk, news_item, distance)
        for chunk, news_item, distance in results
        if -distance >= threshold
    ]


@router.post("/", response_model=AskResponse)
def ask_news(request: AskRequest, db: Session = Depends(get_db)):
    """Retrieve relevant news chunks and answer from that evidence only."""

    query_embedding = create_embedding(request.question)
    all_results = search_similar_chunks(db, query_embedding, limit=request.limit)
    results = filter_by_similarity(all_results)

    if not results:
        return AskResponse(
            question=request.question,
            answer="Not enough information",
            supported=False,
            citations=[],
        )

    grounded = answer_from_context(
        request.question,
        [chunk.content for chunk, _news_item, _distance in results],
    )
    citations = [
        AnswerCitation(
            news_item_id=news_item.id,
            source_id=news_item.source_id,
            title=news_item.title,
            url=news_item.url,
            chunk_content=chunk.content,
        )
        for chunk, news_item, _distance in results
    ]
    return AskResponse(
        question=request.question,
        answer=grounded.answer,
        supported=grounded.supported,
        citations=citations,
    )