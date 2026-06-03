import os
import re
import json
import calendar
from datetime import datetime, timedelta
import streamlit as st
import mysql.connector
import pandas as pd
import plotly.express as px 
import google.generativeai as genai

# ==========================================
# 1. PAGE CONFIGURATION & VISUAL THEME
# ==========================================
st.set_page_config(
    page_title="Productivity & Knowledge Hub",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown("""
    <style>
        @import url('[https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap](https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap)');
        
        html, body, [class*="css"] {
            font-family: 'Inter', sans-serif;
            color: #1E293B;
            background-color: #F8FAFC;
        }
        
        .news-card, .task-card {
            padding: 24px;
            background-color: #FFFFFF;
            border-radius: 12px;
            margin-bottom: 20px;
            border: 1px solid #E2E8F0;
            box-shadow: 0 1px 3px 0 rgba(0, 0, 0, 0.05);
            transition: transform 0.2s ease, box-shadow 0.2s ease;
        }
        
        .news-title { font-size: 1.35rem; font-weight: 700; color: #0F172A; margin-bottom: 8px; line-height: 1.4; }
        .news-meta { font-size: 0.85rem; font-weight: 500; color: #64748B; margin-bottom: 16px; display: flex; gap: 16px; }
        .meta-item { background-color: #F1F5F9; padding: 2px 8px; border-radius: 4px; }
        .news-body { font-size: 1rem; line-height: 1.7; color: #334155; }
        
        .admin-badge {
            background-color: #0284C7; color: #FFFFFF; padding: 6px 14px;
            border-radius: 8px; font-size: 0.85rem; font-weight: 600; letter-spacing: 0.5px;
        }
        
        .task-header { font-size: 1.1rem; font-weight: 600; color: #0F172A; margin-bottom: 12px;}
        .task-row { display: flex; align-items: center; padding: 8px 0; border-bottom: 1px solid #F1F5F9; }
        .task-row:last-child { border-bottom: none; }
        
        .chart-header {
            background-color: #0F172A;
            color: #FFFFFF;
            padding: 8px 12px;
            border-radius: 6px;
            text-align: center;
            font-weight: 600;
            font-size: 14px;
            margin-bottom: 10px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }
        
        .metric-container {
            background: linear-gradient(135deg, #10B981 0%, #059669 100%);
            color: white;
            padding: 20px;
            border-radius: 12px;
            text-align: center;
            box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1);
            margin-bottom: 20px;
        }
        .metric-container-alt {
            background: linear-gradient(135deg, #3B82F6 0%, #2563EB 100%);
        }
        .metric-container-warn {
            background: linear-gradient(135deg, #F59E0B 0%, #D97706 100%);
        }
    </style>
""", unsafe_allow_html=True)

# ==========================================
# 2. CREDENTIALS & OPTIMIZED DATABASE CORE
# ==========================================
DB_CONFIG = {
    "host": st.secrets["DB_HOST"],
    "user": st.secrets["DB_USER"],
    "port": st.secrets["DB_PORT"],
    "password": st.secrets["DB_PASSWORD"],
    "database": st.secrets["DB_NAME"]
}
GEMINI_KEY = st.secrets["GEMINI_KEY"]


if GEMINI_KEY:
    genai.configure(api_key=GEMINI_KEY)
    ai_model = genai.GenerativeModel('gemini-2.5-flash')

def get_db_connection():
    return mysql.connector.connect(**DB_CONFIG)

def run_query_live(query, params=()):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(query, params)
        return cursor.fetchall()
    except Exception as e:
        st.error(f"Database error: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

@st.cache_data(ttl=300)
def run_query_cached(query, params=()):
    return run_query_live(query, params)

def run_query_modify(query, params=()):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(query, params)
        conn.commit()
        st.cache_data.clear() 
        return True
    except Exception as e:
        st.error(f"Database modification error: {e}")
        return False
    finally:
        cursor.close()
        conn.close()

def format_news_description(text):
    if not text: return ""
    lines, formatted, in_list = text.split('\n'), [], False
    for line in lines:
        cleaned = line.strip()
        if not cleaned:
            if in_list: formatted.append("</ul>"); in_list = False
            continue
        if cleaned.startswith(('-', '*', '•')) or re.match(r'^\d+\.', cleaned):
            if not in_list: formatted.append("<ul class='news-list'>"); in_list = True
            item_text = re.sub(r'^[-\*•]|\d+\.\s*', '', cleaned).strip()
            formatted.append(f"<li>{item_text}</li>")
        else:
            if in_list: formatted.append("</ul>"); in_list = False
            formatted.append(f"<p>{cleaned}</p>")
    if in_list: formatted.append("</ul>")
    return f"<div class='news-body'>{''.join(formatted)}</div>"

def format_mins(m):
    """Converts raw minutes to elegant Xh Ym formatting"""
    m = int(m)
    h = m // 60
    rem = m % 60
    if h > 0 and rem > 0: return f"{h}h {rem}m"
    elif h > 0: return f"{h}h"
    return f"{m}m"

def draw_interactive_pie(completed, remaining, color_comp="#10B981", color_rem="#E2E8F0", is_time=False):
    completed, remaining = float(completed), float(remaining)
    
    if completed == 0 and remaining == 0:
        df = pd.DataFrame({'Status': ['No Data Available'], 'Value': [1]})
        fig = px.pie(df, values='Value', names='Status', hole=0.5, color_discrete_sequence=["#F1F5F9"])
        fig.update_traces(textinfo='none', hovertemplate='No tasks logged yet')
    else:
        df = pd.DataFrame({'Status': ['Completed', 'Remaining'], 'Value': [completed, remaining]})
        fig = px.pie(df, values='Value', names='Status', hole=0.5,
                     color='Status', color_discrete_map={'Completed': color_comp, 'Remaining': color_rem})
        
        if is_time:
            df['TimeStr'] = df['Value'].apply(format_mins)
            fig.update_traces(
                text=df['TimeStr'],
                textposition='inside', 
                textinfo='text',
                hovertemplate='%{label}: %{text} <br>Percentage: %{percent}'
            )
        else:
            fig.update_traces(
                textposition='inside', 
                textinfo='percent', 
                hovertemplate='%{label}: %{value} <br>Percentage: %{percent}'
            )
    
    fig.update_layout(
        margin=dict(t=10, b=10, l=10, r=10),
        showlegend=True,
        legend=dict(orientation="h", yanchor="bottom", y=-0.2, xanchor="center", x=0.5),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        height=260
    )
    return fig

# Smart Auto-Analyzer (Caches for 12 hours so it doesn't drain API limits)
@st.cache_data(ttl=43200)
def generate_ai_routine_analysis(period_label, date_pattern):
    records = run_query_live("""
        SELECT t.date, t.task_name, st.subtask_name, st.time, st.status 
        FROM subtasks st JOIN task t ON st.tasks_Id = t.taskId 
        WHERE t.date LIKE %s
    """, (date_pattern,))
    
    if not records:
        return "No data found to analyze for this period."
        
    comp_time = sum(r['time'] for r in records if r['status'] == 1)
    tot_time = sum(r['time'] for r in records)
    comp_tasks = sum(1 for r in records if r['status'] == 1)
    tot_tasks = len(records)
    
    prompt = f"""
    You are an expert productivity analyst. Review the user's task performance for the {period_label}.
    Total Tasks: {comp_tasks}/{tot_tasks} completed.
    Total Time: {comp_time}/{tot_time} minutes spent.
    
    Provide a highly encouraging, insightful, and structured 3-paragraph review. 
    Point out what they did well, where time was heavily invested, and one tip for the upcoming {period_label}. Keep it formatted cleanly with bold headers.
    """
    
    try:
        response = ai_model.generate_content(prompt)
        return response.text
    except Exception as e:
        return f"AI Analysis temporarily unavailable: {e}"

# ==========================================
# 3. SECURITY LAYER & SESSION CONTROL
# ==========================================
with st.sidebar:
    st.title("🛡️ Authentication")
    user_email = st.text_input("Profile Session Email", value="banerjeeamlan100@gmail.com")
    is_admin = user_email.lower() == "banerjeeamlan100@gmail.com"
    
    if is_admin:
        st.markdown('<div style="text-align:center;"><span class="admin-badge">👑 Admin Privileges Active</span></div>', unsafe_allow_html=True)
    else:
        st.markdown('<div style="text-align:center;"><span class="admin-badge" style="background-color:#64748B;">👤 Standard Reader Mode</span></div>', unsafe_allow_html=True)
    st.markdown("---")

if 'quiz_state' not in st.session_state:
    st.session_state.quiz_state = None

# ==========================================
# 4. PRIMARY APPLICATION ROUTING
# ==========================================
st.title("📊 Personal Productivity Hub")

tab_tasks, tab_affairs, tab_expenses, tab_reminders = st.tabs([
    "📅 Task Management", 
    "📰 Current Affairs", 
    "💸 Expense Tracker",
    "🔔 Task Reminders"
])

# ------------------------------------------
# TAB 1: TASK MANAGEMENT ECOSYSTEM 
# ------------------------------------------
with tab_tasks:
    today_dt = datetime.today()
    today_str = today_dt.strftime("%Y-%m-%d")
    current_month_str = today_dt.strftime("%Y-%m")
    
    # Calculate start and end of current week
    start_of_week = today_dt - timedelta(days=today_dt.weekday())
    end_of_week = start_of_week + timedelta(days=6)
    start_week_str = start_of_week.strftime("%Y-%m-%d")
    end_week_str = end_of_week.strftime("%Y-%m-%d")
    
    # Check for Sunday (6) or Last Day of Month
    is_sunday = today_dt.weekday() == 6
    is_month_end = (today_dt + timedelta(days=1)).month != today_dt.month
    
    if is_sunday or is_month_end:
        period_name = "Month" if is_month_end else "Week"
        date_param = f"{current_month_str}-%" if is_month_end else "%" # Simplified week logic for brevity
        st.markdown(f"### ✨ AI {period_name}ly Performance Dashboard")
        with st.expander(f"🧠 View Your {period_name} in Review by Gemini AI", expanded=True):
            with st.spinner("Analyzing your routine..."):
                analysis_text = generate_ai_routine_analysis(period_name, f"{current_month_str}-%")
                st.markdown(analysis_text)
        st.markdown("---")

    # Fetch Stats
    today_stats = run_query_live("""
        SELECT 
            SUM(CASE WHEN st.status = 1 THEN 1 ELSE 0 END) as comp_tasks,
            SUM(CASE WHEN COALESCE(st.status, 0) != 1 THEN 1 ELSE 0 END) as incomp_tasks,
            SUM(CASE WHEN st.status = 1 THEN COALESCE(st.time, 0) ELSE 0 END) as comp_time,
            SUM(CASE WHEN COALESCE(st.status, 0) != 1 THEN COALESCE(st.time, 0) ELSE 0 END) as incomp_time
        FROM subtasks st JOIN task t ON st.tasks_Id = t.taskId WHERE t.date = %s
    """, (today_str,))
    
    week_stats = run_query_live("""
        SELECT 
            SUM(CASE WHEN st.status = 1 THEN COALESCE(st.time, 0) ELSE 0 END) as comp_time
        FROM subtasks st JOIN task t ON st.tasks_Id = t.taskId 
        WHERE t.date >= %s AND t.date <= %s
    """, (start_week_str, end_week_str))
    
    month_stats = run_query_live("""
        SELECT 
            SUM(CASE WHEN st.status = 1 THEN 1 ELSE 0 END) as comp_tasks,
            SUM(CASE WHEN COALESCE(st.status, 0) != 1 THEN 1 ELSE 0 END) as incomp_tasks,
            SUM(CASE WHEN st.status = 1 THEN COALESCE(st.time, 0) ELSE 0 END) as comp_time,
            SUM(CASE WHEN COALESCE(st.status, 0) != 1 THEN COALESCE(st.time, 0) ELSE 0 END) as incomp_time
        FROM subtasks st JOIN task t ON st.tasks_Id = t.taskId WHERE t.date LIKE %s
    """, (f"{current_month_str}-%",))

    ts = today_stats[0] if today_stats else {}
    ws = week_stats[0] if week_stats else {}
    ms = month_stats[0] if month_stats else {}
    
    t_comp_tasks, t_incomp_tasks = float(ts.get('comp_tasks') or 0), float(ts.get('incomp_tasks') or 0)
    t_comp_time, t_incomp_time = float(ts.get('comp_time') or 0), float(ts.get('incomp_time') or 0)
    
    w_comp_time = float(ws.get('comp_time') or 0)
    
    m_comp_tasks, m_incomp_tasks = float(ms.get('comp_tasks') or 0), float(ms.get('incomp_tasks') or 0)
    m_comp_time, m_incomp_time = float(ms.get('comp_time') or 0), float(ms.get('incomp_time') or 0)
    m_total_time = m_comp_time + m_incomp_time

    # --- SECTION 1: INTERACTIVE ANALYTICS & METRICS ---
    st.markdown("### 📈 Real-Time Task Analytics")
    
    # Beautiful Time Metrics
    col_m1, col_m2, col_m3 = st.columns(3)
    with col_m1:
        st.markdown(f"<div class='metric-container'><h3>{format_mins(w_comp_time)}</h3><p>Focus Time This Week</p></div>", unsafe_allow_html=True)
    with col_m2:
        st.markdown(f"<div class='metric-container metric-container-alt'><h3>{format_mins(m_comp_time)}</h3><p>Focus Time This Month</p></div>", unsafe_allow_html=True)
    with col_m3:
        st.markdown(f"<div class='metric-container metric-container-warn'><h3>{format_mins(m_total_time)}</h3><p>Total Time Allocated This Month</p></div>", unsafe_allow_html=True)

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("<div class='chart-header'>Today's Task Count</div>", unsafe_allow_html=True)
        fig1 = draw_interactive_pie(t_comp_tasks, t_incomp_tasks)
        st.plotly_chart(fig1, use_container_width=True, key="pie1")
    with c2:
        st.markdown("<div class='chart-header'>Today's Time Spent</div>", unsafe_allow_html=True)
        fig2 = draw_interactive_pie(t_comp_time, t_incomp_time, color_comp="#3B82F6", is_time=True)
        st.plotly_chart(fig2, use_container_width=True, key="pie2")
    with c3:
        st.markdown("<div class='chart-header'>Monthly Task Progress</div>", unsafe_allow_html=True)
        fig3 = draw_interactive_pie(m_comp_tasks, m_incomp_tasks, color_comp="#8B5CF6")
        st.plotly_chart(fig3, use_container_width=True, key="pie3")

    st.markdown("---")
    
    # --- ADMIN: FAST ENTRY FORMS ---
    if is_admin:
        with st.expander("🛠️ Admin: Fast Entry Routine Setup", expanded=False):
            
            # Fetch existing tasks for suggestions
            all_db_tasks = run_query_cached("SELECT DISTINCT task_name FROM task")
            all_db_subtasks = run_query_cached("SELECT DISTINCT subtask_name FROM subtasks")
            task_suggestions = [r['task_name'] for r in all_db_tasks]
            subtask_suggestions = [r['subtask_name'] for r in all_db_subtasks]

            c_add1, c_add2 = st.columns(2)
            with c_add1:
                with st.form("routine_base_task_form", clear_on_submit=True):
                    st.markdown("**1. Create Parent Anchor Task**")
                    t_date = st.date_input("Target Date", value=datetime.today())
                    t_title_sel = st.selectbox("Select Existing Task", ["-- Create New --"] + task_suggestions)
                    t_title_new = st.text_input("OR Type New Task Name")
                    
                    if st.form_submit_button("Push Anchor Task"):
                        final_task = t_title_new.strip() if t_title_new.strip() else (t_title_sel if t_title_sel != "-- Create New --" else None)
                        if final_task:
                            run_query_modify("INSERT INTO task (userId, task_name, date) VALUES (%s, %s, %s)", (1, final_task, t_date.strftime("%Y-%m-%d")))
                            st.success(f"Anchor pushed: {final_task}")
                            st.rerun() 
            with c_add2:
                st.markdown("**2. Append Subtasks to Today's Anchors**")
                active_anchors = run_query_live("SELECT taskId, task_name FROM task WHERE date = %s", (today_str,))
                if active_anchors:
                    anchor_map = {item['task_name']: item['taskId'] for item in active_anchors}
                    selected_anchor_name = st.selectbox("Link To Parent Task", options=list(anchor_map.keys()))
                    with st.form("subtask_append_form", clear_on_submit=True):
                        s_name_sel = st.selectbox("Select Existing Subtask", ["-- Create New --"] + subtask_suggestions)
                        s_name_new = st.text_input("OR Type New Subtask Name")
                        sub_time = st.number_input("Duration (Mins)", min_value=1, value=30)
                        
                        if st.form_submit_button("Attach Subtask"):
                            final_sub = s_name_new.strip() if s_name_new.strip() else (s_name_sel if s_name_sel != "-- Create New --" else None)
                            if final_sub:
                                run_query_modify("INSERT INTO subtasks (tasks_Id, subtask_name, time, status) VALUES (%s, %s, %s, 0)",
                                          (anchor_map[selected_anchor_name], final_sub, int(sub_time)))
                                st.success(f"Attached: {final_sub}")
                                st.rerun() 
                else:
                    st.info("No parent tasks created for today yet.")
        st.markdown("<br>", unsafe_allow_html=True)

    # --- SECTION 2: MANDATORY TODAY'S TASKS ---
    st.markdown("### 🎯 Today's Mandatory Routine")
    todays_tasks = run_query_live("""
        SELECT st.subtaskId, t.task_name, st.subtask_name, st.time, st.status 
        FROM subtasks st JOIN task t ON t.taskId = st.tasks_Id
        WHERE t.date = %s ORDER BY t.task_name
    """, (today_str,))
    
    if todays_tasks:
        df_today = pd.DataFrame(todays_tasks)
        grouped_tasks = df_today.groupby('task_name')
        
        for task_name, group in grouped_tasks:
            st.markdown(f"<div class='task-card'><div class='task-header'>📝 {task_name}</div>", unsafe_allow_html=True)
            for idx, row in group.iterrows():
                col_info, col_action = st.columns([5, 1])
                with col_info:
                    status_text = "✅ Done" if row['status'] == 1 else "⏳ Pending"
                    status_color = "#10B981" if row['status'] == 1 else "#F59E0B"
                    st.markdown(f"<div class='task-row'><strong>{row['subtask_name']}</strong> &nbsp;•&nbsp; {format_mins(row['time'])} &nbsp;•&nbsp; <span style='color:{status_color}; font-weight:600;'>{status_text}</span></div>", unsafe_allow_html=True)
                with col_action:
                    if is_admin:
                        btn_txt = "Undo" if row['status'] == 1 else "Complete"
                        if st.button(btn_txt, key=f"t_toggle_{row['subtaskId']}"):
                            run_query_modify("UPDATE subtasks SET status = %s WHERE subtaskId = %s", (0 if row['status'] == 1 else 1, row['subtaskId']))
                            st.rerun()
            st.markdown("</div>", unsafe_allow_html=True)
    else:
        st.info("You have no tasks scheduled for today. Take a break or add some tasks above!")

    st.markdown("<br>", unsafe_allow_html=True)

    # --- SECTION 3: UNCOMPLETED CURRENT MONTH TASKS ---
    st.markdown("### ⚠️ Pending Tasks This Month")
    pending_tasks = run_query_live("""
        SELECT st.subtaskId, t.date, t.task_name, st.subtask_name, st.time
        FROM subtasks st JOIN task t ON t.taskId = st.tasks_Id
        WHERE t.date LIKE %s AND t.date != %s AND COALESCE(st.status, 0) != 1
        ORDER BY t.date DESC, t.task_name
    """, (f"{current_month_str}-%", today_str))

    if pending_tasks:
        df_pending = pd.DataFrame(pending_tasks)
        grouped_pending = df_pending.groupby('date')
        
        for date_val, group in grouped_pending:
            with st.expander(f"Missed Routine: {date_val}", expanded=False):
                for idx, row in group.iterrows():
                    c1, c2 = st.columns([5, 1])
                    with c1:
                        st.markdown(f"**{row['task_name']}** → {row['subtask_name']} ({format_mins(row['time'])})")
                    with c2:
                        if is_admin and st.button("Complete", key=f"p_toggle_{row['subtaskId']}"):
                            run_query_modify("UPDATE subtasks SET status = 1 WHERE subtaskId = %s", (row['subtaskId'],))
                            st.rerun()
    else:
        st.success("Great job! You have no pending missed tasks from this month.")

    st.markdown("---")

    # --- SECTION 4: HISTORICAL TASK FILTER ---
    with st.expander("🔍 Filter & Search Historical Tasks", expanded=False):
        f_date = st.date_input("Select specific past date to view routine:", value=None)
        if f_date:
            history_tasks = run_query_live("""
                SELECT st.subtaskId, t.task_name, st.subtask_name, st.time, st.status 
                FROM subtasks st JOIN task t ON t.taskId = st.tasks_Id
                WHERE t.date = %s ORDER BY t.task_name
            """, (f_date.strftime("%Y-%m-%d"),))
            
            if history_tasks:
                for row in history_tasks:
                    c1, c2 = st.columns([5, 1])
                    with c1:
                        status_emoji = "✅" if row['status'] == 1 else "❌"
                        st.write(f"{status_emoji} **{row['task_name']}** → {row['subtask_name']} ({format_mins(row['time'])})")
                    with c2:
                        if is_admin:
                            if st.button("Toggle", key=f"h_toggle_{row['subtaskId']}"):
                                run_query_modify("UPDATE subtasks SET status = %s WHERE subtaskId = %s", (0 if row['status'] == 1 else 1, row['subtaskId']))
                                st.rerun()
            else:
                st.info(f"No records found for {f_date}.")


# ------------------------------------------
# TAB 2: CURRENT AFFAIRS
# ------------------------------------------
with tab_affairs:
    st.header("Current Affairs Engine")
    
    genre_records = run_query_cached("SELECT DISTINCT genre FROM current_affairs WHERE genre IS NOT NULL AND genre != '' ORDER BY genre ASC")
    db_genres = [row['genre'] for row in genre_records]
    
    if is_admin:
        with st.expander("➕ Log New Current Affairs Entry", expanded=False):
            with st.form("add_affair_form", clear_on_submit=True):
                col1, col2 = st.columns(2)
                with col1:
                    a_date = st.date_input("Incident Date", value=datetime.today())
                    a_genre_sel = st.selectbox("1. Select Existing Genre Tag...", options=["-- Create New --"] + db_genres)
                    a_genre_new = st.text_input("2. OR Type a New Genre")
                with col2:
                    a_topic = st.text_input("Headline / Topic Summary")
                    st.markdown("💡 *Pro-tip: Start lines with '-' or '1.' to generate elegant bullet points.*")
                
                a_desc = st.text_area("Detailed Context Breakdown / News Content", height=200)
                
                if st.form_submit_button("Commit Entry"):
                    final_genre = a_genre_new.strip().title() if a_genre_new.strip() else (a_genre_sel if a_genre_sel != "-- Create New --" else None)
                    if final_genre and a_topic and a_desc:
                        run_query_modify(
                            "INSERT INTO current_affairs (userId, date, genre, topic, description) VALUES (%s, %s, %s, %s, %s)",
                            (1, a_date.strftime("%Y-%m-%d"), final_genre, a_topic.strip(), a_desc.strip())
                        )
                        st.success(f"Recorded: {a_topic} under '{final_genre}'")
                        st.rerun()
                    else:
                        st.warning("All input fields are required.")

    st.markdown("---")
    st.subheader("🔍 Advanced Workspace Filtering")
    
    filter_genre_list = ["All Available Genres"] + db_genres
    filter_mode = st.radio("Date Filter Precision Strategy:", ["Month & Year", "Exact Date", "Show All Logs"], horizontal=True)
    
    f_col1, f_col2, f_col3 = st.columns(3)
    sel_year, sel_month, selected_date = None, None, None
    
    with f_col1:
        if filter_mode == "Month & Year":
            sub_c1, sub_c2 = st.columns(2)
            sel_year = sub_c1.selectbox("Target Year", ["2024", "2025", "2026", "2027"], index=2)
            sel_month = sub_c2.selectbox("Target Month", ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12"])
        elif filter_mode == "Exact Date":
            selected_date = st.date_input("Target Date Selection", value=datetime.today())
            
    with f_col2:
        chosen_genre = st.selectbox("🏷️ Filter by Category", options=filter_genre_list)
        
    with f_col3:
        search_kw = st.text_input("🔍 Cross-Search Headlines & Context")

    query = "SELECT caID, date, genre, topic, description FROM current_affairs WHERE 1=1"
    params = []
    
    if filter_mode == "Exact Date" and selected_date:
        query += " AND date = %s"; params.append(selected_date.strftime("%Y-%m-%d"))
    elif filter_mode == "Month & Year" and sel_year and sel_month:
        query += " AND date LIKE %s"; params.append(f"{sel_year}-{sel_month}-%")
    if chosen_genre != "All Available Genres":
        query += " AND genre = %s"; params.append(chosen_genre)
    if search_kw:
        query += " AND (topic LIKE %s OR description LIKE %s)"; params.extend([f"%{search_kw}%", f"%{search_kw}%"])
        
    query += " ORDER BY date DESC"
    
    records = run_query_cached(query, tuple(params))
    
    if records:
        st.markdown(f"Showing **{len(records)}** current affairs matching your criteria.")
        for record in records:
            html_content = format_news_description(record['description'])
            st.markdown(f"""
                <div class="news-card">
                    <div class="news-title">{record['topic']}</div>
                    <div class="news-meta">
                        <span class="meta-item">📅 {record['date']}</span>
                        <span class="meta-item">🏷️ {record['genre']}</span>
                    </div>
                    {html_content}
                </div>
            """, unsafe_allow_html=True)
            
            if is_admin:
                edit_key = f"editing_{record['caID']}"
                col_actions, _ = st.columns([1, 5])
                if col_actions.button("✏️ Edit Entry", key=f"edit_btn_{record['caID']}"):
                    st.session_state[edit_key] = True
            
                if st.session_state.get(edit_key, False):
                    with st.form(key=f"edit_form_{record['caID']}"):
                        parsed_date = pd.to_datetime(record['date']).date() if isinstance(record['date'], str) else record['date']
                        e_date = st.date_input("Date", value=parsed_date)
                        e_c1, e_c2 = st.columns(2)
                        with e_c1: e_genre_sel = st.selectbox("Select existing", options=["-- Keep Current --"] + db_genres)
                        with e_c2: e_genre_new = st.text_input("Or type new", value=record['genre'])
                            
                        e_topic = st.text_input("Topic Headline Title", value=record['topic'])
                        e_desc = st.text_area("Content Body", value=record['description'], height=200)
                        
                        col_s, col_c = st.columns(2)
                        if col_s.form_submit_button("💾 Save Changes"):
                            final_edit_genre = e_genre_new.strip().title() if e_genre_new.strip() != record['genre'] else (e_genre_sel if e_genre_sel != "-- Keep Current --" else record['genre'])
                            run_query_modify(
                                "UPDATE current_affairs SET date=%s, genre=%s, topic=%s, description=%s WHERE caID=%s",
                                (e_date.strftime("%Y-%m-%d"), final_edit_genre, e_topic.strip(), e_desc.strip(), record['caID'])
                            )
                            st.session_state[edit_key] = False
                            st.rerun()
                        if col_c.form_submit_button("❌ Cancel"):
                            st.session_state[edit_key] = False
                            st.rerun()
            st.markdown("<div style='margin-bottom: 25px;'></div>", unsafe_allow_html=True)
    else:
        st.info("No logs matched your selected query parameters.")

    # 3. Interactive AI Assessment Panel
    st.markdown("---")
    st.header("🧠 Live AI Knowledge Assessment Evaluation Engine")
    
    c1, c2 = st.columns(2)
    with c1:
        quiz_date_sel = st.date_input("Select Assessment Base Date Window", value=datetime.today())
    with c2:
        quiz_q_count = st.slider("Total Challenge Metric Elements", 5, 20, 10)
        
    if st.button("✨ Spin Up Dynamic Evaluation via Gemini AI Model"):
        quiz_source_data = run_query_cached("SELECT date, topic, description FROM current_affairs WHERE date = %s", (quiz_date_sel.strftime("%Y-%m-%d"),))
        if not quiz_source_data:
            st.error(f"Cannot spin up evaluative quiz. No contextual log indices exist for target evaluation date: {quiz_date_sel}")
        else:
            context_payload = ""
            for item in quiz_source_data:
                context_payload += f"Topic: {item['topic']}\nDescription: {item['description']}\n\n"
            prompt = f"""Based on the current affairs detailed here, generate exactly {quiz_q_count} challenging multiple choice evaluation metrics questions.
            Context: {context_payload}
            Return strictly a valid JSON raw array matching this specific syntax template structure:
            [
              {{"question": "Insert structural question textual text?", "options": ["A) Variant 1", "B) Variant 2", "C) Variant 3", "D) Variant 4"], "correct_answer": "A", "explanation": "Provide validation reasoning context."}}
            ]"""
            with st.spinner("AI Engine generating quiz matrices dynamically... Please standby."):
                try:
                    response = ai_model.generate_content(prompt)
                    raw_text = response.text.strip().strip("`json").strip("`").strip()
                    parsed_quiz = json.loads(raw_text)
                    st.session_state.quiz_state = { "questions": parsed_quiz, "current_idx": 0, "score": 0, "complete": False }
                    st.rerun()
                except Exception as ex:
                    st.error(f"AI Matrix validation translation failed processing text array structure: {ex}")

    if st.session_state.quiz_state:
        q_state = st.session_state.quiz_state
        if not q_state["complete"]:
            curr_question_index = q_state["current_idx"]
            total_eval_questions = len(q_state["questions"])
            if curr_question_index < total_eval_questions:
                target_node = q_state["questions"][curr_question_index]
                st.markdown(f"### Question Metrics Framework Block {curr_question_index + 1} of {total_eval_questions}")
                st.info(target_node["question"])
                user_choice = st.radio("Select Correct Response Target Vector", options=target_node["options"], key=f"q_choice_{curr_question_index}")
                if st.button("Commit Answer Vector", key=f"submit_ans_{curr_question_index}"):
                    extracted_choice_letter = user_choice[0].upper()
                    if extracted_choice_letter == target_node["correct_answer"].upper():
                        st.success("🎯 Correct assessment vector evaluated.")
                        st.session_state.quiz_state["score"] += 1
                    else:
                        st.error(f"❌ Error vector flagged. Target key was variant: {target_node['correct_answer']}")
                    st.markdown(f"**Verification Context Log Details:** {target_node['explanation']}")
                    st.session_state.quiz_state["current_idx"] += 1
                    st.button("Progress Forward")
            else:
                st.session_state.quiz_state["complete"] = True
                st.rerun()
        else:
            st.balloons()
            st.success(f"### Evaluation Process Finalized! Score: {q_state['score']} / {len(q_state['questions'])}")
            if st.button("Clear Engine Session Cache"):
                st.session_state.quiz_state = None
                st.rerun()

# ------------------------------------------
# TAB 3 & 4: EXPENSES AND REMINDERS 
# ------------------------------------------
with tab_expenses:
    st.header("Financial Resource Management")
    if is_admin:
        with st.expander("💸 Direct Entry Interface", expanded=True):
            with st.form("manual_expense_form", clear_on_submit=True):
                c1, c2 = st.columns(2)
                with c1:
                    exp_date = st.date_input("Date", value=datetime.today())
                    exp_item = st.text_input("Item")
                with c2:
                    exp_cost = st.number_input("Cost (INR)", min_value=0.01, format="%.2f")
                if st.form_submit_button("Commit Financial Record"):
                    if exp_item and exp_cost:
                        run_query_modify("INSERT INTO expense (userId, date, item, cost) VALUES (%s, %s, %s, %s)",
                                  (1, exp_date.strftime("%Y-%m-%d"), exp_item.strip(), float(exp_cost)))
                        st.success(f"Logged: {exp_item}")
                        st.rerun()

    financial_records = run_query_cached("SELECT date, item, cost FROM expense ORDER BY date DESC")
    if financial_records:
        df_exp = pd.DataFrame(financial_records)
        df_exp['cost'] = df_exp['cost'].astype(float)
        c1, c2 = st.columns([1, 2])
        with c1:
            st.metric(label="Total Outflows", value=f"₹{df_exp['cost'].sum():,.2f}")
            st.dataframe(df_exp.groupby('item')['cost'].sum().reset_index().sort_values(by='cost', ascending=False), use_container_width=True)
        with c2:
            fig = px.line(df_exp.groupby('date')['cost'].sum().reset_index(), x='date', y='cost', title="Timeline Spending Aggregation", markers=True, color_discrete_sequence=['#EF4444'])
            st.plotly_chart(fig, use_container_width=True, key="expense_timeline")

with tab_reminders:
    st.header("Task Reminders Engine")
    if is_admin:
        with st.expander("➕ Register New Reminder", expanded=False):
            with st.form("create_reminder_form", clear_on_submit=True):
                r_title = st.text_input("Reminder Title")
                r_desc = st.text_area("Notes Parameters")
                if st.form_submit_button("Deploy Reminder"):
                    if r_title:
                        run_query_modify("INSERT INTO reminders (userId, reminder_title, description, is_checked) VALUES (%s, %s, %s, 0)",
                                  (1, r_title.strip(), r_desc.strip()))
                        st.success("Reminder Active")
                        st.rerun()

    reminder_records = run_query_cached("SELECT reminderId, reminder_title, description, is_checked FROM reminders ORDER BY reminderId DESC")
    if reminder_records:
        for r_node in reminder_records:
            c1, c2, c3 = st.columns([4, 1, 1])
            with c1:
                st.markdown(f"### {'✅' if r_node['is_checked'] else '⭕'} {r_node['reminder_title']}")
            with c2:
                if is_admin and st.button("Toggle", key=f"r_tog_{r_node['reminderId']}"):
                    run_query_modify("UPDATE reminders SET is_checked = %s WHERE reminderId = %s", (0 if r_node['is_checked'] else 1, r_node['reminderId']))
                    st.rerun()
            with c3:
                if is_admin and st.button("Delete", key=f"r_del_{r_node['reminderId']}", type="primary"):
                    run_query_modify("DELETE FROM reminders WHERE reminderId = %s", (r_node['reminderId'],))
                    st.rerun()
            st.markdown("---")