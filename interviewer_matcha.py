import re
import time
from pathlib import Path

import streamlit as st

from admin import render as render_admin
from find_answers import render as render_find_answers
from import_notes import render as render_import_notes
from interview import render as render_interview
from legacy_keeper_common import (
    API_KEY,
    DATA_DIR,
    capture_statistics,
    load_json,
    pending_publication_articles,
)


st.set_page_config(page_title="Legacy Keeper", layout="wide")
APP_LAST_UPDATED = "December 8, 2026"
WELCOME_AUTO_ADVANCE_SECONDS = 10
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
      font-size: 100%;
    }
    [data-testid="stAppViewContainer"] {
      background:
        radial-gradient(ellipse at 12% 0%, rgba(197, 214, 231, 0.62), transparent 42%),
        linear-gradient(145deg, #e8eef4 0%, #dce6ef 54%, #e9eff5 100%);
      background-attachment: fixed;
    }
    [data-testid="stHeader"] {
      background: rgba(231, 237, 243, 0.94);
      border-bottom: 1px solid #ccd8e2;
    }
    [data-testid="stSidebar"] {
      background: #e2eaf2;
      border-right: 1px solid #cbd7e1;
    }
    section.main > div.block-container {
      max-width: 1280px;
      padding-top: 2rem;
      padding-bottom: 4rem;
    }
    [data-testid="stMainBlockContainer"]:has([class*="st-key-employee_question_input"]) {
      padding-top: 4.5rem !important;
      padding-bottom: 0 !important;
    }
    h1, h2, h3 {
      color: #1c3447;
      letter-spacing: -0.025em;
    }
    [data-testid="stVerticalBlockBorderWrapper"] {
      border-radius: 1rem;
      border-color: #cbd7e1;
      background-color: rgba(235, 240, 245, 0.78);
      box-shadow: 0 8px 24px rgba(36, 63, 84, 0.07);
    }
    [data-testid="stButton"] button,
    [data-testid="stDownloadButton"] button {
      min-height: 2.7rem;
      border-radius: 0.8rem;
      font-weight: 600;
      transition: transform 120ms ease, box-shadow 120ms ease;
    }
    [data-testid="stButton"] button:hover,
    [data-testid="stDownloadButton"] button:hover {
      transform: translateY(-1px);
      box-shadow: 0 5px 14px rgba(36, 63, 84, 0.14);
    }
    [data-testid="stDialog"] [data-testid="stButton"] button {
      background-color: #3b6f93;
      border-color: #3b6f93;
      color: #ffffff;
    }
    [data-testid="stDialog"] [data-testid="stButton"] button:hover {
      background-color: #2f5a79;
      border-color: #2f5a79;
      color: #ffffff;
    }
    .st-key-help-user-guide button,
    .st-key-help-technical-guide button {
      background-color: #e5ecf3;
      border-color: #c5d2de;
      color: #27455b;
    }
    .st-key-help-user-guide button:hover,
    .st-key-help-technical-guide button:hover {
      background-color: #d8e4ee;
      border-color: #9eb4c6;
      color: #1c3447;
    }
    .st-key-sidebar-admin {
      position: fixed;
      top: 0.5rem;
      left: 3.25rem;
      z-index: 1000001;
      width: max-content;
      opacity: 0;
      transition: opacity 0.15s ease-in-out;
    }
    .st-key-sidebar-admin:hover,
    .st-key-sidebar-admin:focus-within {
      opacity: 1;
    }
    .st-key-sidebar-admin button {
      background: #eaf0f5;
      border: 1px solid #c4d2de;
      border-radius: 999px;
      color: #27455b;
      box-shadow: 0 5px 18px rgba(36, 63, 84, 0.16);
    }
    .st-key-home-capture button,
    .st-key-home-find button,
    .st-key-home-import button,
    .st-key-start-open-topic-interview button {
      background-color: #3b6f93;
      border-color: #3b6f93;
      color: #ffffff;
    }
    .st-key-home-capture button:hover,
    .st-key-home-find button:hover,
    .st-key-home-import button:hover,
    .st-key-start-open-topic-interview button:hover {
      background-color: #2f5a79;
      border-color: #2f5a79;
      color: #ffffff;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.fragment(run_every="1s")
def welcome_dialog_controls():
    elapsed = time.monotonic() - st.session_state.welcome_dialog_started_at
    remaining = max(0, WELCOME_AUTO_ADVANCE_SECONDS - int(elapsed))
    if remaining == 0:
        st.session_state.show_welcome = False
        st.session_state.pop("welcome_dialog_started_at", None)
        st.rerun()
    unit = "second" if remaining == 1 else "seconds"
    button_label = (
        f"Click OK to continue or this page will advance in {remaining} {unit}"
    )
    if st.button(
        button_label,
        type="primary",
        width="stretch",
        key="welcome-dialog-continue",
    ):
        st.session_state.show_welcome = False
        st.session_state.pop("welcome_dialog_started_at", None)
        st.rerun()


@st.dialog(" ", width="large", dismissible=False)
def welcome_dialog():
    st.session_state.setdefault("welcome_dialog_started_at", time.monotonic())
    st.markdown(
        """
        <style>
        [data-testid="stDialog"] [data-testid="stHeading"],
        [data-testid="stDialog"] h2 {
          display: none;
        }
        [data-testid="stDialog"] {
          width: min(760px, 96vh, 90vw) !important;
          max-width: min(760px, 96vh, 90vw) !important;
          height: min(760px, 96vh, 90vw) !important;
          max-height: min(760px, 96vh, 90vw) !important;
          inset: 0 !important;
          margin: auto !important;
          overflow-y: auto;
        }
        [data-testid="stDialog"] [data-testid="stVerticalBlock"] {
          gap: 0.4rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    splash_path = (
        Path(__file__).resolve().parent / "assets" / "legacy_keeper_splash.webp"
    )
    st.image(load_image(splash_path), width=400)
    st.markdown(
        "Capture retiring colleagues' experience and practical knowledge for "
        "successors. **How it works:** Interview, review notes, then publish "
        "approved knowledge."
    )
    st.warning(
        "Do not enter patient names, sensitive personal information, or credentials. "
        "Interview answers and recent Find Answers context are sent to your "
        "configured MatchaOS API for processing. Notes stay local until you publish."
    )
    st.caption(f"Last updated: {APP_LAST_UPDATED}")
    welcome_dialog_controls()


@st.dialog("Legacy Keeper documentation", width="large")
def documentation_dialog(title, markdown):
    st.subheader(title)
    st.markdown(markdown)


if st.session_state.show_welcome:
    welcome_dialog()
    st.stop()

with st.sidebar:
    guide_to_open = None
    with st.expander("Help & documentation", expanded=True):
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

if st.button("Administration", key="sidebar-admin"):
    st.session_state.app_area = "admin"
    st.rerun()

if guide_to_open:
    guide_title, guide_filename = guide_to_open
    guide_path = Path(__file__).resolve().parent / guide_filename
    if not guide_path.is_file():
        st.error(f"Documentation file not found: {guide_filename}")
    else:
        guide_text = guide_path.read_text(encoding="utf-8")
        guide_text = re.sub(r"\[([^\]]+)\]\(\./[^)]+\.md\)", r"\1", guide_text)
        documentation_dialog(guide_title, guide_text)

if st.session_state.app_area == "admin":
    render_admin()
    st.stop()

if not API_KEY or API_KEY.startswith("${"):
    st.error("MATCHAOS_API_KEY is not configured in your .env file.")
    st.stop()

if st.session_state.app_area == "publication_queue":
    if not st.session_state.get("admin_authenticated", False):
        st.session_state.app_area = "home"
        st.rerun()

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
    with st.container(border=True):
        intro_col, image_col = st.columns(
            [1.2, 0.8], vertical_alignment="center", gap="large"
        )
        with intro_col:
            st.caption("LEGACY KEEPER  ·  KNOWLEDGE TRANSFER")
            st.subheader("Keep experience moving forward.")
            st.write(
                "Capture the decisions, lessons, and practical details that help "
                "the next person do the work with confidence."
            )
            capture_col, search_col, import_col = st.columns(3)
            with capture_col:
                if st.button(
                    "Capture Knowledge",
                    type="primary",
                    use_container_width=True,
                    key="home-capture",
                ):
                    st.session_state.app_area = "capture"
                    st.rerun()
            with search_col:
                if st.button(
                    "Find Answers",
                    type="secondary",
                    use_container_width=True,
                    key="home-find",
                ):
                    st.session_state.app_area = "find"
                    st.rerun()
            with import_col:
                if st.button(
                    "Import notes",
                    type="secondary",
                    use_container_width=True,
                    key="home-import",
                    help="Import someone's typed notes (.txt, .md, .docx or .pdf) — no interview needed.",
                ):
                    st.session_state.app_area = "import"
                    st.rerun()
        with image_col:
            st.image(load_image(home_image_path), use_container_width=True)

    statistics = capture_statistics()
    if st.session_state.get("admin_authenticated", False):
        heading_col, queue_col = st.columns(
            [1, 1], vertical_alignment="center"
        )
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
    else:
        st.markdown("**Knowledge capture at a glance**")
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
                            "range": ["#00A6A6", "#F07832", "#4169E1"],
                        },
                        "legend": None,
                    },
                    "tooltip": [
                        {"field": "Metric", "type": "nominal", "title": None},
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
                    "mark": {
                        "type": "arc",
                        "outerRadius": 110,
                        "stroke": "#E5ECF3",
                        "strokeWidth": 2,
                    },
                    "encoding": {
                        "theta": {"field": "Topics", "type": "quantitative"},
                        "color": {
                            "field": "Person",
                            "type": "nominal",
                            "scale": {
                                "range": [
                                    "#2563EB",
                                    "#F97316",
                                    "#16A34A",
                                    "#EF4444",
                                    "#EAB308",
                                    "#06B6D4",
                                    "#0F766E",
                                    "#EA580C",
                                    "#65A30D",
                                    "#DB2777",
                                ]
                            },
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
elif st.session_state.app_area == "import":
    render_import_notes()
else:
    st.session_state.app_area = "home"
    st.rerun()
