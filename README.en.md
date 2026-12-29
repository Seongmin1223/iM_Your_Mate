[한국어](README.md) · **English**

# iM your mate · Banking assistant prototype

**You already told the assistant your salary. Why type it into a loan form again?**

For a renter preparing a housing deposit loan, the conversation and the application belong to one task. The assistant uses a visible memory notebook and sample account data to prepare a draft. The customer can review the entries, correct them and fill in the gaps.

![Choose a character, open the housing loan topic and review the prefilled draft](docs/showcase/flow-en.png)

*Team prototype for people in their twenties and thirties. Accounts, rates and limits are simulated. No applications are submitted.*

## Where the user stays in control

- **Switching advisers.** A daily companion handles everyday questions. When a specialist can help, the customer can accept or decline a handoff. Mentioning a character by name alone need not switch the conversation.
- **Remembering details.** Customers can inspect and remove saved notes. A new conversation can reset the chat context while keeping the task board and notebook.
- **Preparing a form.** The draft is editable. The tracker distinguishes preparation by the assistant, checks with public agencies and review by the bank.

## Two scenarios to try

1. **Renting a home.** Choose 똑디 선배 and open the rental deposit loan example. Review the draft. For a contract concern, the safety specialist offers a checklist and links to public verification services.
2. **Needing cash before maturity.** Ask about needing KRW 1 million for two weeks while holding KRW 1.8 million in a savings plan. The comparison uses product rules and formulas for the figures. The user can opt into a reminder.

| Specialist | Scope |
| --- | --- |
| 똑디 선배 | Loans, credit and housing |
| 단디 선배 | Spending, benefits and travel |
| 우디 | Savings, assets and insurance |
| iM꺽정 | Contracts and fraud alerts |

## Run locally

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

On Windows, activate the environment with `.venv\Scripts\Activate.ps1`. Leave model keys blank for mock responses. Configuring a provider can send conversation data to an external service and incur charges. Use fictional data.

Open [the demo](http://localhost:8000) or [interactive API reference](http://localhost:8000/docs). Run `pytest -q` from the backend directory.

## Implementation guide

[Frontend](frontend/) · [FastAPI backend](backend/app/) · [Korean engineering reference](README.md)

The browser receives streamed turns from `POST /api/chat/stream`. Session endpoints restore messages, tasks and memory. The prefill endpoint returns a draft based on the mock account and saved notes. Scheduled demo events can surface reminders. The reward system uses noncash items for customization. For model routing, trigger configuration and the full endpoint table, see the Korean reference.
