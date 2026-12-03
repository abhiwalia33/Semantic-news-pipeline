"""Streamlit frontend for AI News Search.

Talks only to the API over HTTP — no backend/app logic lives here. Uses the
deployed live API unless NEWS_API_BASE points somewhere else (e.g. a local API).
"""
import os

import requests
import streamlit as st

from streamlit_helpers import WAKING_UP_MESSAGE, esc, http_error_message, safe_url, snippet

DEFAULT_API_BASE = "https://ai-news-api-104487450523.us-central1.run.app"
API_BASE = (os.getenv("NEWS_API_BASE") or DEFAULT_API_BASE).rstrip("/")
# Source labels written by the scrapers (see app/scrapers/); "all" means no filter.
SOURCE_OPTIONS = ["all", "hackernews", "openai_news", "deepmind_blog", "arxiv"]
# Example queries shown under the search bar (at most 3 are displayed).
EXAMPLE_QUERIES = ["Gemini model release"]
SEARCH_TIMEOUT = 30  # embedding + vector search takes a moment
ASK_TIMEOUT = 45  # retrieval + LLM answer generation takes longer than plain search
NEWS_TIMEOUT = 15

st.set_page_config(
    page_title="AI News Search",
    page_icon="🧊",
    layout="wide",
)

# ---------------------------------------------------------------------------
# Nord-themed styling
# ---------------------------------------------------------------------------
NORD = {
    "bg": "#2E3440",
    "card": "#3B4252",
    "card_border": "#434C5E",
    "accent": "#5E81AC",
    "accent_bright": "#88C0D0",
    "text": "#ECEFF4",
    "text_soft": "#D8DEE9",
    "muted": "#9EA7B8",
    "muted_dark": "#4C566A",
}

st.markdown(
    f"""
    <style>
    /* App background + base text */
    .stApp {{
        background-color: {NORD["bg"]};
        color: {NORD["text"]};
    }}
    html, body, [class*="css"] {{
        font-family: "Source Sans Pro", "Segoe UI", sans-serif;
    }}

    /* Hide Streamlit chrome so it doesn't look like a default app */
    #MainMenu, footer, header[data-testid="stHeader"] {{
        visibility: hidden;
        height: 0;
    }}

    /* Sidebar */
    [data-testid="stSidebar"] {{
        background-color: {NORD["card"]};
        border-right: 1px solid {NORD["card_border"]};
    }}
    [data-testid="stSidebar"] * {{
        color: {NORD["text_soft"]};
    }}

    /* Header block */
    .app-header {{
        padding: 1.75rem 0 1rem 0;
        border-bottom: 1px solid {NORD["card_border"]};
        margin-bottom: 1.5rem;
    }}
    .app-title {{
        font-size: 2.4rem;
        font-weight: 700;
        color: {NORD["text"]};
        margin: 0;
        letter-spacing: -0.02em;
    }}
    .app-tagline {{
        color: {NORD["muted"]};
        font-size: 1.05rem;
        margin: 0.3rem 0 0.75rem 0;
    }}
    .live-badge {{
        display: inline-flex;
        align-items: center;
        gap: 0.4rem;
        background-color: rgba(136, 192, 208, 0.12);
        border: 1px solid {NORD["accent_bright"]};
        color: {NORD["accent_bright"]};
        padding: 0.25rem 0.75rem;
        border-radius: 999px;
        font-size: 0.82rem;
        font-weight: 600;
    }}
    .live-dot {{
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background-color: {NORD["accent_bright"]};
        box-shadow: 0 0 6px {NORD["accent_bright"]};
    }}

    /* Text input (search bar) */
    .stTextInput > div > div > input {{
        background-color: {NORD["card"]};
        color: {NORD["text"]};
        border: 1.5px solid {NORD["card_border"]};
        border-radius: 10px;
        padding: 0.7rem 1rem;
        font-size: 1.05rem;
    }}
    .stTextInput > div > div > input:focus {{
        border-color: {NORD["accent_bright"]};
        box-shadow: 0 0 0 1px {NORD["accent_bright"]};
    }}
    .stTextInput > div > div > input::placeholder {{
        color: {NORD["muted"]};
    }}
    .stTextInput label {{
        color: {NORD["text_soft"]};
    }}

    /* Buttons */
    .stButton > button {{
        background-color: {NORD["accent"]};
        color: {NORD["text"]};
        border: none;
        border-radius: 10px;
        padding: 0.6rem 1.4rem;
        font-weight: 600;
        transition: background-color 0.15s ease;
    }}
    .stButton > button:hover {{
        background-color: {NORD["accent_bright"]};
        color: {NORD["bg"]};
    }}

    /* Result cards */
    .result-card {{
        background-color: {NORD["card"]};
        border: 1px solid {NORD["card_border"]};
        border-radius: 12px;
        padding: 1.2rem 1.4rem;
        margin-bottom: 1rem;
    }}
    .result-title a {{
        color: {NORD["accent_bright"]};
        font-size: 1.15rem;
        font-weight: 600;
        text-decoration: none;
    }}
    .result-title a:hover {{
        text-decoration: underline;
    }}
    .result-snippet {{
        color: {NORD["text_soft"]};
        font-size: 0.95rem;
        line-height: 1.5;
        margin: 0.6rem 0 0.8rem 0;
    }}
    .score-badge {{
        display: inline-block;
        background-color: rgba(94, 129, 172, 0.25);
        color: {NORD["accent_bright"]};
        border: 1px solid {NORD["accent"]};
        padding: 0.15rem 0.65rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 700;
        letter-spacing: 0.02em;
    }}
    .source-badge {{
        display: inline-block;
        background-color: rgba(76, 86, 106, 0.45);
        color: {NORD["text_soft"]};
        border: 1px solid {NORD["muted_dark"]};
        padding: 0.15rem 0.65rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        margin-left: 0.4rem;
    }}

    /* Stat tiles */
    .stat-box {{
        background-color: {NORD["card"]};
        border: 1px solid {NORD["card_border"]};
        border-radius: 10px;
        padding: 0.9rem 1rem;
        text-align: center;
    }}
    .stat-number {{
        font-size: 1.8rem;
        font-weight: 700;
        color: {NORD["accent_bright"]};
    }}
    .stat-label {{
        font-size: 0.8rem;
        color: {NORD["muted"]};
        text-transform: uppercase;
        letter-spacing: 0.05em;
    }}

    .section-label {{
        color: {NORD["muted"]};
        font-size: 0.85rem;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        margin-bottom: 0.4rem;
    }}

    /* Tabs */
    [data-testid="stTabs"] [role="tablist"] {{
        gap: 1.5rem;
        border-bottom: 1px solid {NORD["card_border"]};
    }}
    [data-testid="stTab"] p {{
        color: {NORD["muted"]};
        font-weight: 600;
        margin: 0;
    }}
    [data-testid="stTab"][aria-selected="true"] p {{
        color: {NORD["accent_bright"]};
    }}
    [data-testid="stTab"] .react-aria-SelectionIndicator {{
        background-color: {NORD["accent_bright"]} !important;
    }}

    /* Ask: answer box */
    .answer-box {{
        background-color: {NORD["card"]};
        border: 1px solid {NORD["card_border"]};
        border-left: 4px solid {NORD["accent_bright"]};
        border-radius: 12px;
        padding: 1.3rem 1.5rem;
        margin-bottom: 1.2rem;
    }}
    .answer-box.unsupported {{
        border-left-color: {NORD["muted_dark"]};
    }}
    .answer-text {{
        color: {NORD["text"]};
        font-size: 1.05rem;
        line-height: 1.6;
        margin-bottom: 0.7rem;
    }}
    .supported-badge {{
        display: inline-block;
        padding: 0.15rem 0.65rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 700;
        letter-spacing: 0.02em;
    }}
    .supported-badge.yes {{
        background-color: rgba(163, 190, 140, 0.2);
        color: #A3BE8C;
        border: 1px solid #A3BE8C;
    }}
    .supported-badge.no {{
        background-color: rgba(191, 97, 106, 0.2);
        color: #BF616A;
        border: 1px solid #BF616A;
    }}
    .citation-label {{
        display: inline-block;
        background-color: rgba(94, 129, 172, 0.25);
        color: {NORD["accent_bright"]};
        border: 1px solid {NORD["accent"]};
        padding: 0.1rem 0.55rem;
        border-radius: 6px;
        font-size: 0.75rem;
        font-weight: 700;
        margin-right: 0.5rem;
    }}
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# API calls
# ---------------------------------------------------------------------------
def fetch_search_results(query: str, limit: int = 5, source: str = "all"):
    params = {"q": query, "limit": limit}
    if source != "all":
        params["source"] = source
    resp = requests.get(
        f"{API_BASE}/search/",
        params=params,
        timeout=SEARCH_TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()


def fetch_news_count():
    resp = requests.get(f"{API_BASE}/news/count", timeout=NEWS_TIMEOUT)
    if resp.status_code in (404, 422):
        # API without /news/count yet ("count" hits /news/{item_id} -> 422):
        # fall back to the page-limited /news list.
        resp = requests.get(f"{API_BASE}/news/", timeout=NEWS_TIMEOUT)
        resp.raise_for_status()
        return len(resp.json())
    resp.raise_for_status()
    return resp.json()["total"]


def fetch_ask_answer(question: str, limit: int = 5):
    resp = requests.post(
        f"{API_BASE}/ask/",
        json={"question": question, "limit": limit},
        timeout=ASK_TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()


def check_health():
    resp = requests.get(f"{API_BASE}/health/", timeout=5)
    return resp.status_code == 200


# ---------------------------------------------------------------------------
# Sidebar: stats
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown('<div class="section-label">Index stats</div>', unsafe_allow_html=True)
    try:
        article_count = fetch_news_count()
        st.markdown(
            f"""
            <div class="stat-box">
                <div class="stat-number">{article_count}</div>
                <div class="stat-label">Articles indexed</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    except requests.exceptions.RequestException:
        st.markdown(
            '<div class="stat-box"><div class="stat-label">Stats unavailable</div></div>',
            unsafe_allow_html=True,
        )

    st.markdown("<br/>", unsafe_allow_html=True)
    st.markdown('<div class="section-label">About</div>', unsafe_allow_html=True)
    st.markdown(
        '<span style="color:#9EA7B8; font-size:0.9rem;">'
        "Semantic search over Hacker News, AI lab blogs and arXiv, powered by OpenAI "
        "embeddings and pgvector similarity search.</span>",
        unsafe_allow_html=True,
    )

# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------
st.markdown(
    """
    <div class="app-header">
        <div class="app-title">AI News Search</div>
        <div class="app-tagline">Semantic search over live-scraped AI news</div>
        <div class="live-badge"><span class="live-dot"></span> Live on Google Cloud Run</div>
    </div>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# Tabs: Search / Ask
# ---------------------------------------------------------------------------
tab_search, tab_ask = st.tabs(["🔍 Search", "💬 Ask"])

with tab_search:
    col1, col_source, col2 = st.columns([4, 1.3, 1])
    with col1:
        query = st.text_input(
            "Search",
            placeholder="Search AI news… e.g. \"AI safety\", \"open-source models\"",
            label_visibility="collapsed",
            key="search_query",
        )
    with col_source:
        source = st.selectbox(
            "Source",
            SOURCE_OPTIONS,
            index=0,
            label_visibility="collapsed",
            key="search_source",
        )
    with col2:
        search_clicked = st.button("Search", use_container_width=True, key="search_button")

    # Clicking an example fills the search box; the non-empty query then runs the
    # search below. on_click runs before the widgets are redrawn, so this is allowed.
    def use_example(example: str) -> None:
        st.session_state["search_query"] = example

    examples = EXAMPLE_QUERIES[:3]
    if examples:
        example_cols = st.columns(len(examples) + 1)
        example_cols[0].caption("Try:")
        for i, (col, example) in enumerate(zip(example_cols[1:], examples)):
            col.button(
                example,
                key=f"example_query_{i}",
                on_click=use_example,
                args=(example,),
            )

    if search_clicked or query:
        if not query.strip():
            st.warning("Type something to search for.")
        else:
            try:
                with st.spinner("Embedding your query and searching…"):
                    results = fetch_search_results(query.strip(), limit=5, source=source)
            except requests.exceptions.Timeout:
                st.error("The search took too long to respond. Please try again.")
            except requests.exceptions.ConnectionError:
                st.error(WAKING_UP_MESSAGE)
            except requests.exceptions.HTTPError as e:
                status = e.response.status_code if e.response is not None else None
                st.error(http_error_message(status))
            except requests.exceptions.RequestException:
                st.error("Something went wrong while searching. Please try again.")
            else:
                if not results:
                    st.info("No relevant articles found")
                else:
                    st.markdown(
                        f'<div class="section-label">{len(results)} result'
                        f'{"s" if len(results) != 1 else ""}</div>',
                        unsafe_allow_html=True,
                    )
                    for r in results:
                        score_pct = max(0.0, min(1.0, r["similarity"])) * 100
                        # .get(): older API deployments don't return "source"
                        source_label = esc(r.get("source") or "unknown")
                        st.markdown(
                            f"""
                            <div class="result-card">
                                <div class="result-title">
                                    <a href="{safe_url(r['url'])}" target="_blank">{esc(r['title'])}</a>
                                </div>
                                <div class="result-snippet">{snippet(r['chunk_content'])}…</div>
                                <span class="score-badge">{score_pct:.1f}% match</span>
                                <span class="source-badge">{source_label}</span>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

with tab_ask:
    col1, col2 = st.columns([5, 1])
    with col1:
        question = st.text_input(
            "Ask",
            placeholder="Ask a question… e.g. \"What is Pion and what does it do?\"",
            label_visibility="collapsed",
        )
    with col2:
        ask_clicked = st.button("Ask", use_container_width=True, key="ask_button")

    if ask_clicked or question:
        if not question.strip():
            st.warning("Type a question to ask.")
        else:
            try:
                with st.spinner("Retrieving evidence and generating a grounded answer…"):
                    result = fetch_ask_answer(question.strip(), limit=5)
            except requests.exceptions.Timeout:
                st.error("The answer took too long to generate. Please try again.")
            except requests.exceptions.ConnectionError:
                st.error(WAKING_UP_MESSAGE)
            except requests.exceptions.HTTPError as e:
                status = e.response.status_code if e.response is not None else None
                st.error(http_error_message(status))
            except requests.exceptions.RequestException:
                st.error("Something went wrong while asking. Please try again.")
            else:
                supported = result.get("supported", False)
                badge_class = "yes" if supported else "no"
                badge_text = "Grounded" if supported else "Not grounded"
                box_class = "" if supported else "unsupported"
                st.markdown(
                    f"""
                    <div class="answer-box {box_class}">
                        <div class="answer-text">{esc(result['answer'])}</div>
                        <span class="supported-badge {badge_class}">{badge_text}</span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                citations = result.get("citations", [])
                if citations:
                    st.markdown(
                        f'<div class="section-label">{len(citations)} citation'
                        f'{"s" if len(citations) != 1 else ""}</div>',
                        unsafe_allow_html=True,
                    )
                    for i, c in enumerate(citations, start=1):
                        st.markdown(
                            f"""
                            <div class="result-card">
                                <div class="result-title">
                                    <span class="citation-label">[{i}]</span>
                                    <a href="{safe_url(c['url'])}" target="_blank">{esc(c['title'])}</a>
                                </div>
                                <div class="result-snippet">{snippet(c['chunk_content'])}…</div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
