import os
import sqlite3
from datetime import datetime

import pandas as pd
import plotly.express as px  # For interactive charts
import streamlit as st

from chatbot import LLM_Chatbot

# --- DATABASE FUNCTIONS ---
def init_db():
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    # 1. Users Table
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            email TEXT PRIMARY KEY,
            password TEXT,
            first_name TEXT,                       
            middle_name TEXT,
            last_name TEXT,
            dob TEXT
        )
    ''')
    # 2. Transactions Table
    c.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT,
            date TEXT,
            type TEXT,
            category TEXT,
            amount REAL,
            FOREIGN KEY(email) REFERENCES users(email)
        )
    ''')
    # 3. Budgets Table
    c.execute('''
        CREATE TABLE IF NOT EXISTS budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT,
            category TEXT,
            limit_amount REAL,
            FOREIGN KEY(email) REFERENCES users(email)
        )
    ''')
    conn.commit()
    conn.close()


def create_user(email, password, first, middle, last, dob):
    try:
        conn = sqlite3.connect('users.db')
        c = conn.cursor()
        c.execute("INSERT INTO users VALUES (?, ?, ?, ?, ?, ?)",
                  (email, password, first, middle, last, str(dob)))
        conn.commit()
        conn.close()
        return True
    except sqlite3.IntegrityError:
        return False


def check_user(email, password):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE email=? AND password=?",
              (email, password))
    user = c.fetchone()
    conn.close()
    return user


def check_email_exists(email):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE email=?", (email,))
    user = c.fetchone()
    conn.close()
    return user is not None


def add_transaction(email, date, type, category, amount):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("INSERT INTO transactions (email, date, type, category, amount) VALUES (?, ?, ?, ?, ?)",
              (email, str(date), type, category, amount))
    conn.commit()
    conn.close()


def delete_transaction(transaction_id):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("DELETE FROM transactions WHERE id=?", (transaction_id,))
    conn.commit()
    conn.close()


def get_user_transactions(email):
    conn = sqlite3.connect('users.db')
    df = pd.read_sql_query(
        "SELECT * FROM transactions WHERE email=?", conn, params=(email,))
    conn.close()
    return df


def set_budget(email, category, amount):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    # Upsert logic: Update if exists, else Insert
    c.execute("SELECT * FROM budgets WHERE email=? AND category=?",
              (email, category))
    existing = c.fetchone()
    if existing:
        c.execute("UPDATE budgets SET limit_amount=? WHERE email=? AND category=?",
                  (amount, email, category))
    else:
        c.execute("INSERT INTO budgets (email, category, limit_amount) VALUES (?, ?, ?)",
                  (email, category, amount))
    conn.commit()
    conn.close()


def get_user_budgets(email):
    conn = sqlite3.connect('users.db')
    df = pd.read_sql_query(
        "SELECT * FROM budgets WHERE email=?", conn, params=(email,))
    conn.close()
    return df


# --- APP CONFIGURATION ---
st.set_page_config(page_title="SpendSmart Pro", page_icon="💳", layout="wide")
init_db()

# --- SESSION STATE ---
if 'logged_in' not in st.session_state:
    st.session_state['logged_in'] = False
if 'user_info' not in st.session_state:
    st.session_state['user_info'] = None
if 'auth_mode' not in st.session_state:
    st.session_state['auth_mode'] = 'login'
if "messages" not in st.session_state:
    st.session_state.messages = []
if "chatbot" not in st.session_state:
    st.session_state.chatbot = LLM_Chatbot()


def logout():
    st.session_state['logged_in'] = False
    st.session_state['user_info'] = None
    st.session_state.messages = []
    st.rerun()

# --- MAIN LOGIC ---


if st.session_state['logged_in']:

    user = st.session_state['user_info']
    user_email = user[0]
    first_name = user[2]

    # --- SIDEBAR ---
    with st.sidebar:
        st.header(f"Wallet: {first_name}")

        st.subheader("AI Settings")
        api_key = st.text_input("LLM API Key", type="password")
        if api_key:
            os.environ["GROQ_API_KEY"] = api_key
            st.session_state.chatbot = LLM_Chatbot()

        st.divider()
        st.subheader("Add Transaction")

        with st.form("add_tx_form", clear_on_submit=True):
            tx_date = st.date_input("Date")
            tx_type = st.radio("Type", ["Expense", "Income"], horizontal=True)
            tx_category = st.selectbox("Category", [
                                       "Food", "Rent", "Salary", "Utilities", "Entertainment", "Shopping", "Other"])
            tx_amount = st.number_input("Amount (₹)", min_value=0.0, step=10.0)

            if st.form_submit_button("Save"):
                add_transaction(user_email, tx_date, tx_type,
                                tx_category, tx_amount)
                st.success("Added!")
                st.rerun()

        st.divider()
        # CSV Import Feature
        st.subheader("📂 Import CSV")
        uploaded_file = st.file_uploader("Upload Statement", type=["csv"])
        if uploaded_file is not None:
            try:
                df_upload = pd.read_csv(uploaded_file)
                required_cols = {'date', 'type', 'category', 'amount'}
                if required_cols.issubset(df_upload.columns):
                    if st.button("Process Import"):
                        for _, row in df_upload.iterrows():
                            add_transaction(
                                user_email, row['date'], row['type'], row['category'], row['amount'])
                        st.success(f"Imported {len(df_upload)} rows!")
                        st.rerun()
                else:
                    st.error("CSV must have: date, type, category, amount")
            except Exception as e:
                st.error(f"Error: {e}")

        st.divider()
        if st.button("Logout"):
            logout()

    # --- MAIN DASHBOARD AREA ---
    st.title(f"Welcome back, {first_name}!")

    # 3 Tabs now: Dashboard, Budgeting, and AI
    tab1, tab2, tab3 = st.tabs(
        ["Analytics Dashboard", "Budget Planner", "AI Advisor"])

    df = get_user_transactions(user_email)
    budgets_df = get_user_budgets(user_email)

    # --- TAB 1: VISUAL ANALYTICS ---
    with tab1:
        if not df.empty:
            # 1. TOP METRICS
            income = df[df['type'] == 'Income']['amount'].sum()
            expense = df[df['type'] == 'Expense']['amount'].sum()
            balance = income - expense

            c1, c2, c3 = st.columns(3)
            c1.metric("Total Income", f"₹{income:,.2f}", delta="Income")
            c2.metric("Total Expenses",
                      f"₹{expense:,.2f}", delta="-Spent", delta_color="inverse")
            c3.metric("Net Balance", f"₹{balance:,.2f}")

            st.divider()

            # 2. ADVANCED CHARTS ROW
            c1, c2 = st.columns([1, 1])

            with c1:
                st.subheader("Spending Distribution")
                if expense > 0:
                    # PIE CHART: Much better for categories
                    expense_data = df[df['type'] == 'Expense']
                    fig_pie = px.pie(expense_data, values='amount',
                                     names='category', hole=0.4)
                    fig_pie.update_layout(margin=dict(t=0, b=0, l=0, r=0))
                    st.plotly_chart(fig_pie, use_container_width=True)
                else:
                    st.info("No expenses yet.")

            with c2:
                st.subheader("Daily Spending Trend")
                if expense > 0:
                    # TREND LINE CHART: Cumulative spending over time
                    expense_data = df[df['type'] ==
                                      'Expense'].sort_values('date')
                    # Group by date to sum multiple txns on same day
                    daily_spend = expense_data.groupby(
                        'date')['amount'].sum().reset_index()
                    # Create line chart
                    fig_line = px.line(daily_spend, x='date',
                                       y='amount', markers=True)
                    st.plotly_chart(fig_line, use_container_width=True)
                else:
                    st.info("Start spending to see trends.")

            st.divider()

            # 3. RECENT HISTORY & EXPORT
            c_left, c_right = st.columns([3, 1])
            with c_left:
                st.subheader("Recent Transactions")
                display_df = df.sort_values(by='date', ascending=False)
                # Display dataframe
                st.dataframe(display_df, use_container_width=True,
                             hide_index=True)

                # Delete functionality (Row by Row)
                with st.expander("Manage Transactions (Delete)"):
                    for index, row in display_df.head(10).iterrows():
                        col_d1, col_d2 = st.columns([4, 1])
                        col_d1.text(
                            f"{row['date']} - {row['category']} (₹{row['amount']})")
                        if col_d2.button("Delete", key=f"del_{row['id']}"):
                            delete_transaction(row['id'])
                            st.rerun()

            with c_right:
                st.subheader("Actions")
                # CSV Download Button
                csv = df.to_csv(index=False).encode('utf-8')
                st.download_button(
                    label="📥 Download CSV",
                    data=csv,
                    file_name='my_expenses.csv',
                    mime='text/csv',
                )

        else:
            st.info("👋 Welcome! Use the sidebar to add your first transaction.")

    # --- TAB 2: BUDGET PLANNER ---
    with tab2:
        st.subheader("Set Category Limits")

        # Budget Input Form
        with st.form("budget_form"):
            c1, c2 = st.columns(2)
            with c1:
                b_cat = st.selectbox("Category", [
                                     "Food", "Rent", "Salary", "Utilities", "Entertainment", "Shopping", "Other"])
            with c2:
                b_limit = st.number_input(
                    "Monthly Limit (₹)", min_value=0.0, step=100.0)

            if st.form_submit_button("Set Budget"):
                set_budget(user_email, b_cat, b_limit)
                st.success(f"Budget for {b_cat} updated!")
                st.rerun()

        st.divider()

        # VISUAL BUDGET TRACKING
        if not budgets_df.empty and not df.empty:
            st.subheader("Budget Progress")

            # Calculate spending per category
            expense_summary = df[df['type'] == 'Expense'].groupby('category')[
                'amount'].sum()

            for index, row in budgets_df.iterrows():
                category = row['category']
                limit = row['limit_amount']
                spent = expense_summary.get(category, 0.0)

                # Calculate percentage
                if limit > 0:
                    percent = min(spent / limit, 1.0)
                else:
                    percent = 1.0 if spent > 0 else 0.0

                # Display Progress
                col_text, col_bar = st.columns([1, 3])
                with col_text:
                    st.write(f"**{category}**")
                    st.caption(f"₹{spent:,.0f} / ₹{limit:,.0f}")
                with col_bar:
                    st.progress(percent, text=f"{int(percent*100)}%")
                    if spent > limit:
                        st.error(f"⚠️ Over budget by ₹{spent-limit:,.0f}")

        elif budgets_df.empty:
            st.info("No budgets set. Set a limit above to track your progress.")
        else:
            st.info("Budgets set, but no expenses recorded yet.")

    # --- TAB 3: AI ADVISOR ---
    with tab3:
        st.subheader("Financial Assistant")

        # Prepare Data Context for AI
        if not df.empty:
            expenses = df[df['type'] == 'Expense']
            summary_str = f"Total Income: ₹{df[df['type'] == 'Income']['amount'].sum()}\n"
            summary_str += f"Total Expenses: ₹{expenses['amount'].sum()}\n"
            summary_str += "Breakdown:\n" + \
                expenses.groupby('category')['amount'].sum().to_string()
        else:
            summary_str = "No transactions found."

        if not budgets_df.empty:
            budget_str = budgets_df.to_string()
        else:
            budget_str = "No budgets set."

        # Chat Interface
        for message in st.session_state.messages:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])

        if prompt := st.chat_input("Ask: 'Am I spending too much on Food?'"):
            st.chat_message("user").write(prompt)
            st.session_state.messages.append(
                {"role": "user", "content": prompt})

            if not api_key:
                st.error("Please enter your LLM API Key in the sidebar first.")
            else:
                with st.spinner("Analyzing..."):
                    # Pass spending AND budget context to AI
                    response = st.session_state.chatbot.get_response(
                        conversation_id=user_email,
                        user_message=prompt,
                        user_data={
                            "financial_context": summary_str,
                            "budget_context": budget_str,  # NEW: AI knows your budget
                            "name": first_name
                        }
                    )
                    st.chat_message("assistant").write(response)
                    st.session_state.messages.append(
                        {"role": "assistant", "content": response})

        st.divider()
        if st.button("📉 Audit My Spending"):
            if not api_key:
                st.error("Please enter API Key first.")
            else:
                with st.spinner("Auditing..."):
                    # Use the AI to compare budgets vs actuals
                    audit_report = st.session_state.chatbot.generate_spending_review(
                        summary_str, budget_str)
                    st.chat_message("assistant").write(audit_report)
                    st.session_state.messages.append(
                        {"role": "assistant", "content": audit_report})

else:
    # --- AUTHENTICATION (Slider Logic Restored!) ---
    st.title("SpendSmart")
    st.write("Manage your expenses with AI-powered insights.")
    st.divider()

    if st.session_state['auth_mode'] == 'login':
        st.subheader("Login")
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")

        # SLIDER RESTORED HERE
        slider_val = st.slider("Slide to the right to unlock login", 0, 100, 0)

        col1, col2 = st.columns([1, 2])
        with col1:
            if slider_val == 69:  # ONLY SHOW IF SLIDER IS 69
                if st.button("Login", type="primary"):
                    if not check_email_exists(email):
                        st.error("User does not exist.")
                    else:
                        user = check_user(email, password)
                        if user:
                            st.session_state['logged_in'] = True
                            st.session_state['user_info'] = user
                            st.rerun()
                        else:
                            st.error("Incorrect password.")
            else:
                st.caption("Slide to 69 to enable Login.")

        with col2:
            if st.button("Create an Account"):
                st.session_state['auth_mode'] = 'signup'
                st.rerun()

    elif st.session_state['auth_mode'] == 'signup':
        st.subheader("Create New Account")
        if st.button("⬅️ Back to Login"):
            st.session_state['auth_mode'] = 'login'
            st.rerun()

        c1, c2, c3 = st.columns(3)
        with c1:
            first = st.text_input("First Name")
        with c2:
            middle = st.text_input("Middle Name")
        with c3:
            last = st.text_input("Last Name")
        dob = st.date_input("Date of Birth", min_value=datetime(1900, 1, 1))
        email = st.text_input("Email")
        pass1 = st.text_input("Password", type="password")
        pass2 = st.text_input("Confirm Password", type="password")

        # SLIDER RESTORED HERE TOO
        slider_val = st.slider("Verify you are human", 0, 100, 0)

        if slider_val == 69:
            if st.button("Sign Up", type="primary"):
                if not first or not email or not pass1:
                    st.error("Required fields missing.")
                elif pass1 != pass2:
                    st.error("Passwords mismatch.")
                elif check_email_exists(email):
                    st.error("User exists.")
                else:
                    if create_user(email, pass1, first, middle, last, dob):
                        st.success("Account created! Redirecting...")
                        st.session_state['auth_mode'] = 'login'
                        st.rerun()
                    else:
                        st.error("Error creating account.")
        else:
            st.caption("Slide to 69 to enable Sign Up.")                       
            st.error("Error creating account.")

