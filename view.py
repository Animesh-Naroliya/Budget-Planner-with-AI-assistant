import streamlit as st
from datetime import datetime

class AuthPage:
    def __init__(self, db_manager):
        self.db = db_manager

    def render(self):
        st.title("SpendSmart: Login/Sign Up")
        mode = st.radio("Select Mode", ["Login", "Sign Up"], horizontal=True)

        if mode == "Login":
            self._render_login()
        else:
            self._render_signup()

    def _render_login(self):
        st.subheader("Login")
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        
        slider_val = st.slider("Slide to unlock login", 0, 100, 0)
        
        if slider_val == 69:
            if st.button("Login Now", type="primary"):
                user = self.db.check_user(email, password)
                if user:
                    st.session_state['logged_in'] = True
                    st.session_state['user_info'] = user
                    st.rerun()
                else:
                    st.error("Invalid email or password.")
        else:
            st.caption("Slide to 69 to enable login.")

    def _render_signup(self):
        st.subheader("Create Account")
        c1, c2, c3 = st.columns(3)
        with c1: first = st.text_input("First Name")
        with c2: middle = st.text_input("Middle Name")
        with c3: last = st.text_input("Last Name")
        
        dob = st.date_input("Date of Birth", min_value=datetime(1900,1,1))
        email = st.text_input("Email")
        pass1 = st.text_input("Password", type="password")
        pass2 = st.text_input("Confirm Password", type="password")

        slider_val = st.slider("Verify you are human", 0, 100, 0)

        if slider_val == 69:
            if st.button("Sign Up", type="primary"):
                if pass1 != pass2:
                    st.error("Passwords do not match")
                elif self.db.check_email_exists(email):
                    st.error("Email already exists")
                else:
                    if self.db.create_user(email, pass1, first, middle, last, dob):
                        st.success("Account created! Switch to Login.")
                    else:
                        st.error("Error creating account.")

class DashboardPage:
    def __init__(self, db_manager, user_info):
        self.db = db_manager
        self.user = user_info
        self.email = user_info[0]
        self.first_name = user_info[2]

    def render(self):
        self._render_sidebar()
        self._render_main_view()

    def _render_sidebar(self):
        with st.sidebar:
            st.header(f"👤 {self.first_name}")
            st.divider()
            st.subheader("Add Transaction")
            with st.form("tx_form", clear_on_submit=True):
                date = st.date_input("Date")
                type_ = st.radio("Type", ["Expense", "Income"], horizontal=True)
                cat = st.selectbox("Category", ["Food", "Rent", "Salary", "Utilities", "Other"])
                amt = st.number_input("Amount", min_value=0.0)
                
                if st.form_submit_button("Save"):
                    self.db.add_transaction(self.email, date, type_, cat, amt)
                    st.success("Saved!")
                    st.rerun()
            
            st.divider()
            if st.button("Logout"):
                st.session_state['logged_in'] = False
                st.session_state['user_info'] = None
                st.rerun()

    def _render_main_view(self):
        st.title("Financial Dashboard")
        df = self.db.get_transactions(self.email)

        if df.empty:
            st.info("No transactions found. Add one in the sidebar!")
            return

        # KPIs
        income = df[df['type'] == 'Income']['amount'].sum()
        expense = df[df['type'] == 'Expense']['amount'].sum()
        
        c1, c2, c3 = st.columns(3)
        c1.metric("Income", f"${income:,.2f}")
        c2.metric("Expense", f"${expense:,.2f}")
        c3.metric("Balance", f"${(income-expense):,.2f}")

        st.divider()
        
        # Charts
        col_charts, col_data = st.columns([2, 1])
        with col_charts:
            st.subheader("Expenses Breakdown")
            if expense > 0:
                exp_data = df[df['type'] == 'Expense']
                st.bar_chart(exp_data, x="category", y="amount")
        
        with col_data:
            st.subheader("Recent Logs")
            st.dataframe(df[['date', 'type', 'category', 'amount']].sort_values('date', ascending=False), hide_index=True)