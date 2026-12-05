# Demo guide — every feature, every screen

This guide walks through the local demo of Advocate Assistant. The demo is already filled with
**synthetic** data (invented names, cases, documents and phone numbers), so every screen has
something to show. A captioned **video tour** of the same screens can be recorded at any time (see
the end of this page).

> Nothing in the demo is real. Payments are simulated (no money moves), emails are written to files
> (`backend/sent_emails/`), and the AI runs on a free local model (Ollama).

## 1. Start the demo

Open two terminals:

```bash
# Terminal 1 – the server (demo database: backend/demo.sqlite3)
cd backend
DJANGO_SETTINGS_MODULE=config.settings.demo .venv/Scripts/python.exe manage.py runserver 127.0.0.1:8000

# Terminal 2 – the app
cd frontend
VITE_API_PROXY_TARGET=http://127.0.0.1:8000 npx vite --port 5173
```

Then open **http://localhost:5173**. For new AI answers, start Ollama too (`ollama serve`); the
existing answers can be read without it.

**Filling a fresh demo database** (only once; it adds data and never deletes anything):

```bash
cd backend
DJANGO_SETTINGS_MODULE=config.settings.demo .venv/Scripts/python.exe manage.py migrate
DJANGO_SETTINGS_MODULE=config.settings.demo .venv/Scripts/python.exe manage.py seed_demo
```

The command refuses to run on anything but the demo settings, and refuses to run twice.

## 2. Logins

Every account uses the password **`Demo-Pass-2026!`**.

| Email | Who | Use it to see |
|---|---|---|
| `senior@demo.test` | Adv. Meera Joshi, owner of *Joshi Chambers* | everything a chamber can do |
| `junior@demo.test` | Adv. Rahul Deshmukh, junior | a junior's limited view, tasks, working copies |
| `junior2@demo.test` | Adv. Sneha Kulkarni, junior | work sent back for changes, a draft waiting for review |
| `clerk@demo.test` | Ganesh Pawar, staff | what staff can and cannot see |
| `client@demo.test` | Ramesh Patil, client | booking, appointments, chat |
| `client2@demo.test` | Sunita Kale, client (Marathi) | the client side in Marathi |
| `advocate2@demo.test` | Adv. Anil Shinde, Nagpur (verified) | forum author, an unfinished plan checkout |
| `advocate3@demo.test` | Adv. Priya Deshpande, Mumbai (verified, Marathi) | directory profile, forum, her own appointment |
| `advocate4@demo.test` | Adv. Kiran More (waiting for verification) | what an unverified advocate sees |
| `moderator@demo.test`, `moderator2@demo.test` | forum moderators | moderation queue, appeals |
| `admin@demo.test` | platform admin | the admin console |

## 3. Tour by screen

Each item says **where**, **what is already there** and **what to try**.

### Public pages (not logged in)

| Screen | Already there | Try |
|---|---|---|
| Home `/` | Welcome page | Switch **English / मराठी** at the top: the whole app changes language. |
| How it works `/how-it-works` | Plain explanation for advocates and clients | — |
| Find an advocate `/find` | Meera Joshi (Pune), Anil Shinde (Nagpur), Priya Deshpande (Mumbai) | Filter by district, practice area, language. The order never depends on a paid plan. |
| Advocate profile `/advocates/…` | Factual profile, verification badge, free slots | Pick a slot: it is held for a few minutes while you write the request. |
| Describe your problem `/describe` | — | Type a problem in Marathi or English; the app suggests the kind of advocate. It is guidance, not legal advice. |

### Senior advocate — `senior@demo.test`

| Screen | Already there | Try |
|---|---|---|
| **Dashboard** | Today's hearings, the next 7 days, past hearings whose diary is not updated, today's tasks and appointments, work waiting for your review, fees received, recent activity | Change the period; filter by junior; click any item to open it. |
| **Cases** | 15 cases: civil, family, criminal, consumer, cheque bounce, bail, writ; active, pending and disposed | Search "Gaikwad", use the saved filters *Urgent matters* and *Pending / stayed*, add a case. |
| **A case** (e.g. *Gaikwad vs. Municipal Corporation*) | Parties, CNR, stage, assigned juniors, fee, hearing diary, notes, timeline, written arguments with history | Record today's hearing with the next date; edit a recorded hearing (a reason is required and the old text is kept); send the client a WhatsApp/SMS reminder link. |
| **Case files** | Folders *Pleadings / Evidence / Orders*, a plaint with 2 versions, a site photo, a scanned vakalatnama with OCR text, an archived file | Upload a file, add a new version, open the OCR text, archive a file. |
| **Calendar** | Hearing dates and task deadlines (amber) | Switch Month / Week / List; click a hearing to open the case. |
| **Clients** | 11 clients (Marathi and English names) | Open *श्री. सुरेश गायकवाड*: the fees ledger. |
| **Client ledger** | Payments with receipts, expenses, balance, a voided payment | Record a payment and print the receipt (Marathi-safe PDF); send a payment reminder. |
| **Tasks** | 11 tasks in every column, overdue ones marked, comments | Use *Move to…* on a card; open the *Workload* view; reassign a junior's work. |
| **Reviews** | A junior's change to *Written arguments* with a comment, a junior's draft reply, task submissions | Open one: see the paragraph-by-paragraph difference, comment, approve or ask for changes (reason needed). |
| **Templates** | Built-in Marathi/English skeletons; an approved vakalatnama; *Our cheque-bounce demand notice* (chamber template) | Approve a template; start a draft from one. |
| **Draft editor** (case → drafts) | Marathi vakalatnama on the letterhead; a published demand notice | Fill placeholders from the case, change page setup, export Word/PDF, save to downloads. |
| **Downloads** | Chamber letterhead, saved draft | Upload a personal file. |
| **Tools** | A finished merge and an OCR job | Merge/split/rotate/compress PDFs, images → PDF, OCR in Marathi/Hindi/English, save the result into a case. |
| **Dictation** | — | Allow the microphone and speak Marathi or English (Chrome/Edge); try phonetic typing *namaskar → नमस्कार*. |
| **Appointments** | Accepted (with video link), requested, new time proposed, declined, cancelled | Accept the waiting request from Sunita Kale; propose another time. |
| **Availability** | Weekly hours and a day off ("Family function") | Add a day off or change hours. |
| **Messages** | Chats with Ramesh Patil (with a checklist PDF) and Sunita Kale | Reply, attach a file, search the chat. |
| **Research** | 2,140 public judgments and the Bharatiya Nyaya Sanhita | Search "cheque dishonour", open a judgment, bookmark a paragraph with a note. |
| **Saved research** | Folders *Cheque bounce* and *Bail*, bookmarks, followed topics | Follow a new topic. |
| **Assistant** | Earlier questions with sourced answers; one saved to the case *State vs. Jadhav*; feedback marks | Ask a new question (needs Ollama running); mark a source useful/wrong; report a missing law; export the research. |
| **Forum** | 4 discussions, 2 headlines, a poll, an own pin and a site pin, stances with reasons, a removed comment under appeal | Agree/disagree (reason required), vote, reply with a mention, bookmark, report a post. |
| **Team** | Senior, 2 juniors, clerk, a pending invitation | Change a permission, invite someone, revoke the invitation. |
| **Settings** | Approval rules, reminder days 3/1/0, own client-message wording, AI feedback sharing on, an active support-access grant | Turn an approval rule on/off; stop the support access. |
| **Activity (audit)** | Everything the chamber did, including support's logged look at the case list | Filter by person or action. |
| **Plan & billing** | *Chamber* plan (yearly) + *AI add-on*, 2 GST invoices, usage meters | Download an invoice PDF; try an upgrade (simulated payment). |
| **Advocate profile** | Listed in the directory, verified | Change practice areas or fee; hide from the directory. |
| **Notifications** | Tasks, reviews, appointments, forum, support | Mark all read. |
| **Help & support** | A billing ticket answered by the admin | Raise a new ticket. |
| **Account** | Password, two-factor login, sessions, **Your data**, **Delete my account** | Turn on 2FA with an authenticator app; export your data. Deleting the senior's account would close the whole chamber — try it only if you will press **Cancel deletion** afterwards. |

### Junior advocate — `junior@demo.test` / `junior2@demo.test`

* **Dashboard and Cases:** only the cases assigned to them (others are invisible — checked on the server).
* **Tasks:** move work along; *Submit for review*; a junior cannot approve their own work.
* **Rahul** has an in-progress task and a merged change; **Sneha** has a task sent back with *changes
  requested* and a draft reply waiting for the senior.
* Try: edit *Written arguments* in your own copy and submit it; the senior sees it in **Reviews**.
* **Account → Your data:** Rahul already has a finished data export to download.

### Staff — `clerk@demo.test`

* Works inside the chamber with only the permissions the senior switched on; the forum is not shown.
  Two tasks are assigned to the clerk (court fee, vakalatnama filing).

### Clients — `client@demo.test` / `client2@demo.test`

* **Home:** upcoming appointments, messages, shared files — nothing from the chamber's internal work.
* **Appointments:** each status, including a new time proposed by the advocate (accept or refuse it).
* **Messages:** chat with the advocate; download the checklist.
* **Find an advocate → book** a new consultation. Sunita's screens are in Marathi.
* **Describe your problem:** saved problem descriptions can be attached to a booking.

### Other advocates — `advocate2/3/4@demo.test`

* **Anil (advocate2):** author of the bail discussion; his comment was removed by a moderator and he
  appealed; a *Solo* plan checkout is started but not paid (shows as waiting).
* **Priya (advocate3):** Marathi interface, directory profile, an accepted appointment with Sunita.
* **Kiran (advocate4):** waiting for verification — cannot post in the forum or be listed until the
  admin approves.

### Moderators — `moderator@demo.test` / `moderator2@demo.test`

* **Forum → Moderation:** a pending report, the removed comment and Anil's appeal. The appeal must be
  decided by a **different** moderator than the one who removed it: log in as `moderator2` to decide it.
* Add a headline (title, own summary, link to the source — never copied article text).

### Platform admin — `admin@demo.test`

| Tab | Already there | Try |
|---|---|---|
| Overview | Totals and alerts | — |
| Verification | Kiran More's certificate waiting; Anil already approved | Approve or reject (reason required). |
| Users / Chambers | All demo accounts and chambers | Deactivate a user with a reason (then reactivate). |
| Plans & billing | Sample prices and limits; platform invoice details | Change a limit (sample prices only — the owner sets real ones). |
| Support tickets | Joshi Chambers' billing question (answered), Rahul's dictation question (open) | Reply to the open one. |
| Templates | The English affidavit marked reviewed | Review another. |
| Email texts | Password-reset email overridden in English | Edit a Marathi text. |
| Background jobs | OCR, merge, export, payment webhooks | — |
| Audit log | Every admin action | Search. |
| Support access | Joshi Chambers' 48-hour grant | Open the read-only case list (the chamber sees that you looked). |
| AI feedback | Shared signals from Joshi Chambers (no client text) | Turn a signal into an evaluation case. |
| Research → Library admin | Sources, sync settings, uploads, AI model settings | Upload an official PDF. |

## 4. The video tour

A captioned video (about 12 minutes) that logs in as each person above and explains every screen.
With the demo running:

```bash
cd frontend
npx playwright test -c playwright.tour.config.ts
```

The video is saved as `frontend/demo-tour-output/…/video.webm` (opens in Chrome, Edge, VLC). It is
not committed to git. `TOUR_SPEED=0.6` makes it faster.

## 5. Resetting the demo

The demo database is the file `backend/demo.sqlite3`; uploaded files are in `backend/private_media/`.
A copy taken before filling is kept at `C:\Users\Faraz\Backups\demo-before-seed-2026-12-05.sqlite3`.
To start over, stop the server, copy that file back over `backend/demo.sqlite3` and run `seed_demo`
again.
