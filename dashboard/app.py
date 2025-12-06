import streamlit as st
import pandas as pd
import sqlite3
import os
import sys
import importlib.util
from pathlib import Path
from datetime import datetime

# Try to import plotly, fallback to None if not available
try:
    import plotly.express as px
    import plotly.graph_objects as go
    PLOTLY_AVAILABLE = True
except ImportError:
    PLOTLY_AVAILABLE = False

# =========================================================
# Dynamic Import Fix for Streamlit (Local Paths)
# =========================================================
root_path = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if root_path not in sys.path:
    sys.path.append(root_path)

spec_db = importlib.util.spec_from_file_location("db", os.path.join(root_path, "app", "db.py"))
db = importlib.util.module_from_spec(spec_db)
spec_db.loader.exec_module(db)

spec_gmail = importlib.util.spec_from_file_location("gmail_reader", os.path.join(root_path, "app", "gmail_reader.py"))
gmail_reader = importlib.util.module_from_spec(spec_gmail)
spec_gmail.loader.exec_module(gmail_reader)

spec_status = importlib.util.spec_from_file_location("status_detector", os.path.join(root_path, "app", "status_detector.py"))
status_detector = importlib.util.module_from_spec(spec_status)
spec_status.loader.exec_module(status_detector)

spec_resume = importlib.util.spec_from_file_location("resume_generator", os.path.join(root_path, "app", "resume_generator.py"))
resume_generator = importlib.util.module_from_spec(spec_resume)
spec_resume.loader.exec_module(resume_generator)

SQLiteHelper = db.SQLiteHelper
fetch_application_emails = gmail_reader.fetch_application_emails
get_status_color = status_detector.get_status_color
get_status_emoji = status_detector.get_status_emoji

# =========================================================
# Streamlit Dashboard
# =========================================================
st.set_page_config(
    page_title="AI Job Application Assistant",
    layout="wide",
    page_icon="💼",
    initial_sidebar_state="expanded"
)

st.title("💼 AI Job Application Assistant")

# Initialize DB
database = SQLiteHelper()

# =========================================================
# Sidebar Controls
# =========================================================
st.sidebar.header("⚙️ Controls")
st.sidebar.markdown("---")

if st.sidebar.button("📬 Fetch from Gmail", use_container_width=True, type="primary"):
    with st.sidebar:
        with st.spinner("Fetching job applications from Gmail..."):
            emails = fetch_application_emails(100)
            database.insert_bulk_applications(emails)
    st.sidebar.success("✅ Gmail fetch complete — saved to database!")
    st.rerun()

st.sidebar.markdown("---")

# Load Data
conn = sqlite3.connect(database.db_path)
df = pd.read_sql_query("SELECT * FROM applications ORDER BY date_applied DESC", conn)
conn.close()

# Mass Delete Section
st.sidebar.markdown("### ⚠️ Danger Zone")
st.sidebar.markdown("---")

# Use session state to handle confirmation
if 'confirm_delete_all' not in st.session_state:
    st.session_state.confirm_delete_all = False

if not df.empty:
    if not st.session_state.confirm_delete_all:
        if st.sidebar.button("🗑️ Delete All Applications", use_container_width=True, type="secondary"):
            st.session_state.confirm_delete_all = True
            st.rerun()
    else:
        st.sidebar.warning("⚠️ This will delete ALL applications!")
        st.sidebar.markdown(f"**Total to delete: {len(df)} applications**")
        
        col1, col2 = st.sidebar.columns(2)
        with col1:
            if st.button("✅ Confirm", use_container_width=True, type="primary"):
                deleted_count = database.delete_all_applications()
                st.session_state.confirm_delete_all = False
                st.sidebar.success(f"✅ Deleted {deleted_count} applications!")
                st.rerun()
        with col2:
            if st.button("❌ Cancel", use_container_width=True):
                st.session_state.confirm_delete_all = False
                st.rerun()
else:
    st.sidebar.info("No applications to delete")

st.sidebar.markdown("---")
st.sidebar.markdown("### 📊 Quick Stats")

# Sidebar stats
if not df.empty:
    total = len(df)
    applied = len(df[df["status"] == "Applied"])
    rejected = len(df[df["status"] == "Rejected"])
    
    st.sidebar.metric("Total Applications", total)
    st.sidebar.metric("📝 Applied", applied)
    st.sidebar.metric("❌ Rejected", rejected)
else:
    st.sidebar.info("No applications yet")

# =========================================================
# Main Content with Tabs
# =========================================================
tab1, tab2 = st.tabs(["📊 Applications Dashboard", "📝 Resume & Cover Letter Generator"])

# =========================================================
# TAB 1: Applications Dashboard
# =========================================================
with tab1:
    if df.empty:
        st.info("👋 Welcome! Click '📬 Fetch from Gmail' in the sidebar to start importing your job applications.")
        st.markdown("""
        ### 🚀 Features:
        - **Automatic Status Detection**: AI detects Rejection emails (defaults to Applied for confirmations)
        - **Smart Deduplication**: Prevents duplicate entries from LinkedIn + Company emails
        - **Source Tracking**: Identifies LinkedIn, Indeed, ATS systems, and direct company emails
        - **Visual Analytics**: Charts and color-coded status tags
        """)
    else:
        # =========================================================
        # Summary Metrics (Top Section)
        # =========================================================
        st.subheader("📊 Overview")
        
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            st.metric("Total Applications", len(df))
        
        with col2:
            recent_date = df["date_applied"].max() if not df.empty else "N/A"
            st.metric("Most Recent", recent_date if recent_date != "N/A" else "N/A")
        
        with col3:
            unique_companies = df["company"].nunique()
            st.metric("Unique Companies", unique_companies)
        
        with col4:
            unique_sources = df["source"].nunique()
            st.metric("Unique Sources", unique_sources)
        
        st.markdown("---")
        
        # =========================================================
        # Status Breakdown with Color Tags
        # =========================================================
        st.subheader("📈 Status Breakdown")
        
        status_counts = df["status"].value_counts()
        status_colors = {
            "Applied": "#808080",
            "Rejected": "#d62728",
        }
        
        col1, col2 = st.columns([2, 1])
        
        with col1:
            # Status bar chart
            if not status_counts.empty:
                if PLOTLY_AVAILABLE:
                    fig_status = px.bar(
                        x=status_counts.index,
                        y=status_counts.values,
                        labels={"x": "Status", "y": "Count"},
                        color=status_counts.index,
                        color_discrete_map=status_colors,
                        title="Applications by Status"
                    )
                    fig_status.update_layout(showlegend=False, height=300)
                    st.plotly_chart(fig_status, use_container_width=True)
                else:
                    # Fallback: simple bar chart using streamlit
                    st.bar_chart(status_counts)
        
        with col2:
            st.markdown("### Status Distribution")
            for status in ["Applied", "Rejected"]:
                count = status_counts.get(status, 0)
                if count > 0:
                    emoji = get_status_emoji(status)
                    color = get_status_color(status)
                    percentage = (count / len(df)) * 100
                    st.markdown(
                        f"""
                        <div style="background-color: {color}20; padding: 10px; border-radius: 5px; margin: 5px 0;">
                            <strong>{emoji} {status}:</strong> {count} ({percentage:.1f}%)
                        </div>
                        """,
                        unsafe_allow_html=True
                    )
        
        st.markdown("---")
        
        # =========================================================
        # Source Breakdown Visualization
        # =========================================================
        st.subheader("🌐 Source Breakdown")
        
        source_counts = df["source"].value_counts()
        
        col1, col2 = st.columns([1, 1])
        
        with col1:
            # Pie chart for sources
            if not source_counts.empty:
                if PLOTLY_AVAILABLE:
                    fig_source = px.pie(
                        values=source_counts.values,
                        names=source_counts.index,
                        title="Applications by Source"
                    )
                    fig_source.update_layout(height=400)
                    st.plotly_chart(fig_source, use_container_width=True)
                else:
                    # Fallback: simple bar chart
                    st.bar_chart(source_counts)
        
        with col2:
            st.markdown("### Source Details")
            for source, count in source_counts.items():
                percentage = (count / len(df)) * 100
                st.markdown(f"**{source}**: {count} ({percentage:.1f}%)")
        
        st.markdown("---")
        
        # =========================================================
        # Job Applications Table
        # =========================================================
        st.subheader("📂 Job Applications")
        
        # Search & Filter Controls
        col1, col2 = st.columns([2, 1])
        
        with col1:
            search_query = st.text_input("🔍 Search by company or position", "")
        
        with col2:
            status_filter = st.selectbox(
                "Filter by status",
                ["All", "Applied", "Rejected"],
                index=0,
            )
        
        # Apply filters
        df_filtered = df.copy()
        if search_query:
            df_filtered = df_filtered[
                df_filtered["company"].str.contains(search_query, case=False, na=False)
                | df_filtered["position"].str.contains(search_query, case=False, na=False)
            ]
        if status_filter != "All":
            df_filtered = df_filtered[df_filtered["status"] == status_filter]
        
        # Display results with color-coded status
        if not df_filtered.empty:
            # Create a styled dataframe
            display_columns = ["id", "company", "position", "date_applied", "source", "status"]
            if "description" in df_filtered.columns:
                display_columns.append("description")
            
            display_df = df_filtered[display_columns].copy()
            
            # Add emoji column for status
            display_df["status_display"] = display_df["status"].apply(
                lambda x: f"{get_status_emoji(x)} {x}"
            )
            display_df = display_df.drop(columns=["status"])
            display_df = display_df.rename(columns={"status_display": "status"})
            
            # Truncate description if too long
            if "description" in display_df.columns:
                display_df["description"] = display_df["description"].apply(
                    lambda x: (x[:100] + "...") if x and len(str(x)) > 100 else (x or "")
                )
            
            # Reorder columns
            if "description" in display_df.columns:
                display_df = display_df[["id", "company", "position", "status", "date_applied", "source", "description"]]
            else:
                display_df = display_df[["id", "company", "position", "status", "date_applied", "source"]]
            
            st.dataframe(display_df, use_container_width=True, hide_index=True)
            
            st.caption(f"Showing {len(df_filtered)} of {len(df)} applications")
        else:
            st.info("No applications match your filters.")
        
        st.markdown("---")
        
        # =========================================================
        # Delete Applications
        # =========================================================
        st.markdown("### 🗑️ Delete Applications")
        if not df_filtered.empty:
            # Create a list of application IDs with descriptive labels
            app_options = [
                f"ID {row['id']}: {row['company']} - {row['position']}"
                for _, row in df_filtered.iterrows()
            ]
            app_ids_dict = {
                f"ID {row['id']}: {row['company']} - {row['position']}": row['id']
                for _, row in df_filtered.iterrows()
            }
            
            selected_apps = st.multiselect(
                "Select applications to delete",
                options=app_options,
                help="Select one or more applications to delete from the database"
            )
            
            if selected_apps:
                # Extract IDs from selected options
                selected_ids = [app_ids_dict[app] for app in selected_apps]
                
                # Show confirmation
                st.warning(f"⚠️ You are about to delete {len(selected_ids)} application(s). This action cannot be undone.")
                
                col1, col2 = st.columns(2)
                with col1:
                    if st.button("🗑️ Delete Selected", type="primary", use_container_width=True):
                        deleted_count = database.delete_applications(selected_ids)
                        if deleted_count > 0:
                            st.success(f"✅ Successfully deleted {deleted_count} application(s)!")
                            st.rerun()  # Refresh the dashboard
                with col2:
                    if st.button("❌ Cancel", use_container_width=True):
                        st.rerun()  # Clear selection
        else:
            st.info("No applications available to delete.")
        
        st.markdown("---")
        
        # =========================================================
        # Update Status
        # =========================================================
        st.markdown("### ✏️ Update Application Status")
        if not df_filtered.empty:
            col1, col2 = st.columns(2)
            with col1:
                app_id = st.number_input("Enter Application ID", min_value=1, step=1, value=1)
            with col2:
                new_status = st.selectbox("Select new status", ["Applied", "Rejected"])
            
            if st.button("Update Status", type="primary", use_container_width=True):
                # Verify ID exists
                if app_id in df["id"].values:
                    database.update_status(app_id, new_status)
                    st.success(f"✅ Status for ID {app_id} updated to {new_status}")
                    st.rerun()
                else:
                    st.error(f"❌ Application ID {app_id} not found!")

# =========================================================
# TAB 2: Resume & Cover Letter Generator
# =========================================================
with tab2:
    st.header("📝 Resume & Cover Letter Generator")
    st.markdown("""
    **How it works:**
    1. 📤 Upload your base resume (TXT, DOCX, or PDF) - text will be extracted automatically
    2. ✏️ Edit the extracted content if needed
    3. 💾 Save your base resume
    4. 📋 Paste a job description
    5. ✨ Generate a tailored resume or cover letter
    """)
    
    # Initialize session state
    if 'base_resume' not in st.session_state:
        st.session_state.base_resume = resume_generator.load_base_resume()
    
    # =========================================================
    # Base Resume Management
    # =========================================================
    st.subheader("📄 Base Resume")
    
    # Handle file upload (must be at top level, not in button handler)
    uploaded_file = st.file_uploader(
        "📤 Upload Resume File",
        type=['txt', 'docx', 'pdf'],
        key="resume_upload",
        help="Upload your resume in TXT, DOCX, or PDF format. Text will be extracted and saved as your base resume."
    )
    
    if uploaded_file is not None:
        try:
            with st.spinner(f"📄 Processing {uploaded_file.name}..."):
                file_bytes = uploaded_file.read()
                file_extension = uploaded_file.name.split('.')[-1].lower() if '.' in uploaded_file.name else ''
                
                # Extract text based on file type
                content = ""
                if file_extension == 'txt':
                    content = file_bytes.decode("utf-8")
                elif file_extension == 'docx':
                    try:
                        with st.spinner("Extracting text from DOCX..."):
                            content = resume_generator.extract_text_from_docx(file_bytes)
                    except ImportError as e:
                        st.error(f"❌ {str(e)}")
                        st.stop()
                elif file_extension == 'pdf':
                    try:
                        with st.spinner("Extracting text from PDF (this may take a moment)..."):
                            content = resume_generator.extract_text_from_pdf(file_bytes)
                    except ImportError as e:
                        st.error(f"❌ {str(e)}")
                        st.info("💡 Install PDF library with: `pip install PyPDF2` or `pip install pdfplumber`")
                        st.stop()
                else:
                    st.error(f"❌ Unsupported file type: {file_extension}")
                    st.stop()
            
            if not content.strip():
                st.error("❌ Could not extract text from uploaded file. File may be empty or corrupted.")
            else:
                # Additional cleanup for better readability
                import re
                # Remove excessive whitespace but preserve structure
                content = re.sub(r'[ \t]+', ' ', content)  # Multiple spaces to single
                content = re.sub(r'\n{3,}', '\n\n', content)  # Max 2 consecutive newlines
                content = content.strip()
                
                # Save to file
                if resume_generator.save_base_resume(content):
                    # Update session state
                    st.session_state.base_resume = content
                    
                    # Show confirmation
                    st.success(f"✅ Resume uploaded and saved successfully!")
                    st.info(f"📊 **File Stats:**\n- Format: {file_extension.upper()}\n- Size: {len(content)} characters\n- Lines: {len(content.splitlines())}\n- File: {uploaded_file.name}")
                    
                    # Show preview with better formatting
                    st.markdown("#### ✅ Extraction Complete!")
                    with st.expander("👁️ Preview Extracted Resume Content", expanded=False):
                        # Show first 2000 characters for better preview
                        preview = content[:2000] + ("..." if len(content) > 2000 else "")
                        st.text_area(
                            "Extracted text preview:", 
                            preview, 
                            height=200, 
                            key="preview_text", 
                            disabled=True
                        )
                        if len(content) > 2000:
                            st.caption(f"Showing first 2000 of {len(content)} characters.")
                    
                    st.info("💡 **The full extracted content is now loaded in the editor below. Scroll down to see and edit it.**")
                    
                    # Force rerun to update the editor
                    st.rerun()
                else:
                    st.error("❌ Failed to save resume file. Please check file permissions.")
        except UnicodeDecodeError:
            st.error("❌ Error: Could not decode file. Please ensure the file is in a supported format (TXT, DOCX, or PDF).")
        except Exception as e:
            st.error(f"❌ Error processing file: {str(e)}")
            st.exception(e)
    
    col1, col2 = st.columns([3, 1])
    
    with col1:
        # Get current saved content for comparison
        saved_content = resume_generator.load_base_resume()
        
        # Use saved content if session state is empty
        if not st.session_state.base_resume and saved_content:
            st.session_state.base_resume = saved_content
        
        # Show editor with better height and help text
        st.markdown("### ✏️ Resume Editor")
        st.caption("💡 Edit your resume content below. Changes are saved when you click 'Save Base Resume'.")
        
        # Ensure we have content to display - prioritize session state (most recent)
        if st.session_state.base_resume:
            editor_value = st.session_state.base_resume
        elif saved_content:
            editor_value = saved_content
            st.session_state.base_resume = saved_content
        else:
            editor_value = ""
        
        base_resume_text = st.text_area(
            "Edit your base resume content",
            value=editor_value,
            height=400,
            key="base_resume_editor",
            help="This is your base resume. Edit it here, then save. It will be used to generate tailored resumes and cover letters.",
            label_visibility="visible"
        )
        
        # Sync session state with editor (editor is source of truth)
        if base_resume_text != st.session_state.base_resume:
            st.session_state.base_resume = base_resume_text
        
        # Show current saved status
        if saved_content:
            if saved_content == base_resume_text:
                st.success(f"✅ Base resume is saved ({len(saved_content)} characters)")
            elif base_resume_text != saved_content:
                st.warning("⚠️ You have unsaved changes. Click 'Save Base Resume' to save.")
        else:
            if base_resume_text.strip():
                st.info("💡 Click 'Save Base Resume' to save your resume")
            else:
                st.info("💡 Upload a resume file or paste your resume content above")
    
    with col2:
        st.markdown("### Actions")
        
        # Save button
        if st.button("💾 Save Base Resume", use_container_width=True, type="primary"):
            if base_resume_text.strip():
                if resume_generator.save_base_resume(base_resume_text):
                    st.session_state.base_resume = base_resume_text
                    st.success("✅ Base resume saved successfully!")
                    st.info(f"📊 Saved: {len(base_resume_text)} characters, {len(base_resume_text.splitlines())} lines")
                    st.rerun()
                else:
                    st.error("❌ Failed to save resume. Please check file permissions.")
            else:
                st.error("❌ Cannot save empty resume!")
        
        # Reload button
        if st.button("🔄 Reload from File", use_container_width=True):
            loaded = resume_generator.load_base_resume()
            if loaded:
                st.session_state.base_resume = loaded
                st.success("✅ Base resume reloaded from file!")
                st.rerun()
            else:
                st.warning("⚠️ No saved resume found. Upload or paste a resume first.")
        
        st.markdown("---")
        
        # Show file info
        if saved_content:
            st.markdown("### 📄 Saved Resume")
            st.caption(f"**Size:** {len(saved_content)} characters")
            st.caption(f"**Lines:** {len(saved_content.splitlines())}")
            
            # Preview first few lines
            preview_lines = saved_content.splitlines()[:5]
            if preview_lines:
                st.markdown("**Preview:**")
                for line in preview_lines:
                    if line.strip():
                        st.text(line[:50] + ("..." if len(line) > 50 else ""))
        else:
            st.markdown("### 📄 Saved Resume")
            st.info("No resume saved yet")
    
    st.markdown("---")
    
    # =========================================================
    # Document Generation
    # =========================================================
    st.subheader("🎯 Generate Tailored Document")
    
    col1, col2 = st.columns(2)
    
    with col1:
        doc_type = st.radio(
            "Select document type",
            ["Resume", "Cover Letter"],
            horizontal=True
        )
    
    with col2:
        format_type = st.radio(
            "Select format",
            ["DOCX", "PDF"],
            horizontal=True
        ).lower()
    
    st.markdown("### Job Description")
    job_description = st.text_area(
        "Paste the job description here",
        height=200,
        placeholder="Paste the full job description including requirements, responsibilities, and company information..."
    )
    
    company_name = ""
    if doc_type == "Cover Letter":
        company_name = st.text_input("Company Name (optional)", placeholder="Leave empty to auto-detect from job description")
    
    # Generate button
    if st.button("✨ Generate Document", type="primary", use_container_width=True):
        if not base_resume_text.strip():
            st.error("❌ Please provide a base resume first!")
        elif not job_description.strip():
            st.error("❌ Please provide a job description!")
        else:
            with st.spinner(f"Generating {doc_type.lower()}..."):
                try:
                    if doc_type == "Resume":
                        filepath, filename = resume_generator.generate_resume(base_resume_text, job_description, format_type)
                    else:
                        filepath, filename = resume_generator.generate_cover_letter(base_resume_text, job_description, company_name, format_type)
                    
                    st.success(f"✅ {doc_type} generated successfully as {format_type.upper()}!")
                    
                    # Display download link
                    with open(filepath, "rb") as f:
                        file_bytes = f.read()
                    
                    # Determine MIME type
                    if format_type == "pdf":
                        mime_type = "application/pdf"
                    else:
                        mime_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    
                    st.download_button(
                        label=f"📥 Download {doc_type} ({format_type.upper()})",
                        data=file_bytes,
                        file_name=filename,
                        mime=mime_type,
                        use_container_width=True,
                        type="primary"
                    )
                    
                    st.info(f"💡 File saved to: `{filepath}`")
                    
                except ImportError as e:
                    error_msg = str(e)
                    if "python-docx" in error_msg:
                        st.error(f"❌ Missing dependency: {error_msg}")
                        st.info("💡 Install python-docx with: `pip install python-docx`")
                    elif "reportlab" in error_msg:
                        st.error(f"❌ Missing dependency: {error_msg}")
                        st.info("💡 Install reportlab with: `pip install reportlab`")
                    else:
                        st.error(f"❌ Missing dependency: {error_msg}")
                except ValueError as e:
                    error_msg = str(e)
                    if "OPENROUTER_API_KEY" in error_msg or "OPENAI_API_KEY" in error_msg:
                        st.error("❌ **OpenRouter API Key Not Configured**")
                        st.markdown("""
                        **To fix this issue:**
                        
                        1. **Make sure your `.env` file is in the `config/` directory** (`config/.env`)
                        2. **Add your OpenRouter API key** to the file:
                           ```
                           OPENROUTER_API_KEY=your_api_key_here
                           ```
                        3. **Get your API key** from: https://openrouter.ai/keys
                        4. **Restart the Streamlit app** for changes to take effect
                        
                        **Alternative:** Set the environment variable before running:
                        - **Windows PowerShell:** `$env:OPENROUTER_API_KEY="your_api_key_here"`
                        - **Windows CMD:** `set OPENROUTER_API_KEY=your_api_key_here`
                        - **Linux/Mac:** `export OPENROUTER_API_KEY=your_api_key_here`
                        """)
                    else:
                        st.error(f"❌ Error: {error_msg}")
                except Exception as e:
                    error_msg = str(e)
                    if "OPENROUTER_API_KEY" in error_msg or "OPENAI_API_KEY" in error_msg or "api_key" in error_msg.lower():
                        st.error("❌ **OpenRouter API Key Not Configured**")
                        st.markdown("""
                        **To fix this issue:**
                        
                        1. **Make sure your `.env` file is in the `config/` directory** (`config/.env`)
                        2. **Add your OpenRouter API key** to the file:
                           ```
                           OPENROUTER_API_KEY=your_api_key_here
                           ```
                        3. **Get your API key** from: https://openrouter.ai/keys
                        4. **Restart the Streamlit app**
                        """)
                    else:
                        st.error(f"❌ Error generating document: {error_msg}")
                        st.exception(e)
    
    st.markdown("---")
    
    # =========================================================
    # Recent Generated Documents
    # =========================================================
    st.subheader("📁 Recent Generated Documents")
    
    output_dir = resume_generator.OUTPUT_DIR
    if os.path.exists(output_dir):
        files = sorted(
            [f for f in os.listdir(output_dir) if f.endswith(('.docx', '.pdf'))],
            key=lambda x: os.path.getmtime(os.path.join(output_dir, x)),
            reverse=True
        )[:10]  # Show last 10 files
        
        if files:
            for filename in files:
                filepath = os.path.join(output_dir, filename)
                file_size = os.path.getsize(filepath) / 1024  # KB
                mod_time = datetime.fromtimestamp(os.path.getmtime(filepath))
                
                col1, col2, col3 = st.columns([3, 1, 1])
                with col1:
                    st.write(f"📄 **{filename}**")
                with col2:
                    st.write(f"{file_size:.1f} KB")
                with col3:
                    with open(filepath, "rb") as f:
                        # Determine MIME type
                        if filename.endswith('.pdf'):
                            mime_type = "application/pdf"
                        else:
                            mime_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                        
                        st.download_button(
                            "Download",
                            f.read(),
                            file_name=filename,
                            mime=mime_type,
                            key=f"dl_{filename}"
                        )
        else:
            st.info("No documents generated yet.")
    else:
        st.info("Output directory not found. Generate a document to create it.")

# =========================================================
# Footer
# =========================================================
st.markdown("---")
st.caption("🧠 Powered by AI Job Assistant — built with Streamlit + Gmail API + SQLite + python-docx")
