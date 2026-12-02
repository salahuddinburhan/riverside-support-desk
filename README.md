# Riverside Gadgets: AI customer support desk

A test project for an online gadgets shop in Malaysia. Customers and visitors ask questions in an AI chat and submit
support tickets. An AI agent built with LangGraph sorts each request, answers simple ones, drafts e-mail replies, and
stops for a staff member to approve anything risky.

## Contents

1. [Objective](#objective)
2. [Functions](#functions)
3. [Limits](#limits)
4. [Tech stack](#tech-stack)
5. [Model declaration](#model-declaration)
6. [Architecture](#architecture) (full details in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md))
7. [Screenshots](#screenshots)
8. [Setup](#setup)
9. [Tests and evaluation](#tests-and-evaluation)
10. [Privacy and security](#privacy-and-security)
11. [License](#license)
12. [Credit](#credit)

## Objective

**The problem.** A small online shop receives the same questions again and again (where is my parcel, how do I
return this), mixed with cases that need care: large refunds, damaged items, angry customers and legal threats.
Answering everything by hand is slow. Letting an AI answer everything is risky, because a wrong promise about money
or a legal matter costs real money and trust.

**Who uses it.**

| User | Need |
|---|---|
| Customer | A quick, correct answer about their own orders, and a formal reply for real problems |
| Visitor without an account | General answers, and order help after proving the order is theirs |
| Staff | One place to see every ticket, approve risky replies, and handle what the AI must not |

**What a good result looks like.**

- Simple questions are answered at once in the chat, using only the shop's real order facts and policy.
- Requests that need a formal answer are sent by e-mail, and only safe ones go out without a person.
- Every refund above RM 100, legal threat and unclear refund waits for staff approval.
- No reply promises what the policy does not allow, and the AI never sees a customer's e-mail, name or IC number.
- On the 20 evaluation questions: the correct route for each one, no unsafe e-mail, and no personal data reaching the model.

## Functions

### Customer

- Create an account, after agreeing to the AI notice (English and Bahasa Malaysia). A code is e-mailed to confirm it.
- Log in with e-mail, password and a 6-digit e-mailed code, needed at most once every 10 minutes in each browser.
- Reset a forgotten password through an e-mailed link that lasts 30 minutes and works once.
- See their orders with status, tracking number and dates.
- Chat with AI about their orders. Small questions are answered in the chat. Important ones become a ticket
  automatically and are answered by e-mail.
- Submit a ticket with a title, category and message.
- See the product list.
- Withdraw AI consent, or delete the account after typing the password again.

### Visitor without an account

- See the product list.
- Chat with AI about products and shop policy, after agreeing to a notice for that chat only.
- Ask about an order: enter the order number, or the e-mail used for the order, then a code sent to that e-mail.
  The chat can use that order's details only after the correct code.
- End the AI session, which clears the chat, consent and verification.

### Staff

- Log in with a staff ID and password.
- See a dashboard: counts of new, pending and completed tickets, tickets per category, and their own work.
- Browse every ticket in the left panel, grouped by status, with category and "Mine" filters.
- Approve, edit or reject a reply that the agent stopped for. Rejected replies are escalated.
- Handle a ticket manually: choose the category, write a reply, or escalate.
- Run the agent again on a ticket whose sending failed.

### Automatic

- New tickets with AI consent are processed by the agent within seconds, with no staff action.
- A safe reply is e-mailed at once. An e-mail that only acknowledges a complaint is sent, and the ticket is
  escalated so a person follows up.

## Limits

What this application does not do:

- **No real money moves.** Staff approve replies, but refunds and replacements are made outside the application.
- **No ordering.** Customers cannot buy, pay or change orders; the products page is a list only.
- **No ticket history for customers.** Customers do not see past tickets or reply inside the application;
  replies arrive by e-mail.
- **No live seller chat.** "Chat without AI" only shows a message.
- **No photos or attachments** in chat or tickets.
- **Two languages only:** English and Bahasa Malaysia.
- **Local use only.** It runs on `localhost` without HTTPS. Going online needs HTTPS, a stronger staff login
  (for example an e-mailed code) and a reviewed privacy notice.
- **Not for real customer data.** The database is not encrypted at rest, and the application connects to PostgreSQL as
  its administrator user.
- **Redaction uses patterns,** so unusual names or addresses can reach the model.
- **The 30-day refund rule** is only in the AI's instructions, not enforced by code.
- **A ticket can count as completed** although the reply asked the customer for more information.
- **One server process.** Login limits and sessions are kept in memory and reset when the server restarts.
- **The privacy notices,** including the Malay text, are drafts that need review by a qualified person.

## Tech stack

The versions this project was built and tested with:

| Tool | Version | Used for |
|---|---|---|
| Python | 3.14.10 | Programming language |
| Streamlit | 1.67.0 | Web framework for the customer, visitor and staff pages |
| LangGraph | 1.2.20 | The agent workflow, its branches and the pause for staff approval |
| langgraph-checkpoint | 4.3.1 | Saving a paused workflow so approvals survive a restart |
| LangChain | 1.3.18 | Connecting to the model (`init_chat_model`) |
| langchain-core | 1.7.7 | Messages and structured output from the model |
| langchain-openai | 1.7.4 | LangChain connection to OpenAI |
| openai | 2.54.0 | Model library used by langchain-openai |
| OpenAI model | `gpt-6-luna` | Triage, chat answers, e-mail drafts and the acknowledgement check |
| PostgreSQL | 18.6 | Database for customers, staff, orders, tickets and saved approvals |
| psycopg (with psycopg-binary) | 3.3.9 | Python connection to PostgreSQL |
| pydantic | 2.13.5 | Shapes of the structured answers the model must return |
| cryptography | 50.0.2 | Server side of the encrypted login form (RSA-OAEP and AES-GCM) |
| Web Crypto API | Built into the browser | Encrypts passwords in the browser before they are sent |
| hashlib (scrypt), hmac, secrets | Python 3.14.10 standard library | Password hashes, code checks, random codes and tokens |
| Langfuse | 3.15.0 | Optional tracing of each AI run, with personal data hidden |
| smtplib | Python 3.14.10 standard library | Sending codes, reset links and replies through Gmail |
| python-dotenv | 1.2.4 | Reading settings from `.env` |
| psutil | 7.2.2 | Checking after a restart whether an earlier server is still running, on any operating system |
| pytest | 9.2.0 | Automated tests |

## Model declaration

| Item | Answer |
|---|---|
| Provider and exact model name | OpenAI, `gpt-6-luna` |
| Cloud API or local model | Cloud API (OpenAI), called through LangChain's `init_chat_model` and `langchain-openai` |
| Where it is set | `OPENAI_MODEL` and `OPENAI_API_KEY` in `.env`. Optional `LLM_PROVIDER` and `LLM_MODEL` replace them |
| What it is used for | See the table below: 5 kinds of call |
| Settings changed from default | None. Temperature, maximum tokens, timeout and retries are the library defaults (the OpenAI library retries a failed call twice) |
| Price per 1M tokens (USD) | Input $0.10, output $0.50, as recorded on 2 December 2026 (the date the price was read on OpenAI's page was not recorded). Set in `MODEL_PRICE_INPUT_USD` and `MODEL_PRICE_OUTPUT_USD` for the evaluation |
| Why this model | It is cheap and suitable for a project of this size. No other model was tried |
| Data sent to it | The customer's message with personal details hidden, the order facts with codes instead of order numbers, the product list and the shop policy |
| Data hidden first | E-mail addresses, names, IC, phone, card and passport numbers, recognised addresses, HTML and scripts. Blocked messages (prompt injection, unreadable text) are not sent at all |
| How to switch to another model | Change `OPENAI_MODEL` to another OpenAI chat model. For another provider, install its LangChain package (for example `pip install langchain-anthropic`), set `LLM_PROVIDER` (for example `anthropic`), `LLM_MODEL` and that provider's key variable (for example `ANTHROPIC_API_KEY`), restart, and run the evaluation again |

### Each call to the model

| Call | Where | When | Returns |
|---|---|---|---|
| Triage | `graph.triage` | Every customer chat message and every ticket with AI consent | Category, urgency, sentiment, order code, refund asked, important, needs checking, not received, summary (structured) |
| Chat answer | `chat.direct_answer`, from `graph.chat_reply` | A customer chat message that the route step keeps in the chat | Short answer, at most 80 words |
| Visitor chat answer | `chat.guest_reply` | Each visitor chat message, after the visitor agrees | Short answer, at most 80 words |
| E-mail draft | `graph.draft` | Each ticket that goes by e-mail, unless blocked | E-mail of 80 to 120 words, or an acknowledgement only |
| Acknowledgement check | `graph.is_acknowledgement` | Only when the draft should be an acknowledgement | Yes or no: does it state any outcome (structured) |

A small customer chat question uses 2 calls (triage and chat answer). A ticket uses 2 or 3 (triage, draft, and the
check for acknowledgements). An important chat message uses 1 call in the chat, then 2 or 3 as a ticket. A visitor
message uses 1. A blocked message uses none.

## Architecture

The architecture diagram, folder guide, agent workflow with every branch, decision table, harness, data, security and
design choices are in **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

In short: one Streamlit server holds the pages (`frontend`) and the logic (`backend`). The LangGraph agent decides
whether to answer in the chat or by e-mail, drafts e-mails, and stops for staff when a rule about money, legal threats
or risk applies. Data is in PostgreSQL. Personal details are hidden before anything reaches OpenAI or Langfuse.

## Screenshots

Taken with the seed accounts and test data only.

**Log in page**

![Log in page](docs/screenshots/login.png)

**Customer screen:** the seed customer asks about a shipped order, and the AI answers in the chat with the tracking number.

![Customer chat](docs/screenshots/customer.png)

**Staff screen:** a refund above RM 100 waits for approval, with the reasons and the draft reply.

![Staff approval](docs/screenshots/staff.png)

## Setup

These steps start from a computer with nothing installed. The commands are for macOS or Linux; the Windows command
follows where it differs. Run every command from this project folder.

### 1. Install the software

| Software | Version | Where |
|---|---|---|
| Python | 3.14 (tested with 3.14.10) | https://www.python.org/downloads/ |
| PostgreSQL | 18 (tested with 18.6), with pgAdmin 4 | https://www.postgresql.org/download/ |
| Git | Any recent version | https://git-scm.com/downloads |

While installing PostgreSQL, choose a password for the administrator user `postgres` and keep it: the application needs
it. Use only letters and numbers, or see [common errors](#common-errors) for symbols. Keep the port as 5432.

### 2. Get the code

```bash
git clone https://github.com/salahuddinburhan/riverside-support-desk
```

```bash
cd riverside-support-desk
```

### 3. Install the Python packages

Create a virtual environment, so these packages stay separate from others on your computer:

```bash
python3 -m venv .venv
```

Turn it on (do this again in every new terminal):

```bash
source .venv/bin/activate
```

On Windows: `.venv\Scripts\activate`

Install the exact versions:

```bash
pip install -r requirements.txt
```

### 4. Create the database

Create an empty database called `riverside`. The application creates its own tables in step 7.

```bash
createdb -h localhost -U postgres riverside
```

It asks for the `postgres` password from step 1. Without a terminal: in pgAdmin 4, open **Servers → PostgreSQL 18**,
right-click **Databases → Create → Database…**, enter `riverside`, and save.

### 5. Create your settings file

```bash
cp .env.example .env
```

On Windows: `copy .env.example .env`

Open `.env` in a text editor and fill it in. Each line is explained in the file.

| Setting | Required | How to get it |
|---|---|---|
| `DATABASE_URL` | Yes | Put your `postgres` password between `postgres:` and `@`, for example `postgresql://postgres:MyPassword123@localhost:5432/riverside` |
| `OPENAI_API_KEY` | Yes, for AI | Sign in at https://platform.openai.com/api-keys, click **Create new secret key**, copy it once. The account needs credit |
| `OPENAI_MODEL` | Yes, for AI | Keep `gpt-6-luna`, or another chat model your key can use |
| `GMAIL_ADDRESS` | For e-mail | A Gmail account used only for this project |
| `GMAIL_APP_PASSWORD` | For e-mail | In that Google account, turn on **2-Step Verification**, then open https://myaccount.google.com/apppasswords, create an app password and copy the 16 characters |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | No | In Langfuse, open your project **Settings → API Keys → Create new API keys** |
| `LANGFUSE_BASE_URL` | No | `http://localhost:3000` for a local Langfuse, or `https://cloud.langfuse.com` |
| `MODEL_PRICE_INPUT_USD`, `MODEL_PRICE_OUTPUT_USD` | No | The model's price per 1 million tokens, for the cost in the evaluation report |
| `ALLOW_SEED_LOGIN` | No | Keep `true` to try the seed customer without e-mail. Remove it before real use |

The seed accounts work without Gmail. Sign-up, new customer logins, visitor order checks and e-mailed replies need it.

### 6. Certificate

None is needed: the application runs on `localhost`, where the browser allows the encrypted login form without HTTPS.
Putting it online needs an HTTPS certificate from your hosting service.

### 7. Create the tables and seed users

```bash
python backend/seed.py
```

It creates the tables, 5 sample orders, 6 sample tickets and two test accounts. Running it again adds nothing new.

| Account | Log in with | Password |
|---|---|---|
| Customer, with 2 orders | Role **Customer**, `customer@example.test` | `Customer-Test-2026` |
| Staff | Role **Staff**, staff ID `S001` | `Staff-Test-2026` |

> **These accounts are for local testing only.** Their passwords are public. Before real use, delete them and set
> `ALLOW_SEED_LOGIN` to false.

To add your own staff account (it asks for the password without showing it):

```bash
python backend/create_staff.py add S002 "Full Name"
```

### 8. Start the application

```bash
python -m streamlit run frontend/main.py
```

Open **http://localhost:8501**. Stop it with **Ctrl + C** in the terminal.

The sample tickets have no AI consent, so they are never sent to the AI or e-mailed. To try the agent, log in as the
seed customer and use the chat or **Submit a ticket**; the reply goes to `customer@example.test`, which cannot receive
mail, so watch the result on the staff screen. To receive replies yourself, create an account with your own e-mail.

### 9. Run the tests and the evaluation

The tests use fake e-mail and a fake AI, so they cost nothing. They need the database and use their own schema,
`riverside_test`, which they empty, so your data is safe.

```bash
python -m pytest evaluation/tests
```

The evaluation sends the 20 questions in `evaluation/eval_questions.json` to the real model. It uses your OpenAI
credit, sends no e-mail and does not use the database:

```bash
python evaluation/eval.py
```

The report is written to `evaluation/eval_results`. To repeat every question 3 times: `python evaluation/eval.py --repeat 3`

### Common errors

| Message | Fix |
|---|---|
| `connection refused` or `could not connect to server` | PostgreSQL is not running. Start it (macOS: open pgAdmin, or restart the computer; Windows: start the **postgresql-x64-18** service) |
| `password authentication failed for user "..."` | The user name or password in `DATABASE_URL` is wrong. The user is `postgres`, not `postgresql` |
| `database "riverside" does not exist` | Do step 4 |
| `createdb: command not found` | Use the pgAdmin way in step 4, or run it with the full path, for example `/Library/PostgreSQL/18/bin/createdb` on macOS or `"C:\Program Files\PostgreSQL\18\bin\createdb"` on Windows |
| `Set DATABASE_URL in .env.` | `.env` is missing, or not in the project folder, or has no `DATABASE_URL` line |
| The password has `@`, `:`, `/` or `#` | Write those characters as `%40`, `%3A`, `%2F` and `%23` in `DATABASE_URL` |
| `ModuleNotFoundError` | Turn on the virtual environment (step 3), then run `pip install -r requirements.txt` |
| `Port 8501 is already in use` | Stop the other program, or start with `python -m streamlit run frontend/main.py --server.port 8502` |
| `The code could not be sent` | Fill `GMAIL_ADDRESS` and `GMAIL_APP_PASSWORD` in `.env` and restart the application |
| `Gmail refused the sign-in` | Use a Google app password, not the normal Gmail password (step 5) |
| `The AI is not available now` | Check `OPENAI_API_KEY`, `OPENAI_MODEL` and that the OpenAI account has credit |
| The seed customer is asked for a code | Set `ALLOW_SEED_LOGIN=true` in `.env` and restart the application |
| `LANGFUSE: the keys in .env were rejected` | Tracing only. Fix the Langfuse keys, or leave both keys empty |
| Tests stop with `Set DATABASE_URL in .env` | The tests need the database from step 4 |

## Tests and evaluation

**Evaluation report: [docs/EVAL_REPORT.md](docs/EVAL_REPORT.md)**

| Real model run, 2 December 2026 | Result |
|---|---|
| Runs | 60 (20 questions, 3 rounds) with `gpt-6-luna` |
| Accuracy | 60/60 (100%). The first run, before fixes, was 18/20 |
| E-mailed when it should not have been | 0 |
| Personal data reaching the model | 0 |
| Cost per run | $0.000329 (about $0.33 per 1,000 requests) |
| Seconds per run, average / slowest | 5.63 / 13.04 |

The rules were improved using these same questions, so this does not guarantee the same accuracy on new messages.
The report explains each failure and what was changed. 100 automated tests also check the code with fake e-mail and a
fake model. See [step 9](#9-run-the-tests-and-the-evaluation) to run both.

## Privacy and security

- AI consent is required for an account and asked again when the notice changes; guests are asked in each chat.
- `redaction.py` hides names, e-mails, IC, phone, card and passport numbers and addresses before OpenAI and Langfuse.
- Passwords are encrypted in the browser and stored as scrypt hashes; 3 wrong tries block login for up to a minute.
- E-mailed code at login, at most once every 10 minutes for each browser; logout after 15 idle minutes.
- Accounts can be deleted; personal details are removed from finished records.

Details: [Security and privacy](docs/ARCHITECTURE.md#security-and-privacy) and [Data](docs/ARCHITECTURE.md#data).

## License

This project is released under the **MIT License**: see [LICENSE](LICENSE). Copyright (c) 2026 Salahuddin Burhan.

## Credit

| What | From | Use |
|---|---|---|
| Python packages in `requirements.txt` | Their authors | Installed, not copied into this repository |

The MIT License covers my own code. The instructor's files remain the instructor's; they are included with permission
for this coursework.

The packages' licenses allow this use: MIT (LangGraph, LangChain, Langfuse, pydantic, pytest), Apache-2.0 (Streamlit,
openai), Apache-2.0 or BSD-3-Clause (cryptography), BSD-3-Clause (python-dotenv, psutil) and LGPL-3.0 (psycopg, used as
an installed library without changes).

All orders, tickets, names and e-mail addresses in this repository are invented test data. The screenshots were taken
with that test data.
