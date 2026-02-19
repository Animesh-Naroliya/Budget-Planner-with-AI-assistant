import os
import sqlite3
import uuid
from datetime import date, datetime, timedelta

import bcrypt  # Security Library
import pandas as pd
import plotly.express as px
import streamlit as st

from chatbot import LLM_Chatbot


# --- DATABASE FUNCTIONS ---
def init_db():
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, password TEXT, first_name TEXT, middle_name TEXT, last_name TEXT, dob TEXT)''')

    # Transactions Table (with Recurring Flag)
    c.execute('''CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, 
        email TEXT, 
        date TEXT, 
        type TEXT, 
        category TEXT, 
        amount REAL, 
        is_deleted INTEGER DEFAULT 0, 
        deleted_at TEXT,
        is_recurring INTEGER DEFAULT 0,
        FOREIGN KEY(email) REFERENCES users(email)
    )''')

    # Auto-Migration columns (Safely adds columns if missing from old DBs)
    c.execute("PRAGMA table_info(transactions)")
    cols = [i[1] for i in c.fetchall()]
    if 'is_deleted' not in cols:
        c.execute(
            "ALTER TABLE transactions ADD COLUMN is_deleted INTEGER DEFAULT 0")
    if 'deleted_at' not in cols:
        c.execute("ALTER TABLE transactions ADD COLUMN deleted_at TEXT")
    if 'is_recurring' not in cols:
        c.execute(
            "ALTER TABLE transactions ADD COLUMN is_recurring INTEGER DEFAULT 0")

    c.execute('''CREATE TABLE IF NOT EXISTS budgets (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT, category TEXT, limit_amount REAL, FOREIGN KEY(email) REFERENCES users(email))''')
    c.execute(
        '''CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, email TEXT)''')
    conn.commit()
    conn.close()

# --- SECURITY FUNCTIONS ---


def hash_password(password):
    """Encrypts password using Bcrypt"""
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())


def check_password(plain_text, hashed_text):
    """Verifies password matches the hash"""
    return bcrypt.checkpw(plain_text.encode('utf-8'), hashed_text)

# --- LOGIN & SESSION ---


def create_session(email):
    token = str(uuid.uuid4())
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("DELETE FROM sessions WHERE email=?", (email,))
    c.execute("INSERT INTO sessions (token, email) VALUES (?, ?)", (token, email))
    conn.commit()
    conn.close()
    return token


def get_session_user(token):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("SELECT email FROM sessions WHERE token=?", (token,))
    result = c.fetchone()
    conn.close()
    if result:
        return result[0]
    return None


def clear_session(email):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("DELETE FROM sessions WHERE email=?", (email,))
    conn.commit()
    conn.close()

# --- USER FUNCTIONS ---


def create_user(email, password, first, middle, last, dob):
    # Encrypt password before saving
    hashed_pw = hash_password(password)
    try:
        conn = sqlite3.connect('users.db')
        c = conn.cursor()
        c.execute("INSERT INTO users VALUES (?, ?, ?, ?, ?, ?)",
                  (email, hashed_pw, first, middle, last, str(dob)))
        conn.commit()
        conn.close()
        return True
    except sqlite3.IntegrityError:
        return False


def check_user(email, password):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE email=?", (email,))
    user = c.fetchone()
    conn.close()

    if user:
        stored_hash = user[1]
        # Verify Password using BCrypt
        if check_password(password, stored_hash):
            return user
    return None


def get_user_details(email):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE email=?", (email,))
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

# --- TRANSACTION FUNCTIONS ---


def add_transaction(email, date, type, category, amount, is_recurring=False):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("INSERT INTO transactions (email, date, type, category, amount, is_deleted, is_recurring) VALUES (?, ?, ?, ?, ?, 0, ?)",
              (email, str(date), type, category, amount, 1 if is_recurring else 0))
    conn.commit()
    conn.close()


def soft_delete_transaction(transaction_id):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    now = datetime.now().isoformat()
    c.execute("UPDATE transactions SET is_deleted=1, deleted_at=? WHERE id=?",
              (now, transaction_id))
    conn.commit()
    conn.close()


def restore_transaction(transaction_id):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute(
        "UPDATE transactions SET is_deleted=0, deleted_at=NULL WHERE id=?", (transaction_id,))
    conn.commit()
    conn.close()


def permanent_delete_transaction(transaction_id):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("DELETE FROM transactions WHERE id=?", (transaction_id,))
    conn.commit()
    conn.close()


def process_recurring_transactions(email):
    """Checks for recurring transactions and duplicates them for the current month if missing."""
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    # Get all recurring items that are NOT deleted
    c.execute(
        "SELECT * FROM transactions WHERE email=? AND is_recurring=1 AND is_deleted=0", (email,))
    recurring_items = c.fetchall()

    current_month_start = date.today().replace(day=1)
    added_count = 0

    for item in recurring_items:
        # item[2] is date string
        orig_date = datetime.strptime(item[2], "%Y-%m-%d").date()

        # Only copy if original was in a previous month
        if orig_date < current_month_start:
            # Check if we already copied it to this month (Matching Category & Amount)
            c.execute("""
                SELECT id FROM transactions 
                WHERE email=? AND category=? AND amount=? AND date LIKE ?
            """, (email, item[4], item[5], f"{current_month_start.strftime('%Y-%m')}%"))

            if not c.fetchone():
                # Add it for today
                new_date = date.today()
                c.execute("INSERT INTO transactions (email, date, type, category, amount, is_deleted, is_recurring) VALUES (?, ?, ?, ?, ?, 0, 1)",
                          (email, str(new_date), item[3], item[4], item[5]))
                added_count += 1

    conn.commit()
    conn.close()
    return added_count


def cleanup_recycle_bin():
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    try:
        c.execute("SELECT id, deleted_at FROM transactions WHERE is_deleted=1")
        for tx_id, del_time_str in c.fetchall():
            if del_time_str:
                try:
                    if datetime.now() - datetime.fromisoformat(del_time_str) > timedelta(days=1):
                        c.execute(
                            "DELETE FROM transactions WHERE id=?", (tx_id,))
                except:
                    pass
        conn.commit()
    except:
        pass
    conn.close()


def get_active_transactions(email):
    conn = sqlite3.connect('users.db')
    df = pd.read_sql_query(
        "SELECT * FROM transactions WHERE email=? AND is_deleted=0", conn, params=(email,))
    conn.close()
    return df


def get_deleted_transactions(email):
    conn = sqlite3.connect('users.db')
    try:
        df = pd.read_sql_query(
            "SELECT * FROM transactions WHERE email=? AND is_deleted=1", conn, params=(email,))
    except:
        df = pd.DataFrame()
    conn.close()
    return df

# --- BUDGET FUNCTIONS ---


def set_budget(email, category, amount):
    conn = sqlite3.connect('users.db')
    c = conn.cursor()
    c.execute("SELECT * FROM budgets WHERE email=? AND category=?",
              (email, category))
    if c.fetchone():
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

# --- GAMIFICATION LOGIC ---


def calculate_financial_score(df, budgets_df):
    if df.empty:
        return 0

    # 1. Savings Rate (50 points)
    inc = df[df['type'] == 'Income']['amount'].sum()
    exp = df[df['type'] == 'Expense']['amount'].sum()
    if inc == 0:
        savings_score = 0
    else:
        savings_rate = (inc - exp) / inc
        savings_score = min(max(savings_rate * 100, 0), 50)  # Max 50 points

    # 2. Budget Adherence (50 points)
    if budgets_df.empty:
        budget_score = 50  # Default to full points if no budgets to break
    else:
        adherence_points = 0
        total_cats = len(budgets_df)
        exp_grouped = df[df['type'] == 'Expense'].groupby('category')[
            'amount'].sum()

        for _, row in budgets_df.iterrows():
            limit = row['limit_amount']
            spent = exp_grouped.get(row['category'], 0)
            if spent <= limit:
                adherence_points += 1

        budget_score = (adherence_points / total_cats) * 50

    return int(savings_score + budget_score)


# --- CONFIG ---
st.set_page_config(page_title="SpendSmart Pro", page_icon="💳", layout="wide")
init_db()
cleanup_recycle_bin()

# --- STATE ---
if "messages" not in st.session_state:
    st.session_state.messages = []
if "chatbot" not in st.session_state:
    st.session_state.chatbot = LLM_Chatbot()
if "last_tx" not in st.session_state:
    st.session_state.last_tx = {"date": datetime.now(
    ), "type": "Expense", "category": "Food", "amount": 0.0}

# --- PERSISTENT LOGIN ---
query_params = st.query_params
session_token = query_params.get("session", None)

if 'logged_in' not in st.session_state:
    st.session_state['logged_in'] = False

if not st.session_state['logged_in'] and session_token:
    user_email = get_session_user(session_token)
    if user_email:
        user_info = get_user_details(user_email)
        if user_info:
            st.session_state['logged_in'] = True
            st.session_state['user_info'] = user_info
            st.toast("Welcome back!")
            # Check for recurring transactions on login
            count = process_recurring_transactions(user_email)
            if count > 0:
                st.toast(
                    f"🔄 Added {count} recurring transactions for this month!")

if 'auth_mode' not in st.session_state:
    st.session_state['auth_mode'] = 'login'


def logout():
    if st.session_state['user_info']:
        clear_session(st.session_state['user_info'][0])
    st.query_params.clear()
    st.session_state['logged_in'] = False
    st.session_state['user_info'] = None
    st.session_state.messages = []
    st.rerun()

# --- MAIN APP ---


if st.session_state['logged_in']:
    user = st.session_state['user_info']
    user_email = user[0]
    first_name = user[2]

    # --- SIDEBAR ---
    with st.sidebar:
        st.header(f"Wallet: {first_name}")
        st.subheader("🔑 API Key")
        api_key = st.text_input(
            "Groq API Key", type="password", placeholder="sk-...")
        if api_key:
            os.environ["GROQ_API_KEY"] = api_key
            st.session_state.chatbot = LLM_Chatbot()
        st.divider()

        st.subheader("➕ Add Transaction")
        enable_autofill = st.checkbox("⚡ Autofill")
        is_rec = st.checkbox("🔄 Monthly Recurring?")  # New Recurring Feature

        default_date = st.session_state.last_tx["date"] if enable_autofill else datetime.now(
        )
        default_type = ["Expense", "Income"].index(
            st.session_state.last_tx["type"]) if enable_autofill else 0
        base_categories = ["Food", "Rent", "Salary", "Utilities",
                           "Entertainment", "Shopping", "Other", "➕ Custom..."]

        with st.form("add_tx"):
            d = st.date_input("Date", default_date)
            t = st.radio("Type", ["Expense", "Income"],
                         default_type, horizontal=True)
            cat = st.selectbox("Category", base_categories)
            c_final = st.text_input(
                "Custom Category") if cat == "➕ Custom..." else cat
            a = st.number_input("Amount", min_value=0.0, step=10.0,
                                value=st.session_state.last_tx["amount"] if enable_autofill else 0.0)
            if st.form_submit_button("Save"):
                if a > 0 and c_final:
                    add_transaction(user_email, d, t, c_final, a, is_rec)
                    st.session_state.last_tx = {
                        "date": d, "type": t, "category": c_final, "amount": a}
                    st.success("Saved!")
                    st.rerun()

        st.divider()
        if st.button("Logout"):
            logout()

    # --- MAIN CONTENT ---
    st.title(f"Welcome back, {first_name}!")

    tab1, tab2, tab3, tab4 = st.tabs(
        ["📊 Analytics", "🎯 Budget Planner", "🗑️ Recycle Bin", "🤖 AI Advisor"])

    df = get_active_transactions(user_email)
    budgets_df = get_user_budgets(user_email)

    # TAB 1: ANALYTICS (Enhanced with Score & Burn Rate)
    with tab1:
        if not df.empty:
            # 1. Financial Health Score
            score = calculate_financial_score(df, budgets_df)
            score_color = "red" if score < 50 else "orange" if score < 80 else "green"

            # Display Score
            st.markdown(f"""
                <div style="padding: 15px; border-radius: 10px; background-color: #f0f2f6; text-align: center; margin-bottom: 20px;">
                    <h3 style="margin:0;">🏆 Financial Health Score</h3>
                    <h1 style="color: {score_color}; font-size: 42px; margin: 0;">{score}/100</h1>
                    <small>{'Excellent! Keep it up!' if score >= 80 else 'Good start, but room to improve.' if score >= 50 else 'Critical: Review your spending.'}</small>
                </div>
            """, unsafe_allow_html=True)

            # 2. Metrics
            inc = df[df['type'] == 'Income']['amount'].sum()
            exp = df[df['type'] == 'Expense']['amount'].sum()
            c1, c2, c3 = st.columns(3)
            c1.metric("Income", f"₹{inc:,.2f}")
            c2.metric("Expense", f"₹{exp:,.2f}")
            c3.metric("Balance", f"₹{inc-exp:,.2f}")
            st.divider()

            # 3. Burn Rate Chart (Cumulative)
            st.subheader("📉 Monthly Burn Rate")
            if exp > 0:
                df['date_dt'] = pd.to_datetime(df['date'])
                current_month = datetime.now().strftime("%Y-%m")
                month_df = df[(df['date_dt'].dt.strftime(
                    "%Y-%m") == current_month) & (df['type'] == 'Expense')].sort_values('date')

                if not month_df.empty:
                    month_df['Cumulative Spend'] = month_df['amount'].cumsum()
                    fig_burn = px.area(
                        month_df, x='date', y='Cumulative Spend', title="Cumulative Spending this Month")
                    st.plotly_chart(fig_burn, use_container_width=True)
                else:
                    st.info("No expenses this month to show burn rate.")
            st.divider()

            # 4. Charts
            c_p, c_l = st.columns(2)
            with c_p:
                if exp > 0:
                    st.plotly_chart(px.pie(df[df['type'] == 'Expense'], values='amount',
                                    names='category', hole=0.4, title="Category Split"), use_container_width=True)
            with c_l:
                if exp > 0:
                    st.plotly_chart(px.bar(df[df['type'] == 'Expense'].groupby('date')['amount'].sum(
                    ).reset_index(), x='date', y='amount', title="Daily Spending"), use_container_width=True)

            st.subheader("Transaction History")
            if 'editor_data' not in st.session_state or set(st.session_state.editor_data['id']) != set(df['id']):
                st.session_state.editor_data = df.copy()
                st.session_state.editor_data['Select'] = False

            # Add Recurring Badge
            df_display = st.session_state.editor_data.copy()
            df_display['Recurring'] = df_display['is_recurring'].apply(
                lambda x: "🔄 Yes" if x == 1 else "No")

            edited_df = st.data_editor(df_display[['Select', 'id', 'date', 'type', 'category', 'amount', 'Recurring']], key="main_editor", hide_index=True, use_container_width=True, disabled=[
                                       "id", "date", "type", "category", "amount", "Recurring"], column_config={"Select": st.column_config.CheckboxColumn(required=True)})

            col_del, col_exp = st.columns([1, 4])
            with col_del:
                if st.button("🗑️ Trash Selected"):
                    ids = edited_df[edited_df['Select']]['id'].tolist()
                    if ids:
                        for i in ids:
                            soft_delete_transaction(i)
                        st.success(f"Moved {len(ids)} to Bin")
                        del st.session_state.editor_data
                        st.rerun()
            with col_exp:
                csv = df.to_csv(index=False).encode('utf-8')
                st.download_button("📥 Export CSV", csv, "data.csv", "text/csv")
        else:
            st.info("No data.")

    # TAB 2: BUDGETS
    with tab2:
        st.subheader("Set Category Limits")
        with st.form("budget"):
            c1, c2 = st.columns(2)
            base_cats = ["Food", "Rent", "Utilities",
                         "Entertainment", "Shopping"]
            history_cats = df['category'].unique(
            ).tolist() if not df.empty else []
            all_options = list(set(base_cats + history_cats)) + ["➕ Custom..."]

            b_cat_choice = c1.selectbox("Category", all_options)
            b_final_cat = c1.text_input(
                "Enter New Category") if b_cat_choice == "➕ Custom..." else b_cat_choice

            b_lim = c2.number_input("Limit (₹)", min_value=0.0)
            if st.form_submit_button("Set Budget"):
                if b_final_cat and b_lim >= 0:
                    set_budget(user_email, b_final_cat, b_lim)
                    st.success(f"Budget for '{b_final_cat}' set!")
                    st.rerun()

        st.divider()
        if not budgets_df.empty:
            st.dataframe(budgets_df[['category', 'limit_amount']],
                         hide_index=True, use_container_width=True)
            if not df.empty:
                exp_sum = df[df['type'] == 'Expense'].groupby('category')[
                    'amount'].sum()
                for _, r in budgets_df.iterrows():
                    s = exp_sum.get(r['category'], 0.0)
                    p = min(s/r['limit_amount'],
                            1.0) if r['limit_amount'] > 0 else 0
                    st.write(
                        f"**{r['category']}** (₹{s:,.0f} / ₹{r['limit_amount']:,.0f})")
                    st.progress(p)
        else:
            st.info("No budgets set.")

    # TAB 3: RECYCLE BIN
    with tab3:
        st.subheader("Recycle Bin")
        del_df = get_deleted_transactions(user_email)
        if not del_df.empty:
            del_df['Select'] = False
            res_editor = st.data_editor(del_df[['Select', 'id', 'date', 'category', 'amount']],
                                        key="res_editor", hide_index=True, use_container_width=True)

            c_r, c_d = st.columns(2)
            with c_r:
                if st.button("♻️ Restore"):
                    ids = res_editor[res_editor['Select']]['id'].tolist()
                    for i in ids:
                        restore_transaction(i)
                    st.success("Restored!")
                    st.rerun()
            with c_d:
                if st.button("🔥 Delete Forever"):
                    ids = res_editor[res_editor['Select']]['id'].tolist()
                    for i in ids:
                        permanent_delete_transaction(i)
                    st.success("Deleted!")
                    st.rerun()
        else:
            st.info("Bin Empty")

    # TAB 4: ADVISOR
    with tab4:
        st.caption("Ask specific questions about your spending.")
        if prompt := st.chat_input("Ask advisor"):
            st.session_state.messages.append(
                {"role": "user", "content": prompt})
            st.chat_message("user").write(prompt)
            if api_key:
                with st.spinner("Thinking..."):
                    summary = "Data..."
                    resp = st.session_state.chatbot.get_response(
                        user_email, prompt, {"financial_context": summary, "name": first_name})
                    st.session_state.messages.append(
                        {"role": "assistant", "content": resp})
                    st.chat_message("assistant").write(resp)

else:
    # AUTH
    st.title("SpendSmart Pro 🔒")
    st.caption("Secured with BCrypt Encryption")
    if st.session_state.auth_mode == 'login':
        email = st.text_input("Email")
        pwd = st.text_input("Password", type="password")
        if st.slider("Unlock", 0, 100) == 69 and st.button("Login"):
            u = check_user(email, pwd)
            if u:
                st.session_state.logged_in = True
                st.session_state.user_info = u
                st.query_params["session"] = create_session(email)
                st.rerun()
            else:
                st.error("Invalid Credentials")
        if st.button("Create Account"):
            st.session_state.auth_mode = 'signup'
            st.rerun()
    else:
        st.button("Back", on_click=lambda: st.session_state.update(
            auth_mode='login'))
        f = st.text_input("Name")
        e = st.text_input("Email")
        p = st.text_input("Pass", type="password")
        if st.slider("Verify", 0, 100) == 69 and st.button("Sign Up"):
            if create_user(e, p, f, "", "", datetime.now()):
                st.session_state.auth_mode = 'login'
                st.rerun()
