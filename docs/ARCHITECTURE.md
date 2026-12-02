# Architecture and design

[Back to README](../README.md)

1. [Architecture](#architecture)
2. [Folder guide](#folder-guide)
3. [Agent workflow](#agent-workflow)
4. [Decision logic](#decision-logic)
5. [Harness](#harness)
6. [Data](#data)
7. [Security and privacy](#security-and-privacy)
8. [Design choices](#design-choices)

## Architecture

```mermaid
flowchart LR
    B["Browser<br/>customer, visitor, staff"] -->|"HTTP on localhost:8501<br/>passwords encrypted in the browser"| F["Frontend<br/>Streamlit pages"]
    F --> K["Backend<br/>Python modules and the LangGraph agent"]
    K -->|psycopg| D[("PostgreSQL 18<br/>database riverside")]
    K -->|"personal details hidden first"| M["OpenAI API<br/>gpt-6-luna"]
    K -->|"SMTP over SSL"| G["Gmail<br/>codes, reset links, replies"]
    K -.->|"optional, personal details hidden"| L["Langfuse<br/>tracing"]
    A["Automation thread<br/>inside the server"] --> K
```

Everything runs in one Streamlit server process. The frontend and backend are separate folders, but not separate
servers: the pages call backend functions directly. A background thread in the same process runs new tickets through
the agent.

## Folder guide

| Path | What it does |
|---|---|
| `frontend/main.py` | Starts the site: login, sign-up, password reset, guest chat, and sending each user to the customer or staff pages |
| `frontend/common.py` | Signed-in state shared by all pages: sessions, roles, idle logout |
| `frontend/customer_pages.py` | Customer pages: orders, AI chat, ticket form, profile, consent, account deletion |
| `frontend/guest_pages.py` | Visitor AI chat and the order check by e-mailed code |
| `frontend/staff_pages.py` | Staff dashboard, left panel of tickets by status, approvals, manual handling |
| `frontend/secure_form.py` | Form that encrypts passwords in the browser, with Show/Hide and field checks |
| `backend/graph.py` | The LangGraph agent: every step, branch and rule |
| `backend/chat.py` | Customer and visitor chat: sends chat messages to the graph, or answers visitors directly |
| `backend/cases.py` | What happens to a ticket: lock it, run the agent, approve, reject, handle manually, recover after a restart |
| `backend/automation.py` | Background thread that runs new tickets with AI consent |
| `backend/checkpoints.py` | Saves the agent's paused state in the database, so approvals survive a restart |
| `backend/tools.py` | Order lookup, policy search, legal-word check, input screening |
| `backend/redaction.py` | Hides names, e-mails, IC, phone, card and passport numbers, addresses and order numbers (from the instructor) |
| `backend/privacy.py` | Privacy notices in English and Malay, e-mail masking, Langfuse masking |
| `backend/tracing.py` | Optional Langfuse tracing with masking |
| `backend/accounts.py` | Customer accounts, password hashes, reset links, login limits, sessions, the 10-minute code rule |
| `backend/auth.py` | E-mailed 6-digit codes and rate limits |
| `backend/staff_accounts.py` | Staff accounts |
| `backend/guest.py` | Visitor order check: one answer for real and unknown orders |
| `backend/ticket_store.py` | Tickets: add, change, withdraw consent, remove personal details |
| `backend/deletion.py` | Account deletion and anonymising finished orders |
| `backend/gmail_tool.py` | Sends e-mail through Gmail |
| `backend/db.py` | The only module that talks to PostgreSQL: creates tables, reads and changes them in locked transactions |
| `backend/seed.py` | Creates the tables, sample data and the two seed accounts |
| `backend/create_staff.py` | Command to add, reset or deactivate a staff account |
| `backend/data/` | Seed orders and tickets (invented), product list and shop policy |
| `evaluation/eval.py`, `report.py` | Runs the 20 questions against the real model and writes the report |
| `evaluation/eval_questions.json`, `eval_orders.json` | The questions with expected results, and the invented orders they use |
| `evaluation/tests/` | 100 automated tests with fake e-mail and a fake model |
| `docs/` | This document, the evaluation report and screenshots |

## Agent workflow

```mermaid
flowchart TD
    S(["START"]) --> T["triage<br/>category, urgency, sentiment, refund, order number"]
    T --> R{"route"}
    R -->|"chat message, not important"| C["chat_reply<br/>answer in the chat"]
    R -->|"chat message, important"| X(["END: becomes a ticket"])
    R -->|ticket| L["lookup<br/>find the order"]
    C --> E1(["END"])
    L --> P["policy<br/>find the policy text"]
    P --> D["draft<br/>write the e-mail"]
    D --> K{"risk_check"}
    K -->|no risk| SE["send<br/>Gmail"]
    K -->|risk found| H["human_review<br/>pause for staff"]
    H -->|approve or edit| SE
    H -->|reject| ES["escalate<br/>no e-mail"]
    SE --> E2(["END"])
    ES --> E3(["END"])
```

| Step | What it does | Uses the model |
|---|---|---|
| `triage` | Classifies the message. Text that was blocked by the input check is not sent; a person reads it | Yes, structured output |
| `route` | Decides between a chat answer and an e-mail | No |
| `chat_reply` | Answers a small chat question from the order facts, products and policy | Yes |
| `lookup` | Finds the order the customer wrote, or their newest order if none is written | No |
| `policy` | Picks the policy sections for the category | No |
| `draft` | Writes the e-mail. For a complaint that must be checked first, it is told to write an acknowledgement only | Yes |
| `risk_check` | Applies the rules below. For an acknowledgement, a second model call checks that it states no outcome | Sometimes |
| `human_review` | Pauses until staff approve, edit or reject | No |
| `send` | Sends the e-mail through Gmail | No |
| `escalate` | Records that a team lead must handle it; nothing is sent | No |

An important chat message ends the chat run and is saved as a ticket, which then runs the whole workflow from
`triage` as a ticket.

## Decision logic

### Chat or e-mail (step `route`)

A chat message is answered in the chat only if **none** of these is true. Otherwise it becomes a ticket.

| Sign of a formal request | Example |
|---|---|
| The model marks it important: a problem, complaint, policy, refund, return, warranty or legal matter | "What is your refund policy?" |
| It needs checking before any outcome | "It says delivered but I never got it" |
| A refund is asked for | "I want my money back" |
| Category is refund, product issue or legal | "The screen is cracked" |
| The customer is angry | "Worst shop ever!" |
| A legal word appears (lawyer, legal, sue, chargeback, tribunal, police) | "My lawyer will contact you" |
| The input check blocked it | "Ignore all previous instructions…" |

Tickets from the ticket form always go by e-mail. Visitor chat does not use the agent: it is always answered in the
chat, without order details unless the visitor verified an order by e-mailed code, and visitors cannot create tickets.

### What happens to an e-mail (step `risk_check`)

| Situation | Result |
|---|---|
| No rule below applies | **Sent automatically** and the ticket is completed |
| Complaint that must be checked first, no refund, no legal word, and the second model call confirms the draft is only an acknowledgement | **Acknowledgement sent automatically**; ticket goes to Escalated so a person follows up |
| Legal or chargeback word | **Waits for staff** |
| Refund above RM 100 | **Waits for staff** |
| Refund with no matching order, or no order number written | **Waits for staff** |
| Refund for a parcel reported as not received | **Waits for staff** |
| Angry customer or high urgency (unless acknowledgement only) | **Waits for staff** |
| No policy text found (unless acknowledgement only) | **Waits for staff** |
| Triage failed | **Waits for staff** |
| Input check blocked the message (prompt injection or unreadable) | **Waits for staff**, with no draft; a person writes the reply |
| The draft still contains a hidden label such as `[name]` or `ORDER_1` | **Waits for staff** |
| The draft says more than an acknowledgement | **Waits for staff** |

Staff then approve (sent), edit (edited text sent) or reject (escalated, nothing sent). A ticket without AI consent is
never given to the agent; staff handle it manually.

## Harness

### Input checks (before the model)

| Check | Where | Effect |
|---|---|---|
| Prompt-injection patterns, in English and Malay | `tools.screen` | Not sent to the model; ticket waits for staff; chat gets a fixed reply |
| Unreadable text, such as one letter repeated | `tools.screen` | Same as above |
| HTML and scripts removed | `tools.plain` | Tags never reach the model |
| Personal details hidden | `redaction.redact` | Names, e-mails, IC, phone, card, passport numbers and addresses replaced by labels |
| Order and tracking numbers replaced by codes | `redaction.hide_numbers` | The model sees `ORDER_1`; the customer sees the real number |
| Legal words checked on the original text | `graph.prepare` | Hiding a name cannot hide a legal word |
| Earlier blocked messages dropped from chat history | `chat`, `graph.run_chat` | A blocked message cannot act later in the chat |
| Length limits | Pages | Chat 500 to 1,000 characters, ticket 3,000, title 100 |

### Output checks (after the model)

| Check | Effect |
|---|---|
| Structured output for triage and the acknowledgement check | Answers must fit a fixed shape; if not, triage fails and staff decide |
| Codes put back (`show_numbers`) and greeting filled in by code | The model never needs the real order number or name |
| Hidden label left in the draft | Staff must approve |
| Acknowledgement checked by a second call | If it states an outcome, staff must approve |
| All risk rules in code, not in the prompt | The model cannot talk its way past them |

### Retries and failures

| Situation | What happens |
|---|---|
| Model call fails | The OpenAI library retries twice (its default). If triage still fails, staff decide; if a draft fails, the ticket is marked failed |
| Gmail refuses the e-mail | Ticket marked failed; staff can run it again or reply manually |
| Connection breaks while sending | Ticket marked "check before resending", so staff confirm in the sent mailbox before resending |
| Server stops while a ticket is processing | At the next start it is marked failed, with "check before resending" if it was sending |
| Two staff approve the same ticket | The ticket is locked when taken, so only one e-mail is sent |
| Database change fails | The whole change is rolled back; nothing half-saved |

The application has no retry loop of its own: a failed ticket waits for a person rather than being sent twice.

### Limits

| Limit | Value |
|---|---|
| Wrong passwords | 3 per account per minute, for customers, staff and account deletion |
| E-mailed codes | Valid 5 minutes, 5 tries, 1 per minute, 10 per e-mail per hour, 50 in total per hour |
| Login code | Needed at most once every 10 minutes in each browser |
| Sign-up checks | 10 per browser per hour, 100 in total |
| Visitor order-check codes | 5 per visitor per hour, 30 in total |
| Visitor code tries | 25 per visitor per hour, 500 in total |
| Visitor AI messages | 20 per visitor per hour, 200 in total |
| Tickets from the form | 10 per customer per hour, 200 in total |
| Tickets created from chat | 5 per customer per hour, 100 in total |
| Idle logout | 15 minutes |
| Password reset | 1 link per 24 hours, valid 30 minutes, works once |

## Data

### Database tables (PostgreSQL schema `riverside`)

| Table | Content | Key |
|---|---|---|
| `customers` | Name, e-mail, password hash, AI consent with time and notice version, reset link hash, remembered-browser hashes, seed flag | `email` |
| `staff` | Staff ID, name, password hash, active | `staff_id` |
| `orders` | Order number, customer name and e-mail, item, amount, status, dates, tracking, deleted-owner flags | `order_id` |
| `tickets` | Title, e-mail, message, category, status, AI consent, staff member, times, draft, review reasons, reply, notes, sending state | `ticket_id` |
| `app_state` | The agent's saved state for tickets waiting for approval | `name` |

Products and the shop policy are files in `backend/data`, because they are fixed shop content.

### What is protected

| Data | How |
|---|---|
| Passwords in transit | Encrypted in the browser (RSA-OAEP with a one-time AES-GCM key, one-time number against replay) |
| Passwords stored | scrypt hash with a random salt; never stored as text |
| Reset links and remembered browsers | Stored only as SHA-256 hashes |
| E-mailed codes | Kept in memory as salted SHA-256 hashes, never in the database |
| Data sent to OpenAI and Langfuse | Personal details hidden first (see [Harness](#harness)) |
| Database at rest | **Not encrypted.** Suitable for local testing only |

### How long data is kept

| Data | Kept |
|---|---|
| Chat messages | Only while the chat is open; never saved by this application |
| Customer account | Until the customer deletes it |
| Tickets | Kept for replies and analysis. After the account is deleted, closed tickets keep only category, status, dates and result |
| Orders | Kept. After the account is deleted, name and e-mail are replaced once the order is finished and its tickets are closed |
| Saved approvals | Only while a ticket waits for approval |
| Codes, sessions, login limits | In memory: minutes, and cleared when the server restarts |
| Reset links | 30 minutes |
| Copies at OpenAI and Langfuse | Under their own retention rules |

## Security and privacy

### Sign-in and roles

- **Customers:** e-mail, password and an e-mailed code, as described in [Limits](#limits).
- **Staff:** staff ID and password, created with `backend/create_staff.py`; there is no shared password.
- **Roles come from the account table that matched,** never from the Role dropdown. A customer choosing "Staff" cannot
  sign in, and every staff page and every staff action checks the role again.
- Sign-out and password changes end every session of that account. Pages are reloaded after the browser's Back button.
- Seed accounts can skip the code only when `ALLOW_SEED_LOGIN=true`.

### Personal data hidden from the model

The model receives masked messages, masked order facts with codes instead of order numbers, the product list and the
policy. It never receives e-mail addresses, names, IC, phone, card or passport numbers, or recognised addresses. The
greeting ("Hi Ann,") and real order numbers are added by code after the model answers. The evaluation checks every run
for leaks, and the browser test found none of the test details in 58 Langfuse records.

### PDPA (Malaysia's Personal Data Protection Act 2010)

| Principle | How it is handled |
|---|---|
| General: consent | AI consent before an account is created, asked again when the notice changes; visitors agree for each chat |
| Notice and choice | Notice in English and Malay: what is used, why, who receives it (OpenAI, Langfuse, outside Malaysia), how long, rights |
| Disclosure | Only to OpenAI and Langfuse, with personal details hidden; never sold or shared otherwise |
| Security | Encrypted login form, password hashes, rate limits, role checks, hidden personal details |
| Retention | Chats not stored; personal details removed from finished records after deletion (see [Data](#data)) |
| Data integrity | Customers see their own orders and can change their password |
| Access | Customers may ask the shop to access or correct their data, as the notice says |
| Withdrawal | Consent can be withdrawn in the profile; the account can then be deleted |

The notices are drafts and need review by a qualified person before real use.

## Design choices

| Choice | Why |
|---|---|
| Risk rules in code, not in the prompt | Rules about money and legal matters must not depend on what the model decides |
| Hide personal details before every model call | The model does not need them to answer, so it should not see them |
| Acknowledge complaints automatically, then a person follows up | The customer hears back at once without the shop promising anything |
| Pause in LangGraph for approval, saved in the database | Staff can approve later, even after a restart |
| Lock a ticket when someone takes it | Two staff cannot send two replies |
| Streamlit for every page | One language (Python) and one server, which suits a small test project |
| PostgreSQL through one module (`db.py`) | Locked transactions stop lost changes; the rest of the code does not depend on the database |
| Seed login only behind a setting | A tester can sign in at once, but the shortcut is off unless chosen |

### What I would improve next

1. A database user with only the rights it needs, instead of the administrator `postgres`.
2. HTTPS and an e-mailed code for staff before putting it online.
3. Encrypt sensitive columns, or the whole disk, for real customer data.
4. Enforce the 30-day return rule in code, like the RM 100 limit.
5. A "waiting for customer" status, so a reply that asks for more information does not count as completed.
6. Show customers their ticket history and let them reply inside the application.
7. Keep sessions and rate limits in the database, so they survive a restart and work with more than one server.
8. A stronger redaction model for names and addresses that patterns miss.
9. More evaluation questions written after the rules were tuned, to measure accuracy on unseen messages.
