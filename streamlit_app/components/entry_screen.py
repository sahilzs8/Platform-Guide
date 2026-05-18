"""
Entry screen component for user and project ID input
"""
import os
import base64
import streamlit as st
from streamlit_app.utils.validators import validate_user_id, validate_project_id
from streamlit_app.utils.session_state import set_user_credentials


def render_entry_screen() -> None:
    """
    Render the entry screen for user credentials
    """
    # Custom CSS for the 2-column layout and card styling
    st.markdown(
        """
        <style>
        .main-container {
            padding-top: 2rem;
        }
        .hero-title {
            font-size: 3rem;
            font-weight: 800;
            background: -webkit-linear-gradient(45deg, #028080, #5c5cca);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            margin-bottom: 0.5rem;
        }
        .hero-subtitle {
            font-size: 1.2rem;
            color: #555;
            margin-bottom: 2rem;
            line-height: 1.6;
        }
        .feature-list {
            list-style-type: none;
            padding: 0;
            margin-bottom: 2rem;
        }
        .feature-item {
            display: flex;
            align-items: center;
            margin-bottom: 1rem;
            font-size: 1.05rem;
            color: #444;
        }
        .feature-icon {
            margin-right: 12px;
            font-size: 1.2rem;
        }
        
        /* Form Card Styling */
        .login-card {
            background: white;
            padding: 2.5rem;
            border-radius: 16px;
            box-shadow: 0 10px 30px rgba(0, 0, 0, 0.08);
            border: 1px solid rgba(0, 0, 0, 0.05);
        }
        .card-header {
            font-size: 1.5rem;
            font-weight: 600;
            margin-bottom: 1.5rem;
            color: #333;
            text-align: center;
        }
        
        /* Hide sidebar on login page */
        [data-testid="stSidebar"] {
            display: none;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # Zen logo at the top
    logo_path = os.path.abspath(os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "zen-logo-full.svg"))
    
    if os.path.exists(logo_path):
        st.image(logo_path, width=200)
    else:
        # Fallback/Debug info if logo is missing
        st.warning(f"Logo file not found at: {logo_path}")

    # Layout: Left (Info) | Right (Form)
    # Using a ratio to give slightly more space to info, but keeping form compact
    col_info, _, col_form = st.columns([5, 1, 4])

    with col_info:

        # 2. Hero Text
        st.markdown('<div class="hero-title">Chat with Zen AI</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="hero-subtitle">Transform, reconcile, and analyze your data conversations with the power of Zen AI.</div>',
            unsafe_allow_html=True
        )

        # 3. Features
        st.markdown(
            """
            <div class="feature-list">
                <div class="feature-item"><span class="feature-icon">📤</span> Process multiple CSV files</div>
                <div class="feature-item"><span class="feature-icon">⚡️</span> Automated data reconciliation</div>
                <div class="feature-item"><span class="feature-icon">📊</span> Instant insights & visualization</div>
                <div class="feature-item"><span class="feature-icon">💬</span> Natural language data processing</div>
            </div>
            """,
            unsafe_allow_html=True
        )

    with col_form:
        # Form Container (Pseudo-card via container usage, custom styling applied partly via CSS above)
        # Note: Streamlit containers don't support custom classes easily, so we rely on the visual arrangement 
        # structure or wrapping standard elements.
        
        with st.container():     
            st.markdown('<div style="height: 2rem;"></div>', unsafe_allow_html=True) # Spacer for alignment
            
            with st.form("entry_form", border=True):
                st.subheader("Start Session")
                st.caption("Enter your credentials to continue")
                
                st.markdown('<div style="height: 1rem;"></div>', unsafe_allow_html=True)

                user_id = st.text_input(
                    "User ID",
                    placeholder="e.g. user_123",
                    help="Your unique user identifier",
                )

                project_id = st.text_input(
                    "Project ID",
                    placeholder="e.g. proj_marketing_q1",
                    help="Your project identifier",
                )
                
                st.markdown('<div style="height: 1rem;"></div>', unsafe_allow_html=True)

                submitted = st.form_submit_button("Access Workspace", use_container_width=True, type="primary")

                if submitted:
                    # Validate user ID
                    valid_user, user_error = validate_user_id(user_id)
                    if not valid_user:
                        st.error(user_error)
                        return

                    # Validate project ID
                    valid_project, project_error = validate_project_id(project_id)
                    if not valid_project:
                        st.error(project_error)
                        return

                    # Set credentials in session state
                    set_user_credentials(
                        user_id=user_id.strip(), project_id=project_id.strip()
                    )

                    st.success("✅ Credentials verified")
                    st.rerun()

    # Footer
    st.markdown(
        """
        <div style="position: fixed; bottom: 20px; width: 100%; text-align: center; color: #aaa; font-size: 0.8rem;">
            Powered by Zen Statement AI Engine
        </div>
        """,
        unsafe_allow_html=True
    )
