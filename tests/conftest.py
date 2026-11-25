"""Test setup: stub `streamlit` before any app module is imported.

legacy_keeper_common imports streamlit at module level (cache_data +
components.declare_component), but the tests below exercise pure logic only
(scrub, validation, rendering, topic keys, score filtering, Q&A fan-out).
The stub makes the import work with no Streamlit installed and no MatchaOS
key. It is test-only; the real app still runs under real Streamlit.
"""
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _make_streamlit_stub():
    st = types.ModuleType("streamlit")

    def cache_data(*dargs, **dkwargs):
        def deco(fn):
            return fn

        # Support @st.cache_data without parentheses (not used, but cheap).
        if dargs and callable(dargs[0]) and not dkwargs:
            return dargs[0]
        return deco

    st.cache_data = cache_data

    class _SessionState(dict):
        def __getattr__(self, name):
            try:
                return self[name]
            except KeyError as exc:
                raise AttributeError(name) from exc

        def __setattr__(self, name, value):
            self[name] = value

    st.session_state = _SessionState()
    # No-op placeholders for anything the UI calls at render time.
    for _name in (
        "set_page_config", "button", "rerun", "stop", "error", "warning",
        "info", "success", "caption", "write", "markdown", "title", "header",
        "subheader", "divider", "selectbox", "text_input", "number_input",
        "checkbox", "radio", "spinner", "chat_message", "data_editor",
        "dataframe", "download_button", "expander", "columns", "container",
        "dialog", "vega_lite_chart", "column_config", "sidebar",
    ):
        setattr(st, _name, lambda *a, **k: None)

    components = types.ModuleType("streamlit.components")
    v1 = types.ModuleType("streamlit.components.v1")
    v1.declare_component = lambda *a, **k: (lambda *a2, **k2: None)
    components.v1 = v1
    st.components = components
    sys.modules["streamlit"] = st
    sys.modules["streamlit.components"] = components
    sys.modules["streamlit.components.v1"] = v1
    return st


_make_streamlit_stub()
