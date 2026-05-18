"""
Main Streamlit application entry point
"""
import streamlit as st
import sys
import os

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streamlit_app.config import APP_TITLE, APP_ICON, PAGE_LAYOUT, API_BASE_URL
from streamlit_app.utils.session_state import (
    initialize_session_state,
    is_logged_in,
    get_user_credentials,
    clear_session,
)
from streamlit_app.components.entry_screen import render_entry_screen
from streamlit_app.components.chat import render_chat_interface
from streamlit_app.components.file_upload import render_file_upload_widget


def configure_page() -> None:
    """
    Configure Streamlit page settings
    """
    st.set_page_config(
        page_title=APP_TITLE,
        page_icon=APP_ICON,
        layout=PAGE_LAYOUT,
        initial_sidebar_state="expanded",
    )

    # Reduce top padding and set up sidebar layout
    st.markdown(
        """
        <style>
            .block-container {
                padding-top: 2rem !important;
                padding-bottom: 2rem !important;
            }
            /* Sidebar layout adjustments */
            [data-testid="stSidebar"] {
                padding-top: 0 !important;
            }
            [data-testid="stSidebarUserContent"] {
                padding-top: 0.5rem !important;
            }
            /* Logout button positioning - applied via JS */
            .logout-btn-fixed {
                position: fixed !important;
                bottom: 1rem !important;
                width: 14rem !important;
                left: 1rem !important;
            }
        </style>
        """,
        unsafe_allow_html=True
    )


def render_sidebar() -> None:
    """
    Render sidebar with user info and controls
    """
    # Only render sidebar if logged in
    if not is_logged_in():
        return

    # Zen logo at the very top - using SVG for crisp rendering
    logo_path = os.path.join(os.path.dirname(__file__), "assets", "zen-logo-full.svg")
    if os.path.exists(logo_path):
        st.sidebar.image(logo_path, width=180)

    # Add spacer to push upload section to middle area
    st.sidebar.markdown("<div style='height: 20vh;'></div>", unsafe_allow_html=True)

    # File upload widget (middle section)
    render_file_upload_widget()

    # Logout button - fixed at bottom
    if st.sidebar.button("Logout", use_container_width=True, key="logout_btn"):
        clear_session()
        st.rerun()

    # JavaScript to position logout button at bottom (runs in iframe, accesses parent)
    import streamlit.components.v1 as components
    with st.sidebar:
        components.html(
            """
            <script>
                function positionLogoutBtn() {
                    const sidebar = window.parent.document.querySelector('[data-testid="stSidebar"]');
                    if (sidebar) {
                        const buttons = sidebar.querySelectorAll('button');
                        buttons.forEach(btn => {
                            if (btn.textContent.trim() === 'Logout') {
                                const container = btn.closest('[data-testid="stButton"]');
                                if (container) {
                                    container.classList.add('logout-btn-fixed');
                                }
                            }
                        });
                    }
                }
                positionLogoutBtn();
                setTimeout(positionLogoutBtn, 100);
                setTimeout(positionLogoutBtn, 300);
            </script>
            """,
            height=0,
        )


def render_main_content() -> None:
    """
    Render main content area based on login state
    """
    if not is_logged_in():
        # Show entry screen if not logged in
        render_entry_screen()
    else:
        # Show chat interface if logged in
        render_chat_interface()


def main() -> None:
    """
    Main application entry point
    """
    # Configure page
    configure_page()

    # Initialize session state
    initialize_session_state()

    # Render sidebar
    render_sidebar()

    # Render main content
    render_main_content()


if __name__ == "__main__":
    main()
