# Updated Workflow — Advocate Assistant Platform

Final business model (agreed):
- **Clients:** free. Find advocates, describe problem, request appointment, chat.
- **Advocates:** listed free. Pay a subscription only for the **personal assistant** software.
- **No commission, no paid ranking, no ratings.** Experience filter is calculated from enrolment date.
- **No client–advocate money on the platform.** Fees are paid offline/directly and only *recorded* by the advocate.
- **Only online payment = advocate subscription.**

> Diagrams below use Mermaid. In VS Code, install the "Markdown Preview Mermaid Support" extension and open preview (Ctrl+Shift+V).

---

## 1. Big picture

```mermaid
flowchart LR
    C[Client - free] -->|search / describe problem| D[Advocate Directory<br/>neutral order, experience filter]
    D -->|appointment request| A[Advocate]
    C <-->|chat + video link| A
    C -. fee paid offline / directly .-> A
    A -->|subscription - only online payment| P[Platform]
    A --> PA[Personal Assistant<br/>cases, hearings, reminders, juniors,<br/>drafting, utilities, AI, library, forum]
    J[Junior advocates] -->|commit & submit| PA
    A -->|review & merge| PA
```

## 2. Client journey

```mermaid
flowchart TD
    S[Open website] --> Q{How to search?}
    Q -->|Filters| F[City, court, practice area,<br/>language, mode, years of experience]
    Q -->|Describe problem| T[Type or speak in Marathi/Hindi/English]
    T --> FU[2-4 simple follow-up questions]
    FU --> M[Suggested practice area + location<br/>+ 'not legal advice' notice]
    F --> L[List of advocates - free & paid shown equally]
    M --> L
    L --> PR[Advocate profile - factual info only]
    PR --> SL[Pick consultation type + free slot]
    SL --> RQ[Send request with short note]
    RQ --> AD{Advocate decides}
    AD -->|Accept| OK[Confirmed - reminder sent<br/>fee shown as info, paid directly]
    AD -->|Propose new time| SL
    AD -->|Decline| L
    OK --> CH[Chat thread + documents + video link]
```

## 3. Advocate daily workflow

```mermaid
flowchart TD
    LG[Login] --> DB[Dashboard: today's hearings, appointments,<br/>tasks, reminders, pending reviews, fees due,<br/>active / disposed / pending counts]
    DB --> CS[Open case]
    CS --> HD[Record today's hearing:<br/>what happened, stage, order, next date]
    HD --> RM[Auto reminders created]
    RM --> CR[One tap: send date reminder to client<br/>WhatsApp/SMS pre-filled]
    CS --> DOC[Upload files / add notes]
    CS --> DR[Draft in editor or dictate]
    CS --> AI[Ask AI assistant - sections + judgments with sources]
    CS --> TK[Assign task to junior]
    CS --> FE[Record fee received - cash/UPI/bank]
```

## 4. Case lifecycle (stages are configurable per case type)

```mermaid
flowchart LR
    N[New case<br/>tags: civil/criminal/...<br/>source: platform / own client] --> ST[Stage 1 ... Stage N]
    ST --> H[Each hearing date:<br/>outcome + next date + order copy]
    H --> ST
    ST --> DSP[Disposed: allowed / dismissed /<br/>settled / withdrawn]
    DSP --> AR[Archived - history kept]
```

## 5. Junior work — GitHub-style (commit → pull request → merge)

```mermaid
sequenceDiagram
    participant S as Senior advocate
    participant B as Activity board
    participant J as Junior
    participant M as Official (main) version
    S->>B: Assign task "Draft written statement", deadline, priority
    B->>J: Notification
    J->>J: Accept → work on own copy (branch)
    J->>J: Commit "Added facts" / "Added para on limitation"
    J->>S: Submit for review (pull request) + note
    S->>S: See side-by-side changes, comment on paragraphs
    alt Needs changes
        S->>J: Request changes
        J->>J: Fix → commit → resubmit
    else Approved
        S->>M: Approve & merge (locked, recorded)
    end
    Note over J,M: If main changed meanwhile → conflict warning → junior updates copy first
    Note over J: A junior can never approve own work
```

Board columns: **To do → In progress → Submitted for review → Changes requested → Approved/Merged → Done**

Senior controls **approval rules**, e.g.:

| Action by junior | Needs senior approval? (default) |
|---|---|
| Internal note on case | No |
| Draft finalised | Yes |
| Hearing outcome / next date recorded | Yes |
| Message to client | Yes |
| Fee payment recorded | Yes |
| Upload document | No |

## 6. Drafting & utilities

```mermaid
flowchart LR
    IN[Start] --> TP[Template e.g. Vakalatnama<br/>'Fill from case']
    IN --> DI[Dictate - Marathi/Hindi/English]
    IN --> BL[Blank draft]
    TP --> ED[Multilingual editor<br/>court-format preset]
    DI --> ED
    BL --> ED
    ED --> RV[Review / merge if junior]
    RV --> EX[Export DOCX / PDF / Print]
    U[PDF tools] --> U1[Image→PDF, merge, split, rotate,<br/>compress, OCR searchable PDF,<br/>PDF→Word, Word→PDF]
```

## 7. AI research flow (no made-up citations)

```mermaid
flowchart TD
    Q[Advocate describes facts<br/>+ court/state + date of incident] --> R[Search library: keyword + meaning]
    R --> P[Only sources the advocate may see]
    P --> G[AI writes answer using retrieved text only]
    G --> V{Every citation found<br/>in database?}
    V -->|Yes| O[Answer: issues, sections old/new code,<br/>judgments with paragraph links, gaps]
    V -->|No| X[Remove / mark 'unverified' / 'no source found']
    O --> SV[Save to case / export]
```

## 8. Forum

```mermaid
flowchart LR
    NW[Headline / judgment] --> DS[Start discussion]
    DS --> CM[Threaded comments]
    DS --> VT[Agree / Disagree + written reason]
    DS --> PN[Pin own discussion - 1 active, 48 h]
    CM --> RP[Report → moderation queue]
```

## 9. Money flow

| Money | Through platform? | How |
|---|---|---|
| Advocate subscription | **Yes** | Razorpay/Cashfree subscription (test mode during development) + GST invoice |
| Client consultation fee | **No** | Paid directly (cash/UPI/bank); advocate records it in ledger |
| Commission / lead fee | **None** | — |

## 10. Development order & cost

| Phase | What | Cost during development |
|---|---|---|
| 0 | Setup, architecture, docs | ₹0 |
| 1 | Accounts, chambers, juniors, permissions | ₹0 |
| 2 | Cases, clients, hearings, reminders, dashboard, fees ledger | ₹0 (WhatsApp/SMS via click-to-send links) |
| 3 | Tasks, activity board, commit/review/merge | ₹0 |
| 4 | Documents, editor, templates, vakalatnama, export | ₹0 |
| 5 | Dictation, Marathi typing, PDF tools, OCR | ₹0 (browser speech + Tesseract) |
| 6 | Directory, problem description, appointments, chat (behind switch until lawyer review) | ₹0 |
| 7 | Research library (free public judgments + bare acts) | ₹0 |
| 8 | AI assistant | ₹0 (Ollama local model) |
| 9 | Forum | ₹0 |
| 10 | Subscriptions + admin | ₹0 (Razorpay test mode) |
| 11 | Hardening for pilot | ₹0 locally |

**First real costs appear only at pilot launch:** domain (~₹800–1,000/yr), a small Indian cloud server (~₹1,500–3,000/month to start), and later AI, WhatsApp API and email as usage grows. Before switching on the public client directory: a written opinion from a lawyer on Bar Council rules (budget for this).

**Laptop needed for zero-cost development:** 16 GB RAM recommended (Docker + local AI model). With 8 GB, skip the local AI model until Phase 8, or use a smaller model.
