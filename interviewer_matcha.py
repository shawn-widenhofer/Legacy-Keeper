import re
from pathlib import Path

import streamlit as st

from find_answers import render as render_find_answers
from interview import render as render_interview
from legacy_keeper_common import (
    API_KEY,
    DATA_DIR,
    capture_statistics,
    load_json,
    pending_publication_articles,
)


st.set_page_config(page_title="Legacy Keeper", layout="wide")
st.session_state.setdefault("profile", None)
st.session_state.setdefault("session", None)
st.session_state.setdefault("employee_kb_chat", [])
st.session_state.setdefault("show_welcome", True)
st.session_state.setdefault("app_area", "home")
st.session_state.setdefault("capture_view", "Interview")


@st.cache_data
def load_image(path):
    return Path(path).read_bytes()

st.markdown(
    """
    <style>
    html {
      font-size: 95%;
    }
    [data-testid="stDialog"] [data-testid="stButton"] button {
      background-color: #2e7d32;
      border-color: #2e7d32;
      color: #ffffff;
    }
    [data-testid="stDialog"] [data-testid="stButton"] button:hover {
      background-color: #256628;
      border-color: #256628;
      color: #ffffff;
    }
    .st-key-help-user-guide button,
    .st-key-help-technical-guide button {
      background-color: #383392;
      border-color: #383392;
      color: #ffffff;
    }
    .st-key-help-user-guide button:hover,
    .st-key-help-technical-guide button:hover {
      background-color: #241e6a;
      border-color: #241e6a;
      color: #ffffff;
    }
    .st-key-home-capture button,
    .st-key-home-find button,
    .st-key-start-open-topic-interview button {
      background-color: #2e7d32;
      border-color: #2e7d32;
      color: #ffffff;
    }
    .st-key-home-capture button:hover,
    .st-key-home-find button:hover,
    .st-key-start-open-topic-interview button:hover {
      background-color: #256628;
      border-color: #256628;
      color: #ffffff;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.dialog(" ", width="small", dismissible=False)
def welcome_dialog():
    st.markdown(
        """
        <style>
        [data-testid="stDialog"] [data-testid="stHeading"],
        [data-testid="stDialog"] h2 {
          display: none;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    splash_path = Path(__file__).resolve().parent / "assets" / "legacy_keeper_splash.webp"
    st.image(load_image(splash_path), use_container_width=True)
    st.markdown(
        "Capture the experience that keeps work moving forward. "
        "Legacy Keeper helps you interview retiring colleagues, review their "
        "knowledge, and make approved notes available to successors."
    )
    st.markdown(
        "**How it works**\n"
        "1. Capture and review knowledge through a guided retirement interview.\n"
        "2. Publish approved notes so new employees can search for answers."
    )
    st.warning(
        "Do not enter patient names, sensitive personal information, or credentials. "
        "Interview answers are sent to your configured MatchaOS API for processing. "
        "Notes are stored locally and uploaded to MatchaOS only when you publish."
    )
    if st.button("OK", type="primary", use_container_width=True):
        st.session_state.show_welcome = False
        st.rerun()


@st.dialog("Legacy Keeper documentation", width="large")
def documentation_dialog(title, markdown):
    st.subheader(title)
    st.markdown(markdown)


if st.session_state.show_welcome:
    welcome_dialog()
    st.stop()

with st.sidebar:
    guide_to_open = None
    with st.expander("Help & documentation"):
        st.caption("Open a guide in this window.")
        for label, filename, key in (
            ("User Guide", "USER_GUIDE.md", "help-user-guide"),
            ("Technical Guide", "TECHNICAL_GUIDE.md", "help-technical-guide"),
        ):
            if st.button(
                label,
                use_container_width=True,
                key=key,
            ):
                guide_to_open = (label, filename)

if guide_to_open:
    guide_title, guide_filename = guide_to_open
    guide_path = Path(__file__).resolve().parent / guide_filename
    if not guide_path.is_file():
        st.error(f"Documentation file not found: {guide_filename}")
    else:
        guide_text = guide_path.read_text(encoding="utf-8")
        guide_text = re.sub(r"\[([^\]]+)\]\(\./[^)]+\.md\)", r"\1", guide_text)
        documentation_dialog(guide_title, guide_text)

if not API_KEY or API_KEY.startswith("${"):
    st.error("MATCHAOS_API_KEY is not configured in your .env file.")
    st.stop()

if st.session_state.app_area == "publication_queue":
    with st.sidebar:
        if st.button("← Main menu"):
            st.session_state.app_area = "home"
            st.rerun()

    st.title("Waiting to be published")
    articles = pending_publication_articles()
    if not articles:
        st.success("There are no notes waiting to be published.")
    else:
        st.caption(
            f"{sum(len(article['notes']) for article in articles)} notes "
            f"across {len(articles)} person/topic articles."
        )
        for article in articles:
            title = f"{article['name']} · {article['topic']}"
            with st.expander(f"{title} · {len(article['notes'])} notes"):
                for note in article["notes"]:
                    review = note.get("review", "pending")
                    st.markdown(f"- **{review.title()}**: {note.get('text', '')}")
                has_pending = any(
                    note.get("review", "pending") == "pending"
                    for note in article["notes"]
                )
                if st.button(
                    "Review notes" if has_pending else "Open publishing page",
                    key=f"publication-queue-{article['profile_key']}-{article['topic']}",
                    disabled=st.session_state.session is not None,
                ):
                    profile = load_json(
                        DATA_DIR / article["profile_key"] / "profile.json", None
                    )
                    if not isinstance(profile, dict):
                        st.error(f"Could not load profile for {article['name']}.")
                    else:
                        st.session_state.profile = profile
                        st.session_state.app_area = "capture"
                        st.session_state.capture_view = (
                            "Review notes" if has_pending else "Publish to Matcha"
                        )
                        st.rerun()
        if st.session_state.session is not None:
            st.info("Pause the active interview before switching to publication review.")
    st.stop()

if st.session_state.app_area == "home":
    home_image_path = (
        Path(__file__).resolve().parent / "assets" / "legacy_keeper_home.webp"
    )
    left_space, image_col, right_space = st.columns([1, 1, 1])
    with image_col:
        st.image(load_image(home_image_path), use_container_width=True)
    capture_col, search_col = st.columns(2)
    with capture_col:
        with st.container(border=True):
            st.subheader("Share your experience")
            st.write(
                "Capture and review knowledge through a guided retirement interview.")
            if st.button(
                "Capture Knowledge",
                type="primary",
                use_container_width=True,
                key="home-capture",
            ):
                st.session_state.app_area = "capture"
                st.rerun()
    with search_col:
        with st.container(border=True):
            st.subheader("Find answers")
            st.write(
                "Search across published knowledge bases for practical answers and sources.")
            if st.button(
                "Find Answers",
                type="primary",
                use_container_width=True,
                key="home-find",
            ):
                st.session_state.app_area = "find"
                st.rerun()
    statistics = capture_statistics()
    heading_col, queue_col = st.columns([1, 1], vertical_alignment="center")
    with heading_col:
        st.markdown("**Knowledge capture at a glance**")
    with queue_col:
        if st.button(
            f"📄 {statistics['notes_waiting_to_publish']} artifacts "
            "waiting for publishing",
            help="Open artifacts waiting for publishing",
            use_container_width=True,
        ):
            st.session_state.app_area = "publication_queue"
            st.rerun()
    bar_col, pie_col = st.columns(2, gap="small")
    with bar_col:
        st.caption("Topics and interviews")
        st.vega_lite_chart(
            {
                "data": {
                    "values": [
                        {
                            "Metric": "Topics discussed",
                            "Count": statistics["topics_discussed"],
                        },
                        {
                            "Metric": "Interviews conducted",
                            "Count": statistics["interviews_conducted"],
                        },
                        {
                            "Metric": "Topic artifacts published to Matcha",
                            "Count": statistics["artifacts_published"],
                        },
                    ]
                },
                "mark": {"type": "bar", "cornerRadiusEnd": 5},
                "encoding": {
                    "x": {
                        "field": "Metric",
                        "type": "nominal",
                        "sort": [
                            "Topics discussed",
                            "Interviews conducted",
                            "Topic artifacts published to Matcha",
                        ],
                        "axis": {"title": None, "labelAngle": 0},
                    },
                    "y": {
                        "field": "Count",
                        "type": "quantitative",
                        "axis": {"title": None, "tickMinStep": 1},
                        "scale": {"domainMin": 0},
                    },
                    "color": {
                        "field": "Metric",
                        "type": "nominal",
                        "scale": {
                            "domain": [
                                "Topics discussed",
                                "Interviews conducted",
                                "Topic artifacts published to Matcha",
                            ],
                            "range": ["#00BBBA", "#FFB547", "#A99BFF"],
                        },
                        "legend": None,
                    },
                    "tooltip": [
                        {"field": "Metric", "type": "nominal"},
                        {"field": "Count", "type": "quantitative"},
                    ],
                },
                "config": {"view": {"stroke": None}},
            },
            use_container_width=True,
            height=240,
        )
    with pie_col:
        st.caption("Topics by person")
        people_data = [
            {
                "Person": item["person"],
                "Topics": item["topic_count"],
            }
            for item in statistics["topics_by_person"]
        ]
        if people_data:
            st.vega_lite_chart(
                {
                    "data": {"values": people_data},
                    "mark": {"type": "arc", "outerRadius": 110},
                    "encoding": {
                        "theta": {"field": "Topics", "type": "quantitative"},
                        "color": {
                            "field": "Person",
                            "type": "nominal",
                            "scale": {"scheme": "category20"},
                            "legend": {"title": "Person", "orient": "bottom"},
                        },
                        "tooltip": [
                            {"field": "Person", "type": "nominal"},
                            {"field": "Topics", "type": "quantitative"},
                        ],
                    },
                    "config": {"view": {"stroke": None}},
                },
                use_container_width=True,
            )
        else:
            st.info("No topics captured yet.")
    st.stop()

if st.session_state.app_area == "capture":
    render_interview()
elif st.session_state.app_area == "find":
    render_find_answers()
else:
    st.session_state.app_area = "home"
    st.rerun()
