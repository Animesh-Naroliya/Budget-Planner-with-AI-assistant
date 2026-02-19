# SpendSmart Pro :material/account_balance_wallet:

SpendSmart Pro is a high-performance, secure personal finance management dashboard with a built-in, context-aware AI Financial Advisor. It features advanced data analytics, budget tracking, a simulated tiered SaaS subscription model, and military-grade API key encryption.

## 🏃‍♂️ How to Run the App (Quick Start)

If you have already installed the dependencies and set up your `.env` file, you can start the application anytime by opening your terminal in the project folder and running:
* bash
   * ***streamlit run app.py***

## ✨ Key Features

* **Secure Authentication:** User accounts secured with BCrypt password hashing and an interactive "Slide to Unlock" HCI mechanism.
* **Comprehensive Analytics:** Real-time calculation of a "Financial Health Score," Monthly Burn Rate tracking, and visual breakdowns using Plotly.
* **Smart Transaction Management:** Log expenses and income with recurring transaction support. Transactions can be grouped smartly by Day, Month, or Category for a clean UI.
* **Budget Planner:** Set custom limits for spending categories and track adherence via visual progress bars.
* **Recycle Bin System:** Soft-delete transactions with the ability to restore or permanently delete them.
* **AI Financial Advisor (Powered by Groq & LangChain):** * Analyzes your specific spending context and budget limits.
    * **Strict Guardrails:** Programmed to politely decline general financial/stock market advice, restricted purely to analyzing the user's logged app data.
    * **Persistent Memory:** Chat history is saved to the SQLite database so conversations resume seamlessly across logins.
* **Enterprise-Grade API Security & Billing:**
    * **In-Memory Vault:** The master AI API key is encrypted using `cryptography.fernet` and decrypted only in server memory.
    * **Token System:** Users purchase tiered access (1 Day, 1 Month, etc.) via a simulated payment gateway and receive an Access Token instead of the raw API key.
    * **Prorated Refunds & Time Stacking:** Support for subscription cancellation with simulated refunds, and stacking durations for early renewals.

## 🛠️ Tech Stack

* **Frontend & Framework:** Python, Streamlit
* **Database:** SQLite3
* **Data Manipulation & Visuals:** Pandas, Plotly Express
* **AI / LLM:** LangChain, Groq API (`llama3-8b-8192`)
* **Security:** Bcrypt (Passwords), Cryptography (Fernet Encryption), Python-dotenv

## 📁 Project Structure

```text
spendsmart-pro/
│
├── app.py                 # Main Streamlit application and UI
├── chatbot.py             # LangChain AI agent logic and system prompts
├── secret_manager.py      # Utility script to encrypt/decrypt the .env file for GitHub
├── requirements.txt       # Python dependencies
├── .env                   # Hidden file containing the raw MASTER_GROQ_KEY
├── .gitignore             # Git ignore file (prevents uploading sensitive data)
└── README.md              # Project documentation
