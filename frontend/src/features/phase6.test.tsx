import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fakeApi, loggedOut, meFixture } from "../test/fakeApi";
import { renderRoute } from "../test/render";

afterEach(() => vi.unstubAllGlobals());

const reference = {
  "GET /reference/practice-areas/": { body: [{ code: "family", name_en: "Family / matrimonial", name_mr: "कौटुंबिक / वैवाहिक" }] },
  "GET /reference/courts/": { body: [{ code: "district-pune", name_en: "District and Sessions Court, Pune", name_mr: "जिल्हा व सत्र न्यायालय, पुणे", level: "district", state: "Maharashtra", district: "Pune" }] },
};
const advocate = {
  public_id: "a1", full_name: "Adv. Meera Joshi", enrolment_number: "MAH/1/2010", enrolment_date: "2010-06-01", years_of_experience: 16,
  verified: true, state_bar_council: "Bar Council of Maharashtra & Goa", bar_association: "", qualifications: "LL.B.",
  practice_areas: [{ code: "family", name_en: "Family / matrimonial", name_mr: "कौटुंबिक / वैवाहिक" }],
  courts: [{ code: "district-pune", name_en: "District and Sessions Court, Pune", name_mr: "" }], other_courts: "",
  languages: ["mr", "en"], city: "Pune", district: "Pune", state: "Maharashtra", consultation_modes: ["online", "in_person"], consultation_fee: "1000.00",
};

describe("public directory", () => {
  it("is closed while the feature flag is off", async () => {
    fakeApi({ "GET /auth/me/": loggedOut, "GET /site/config/": { body: { public_directory: false } } });
    await renderRoute("/find");
    expect(await screen.findByText(/The advocate directory is not open yet/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Find an advocate" })).not.toBeInTheDocument();
  });

  it("lists factual profiles with the neutral-order note and filters through the URL", async () => {
    const { calls } = fakeApi({
      ...reference,
      "GET /auth/me/": loggedOut,
      "GET /site/config/": { body: { public_directory: true } },
      "GET /directory/advocates/": { body: { count: 1, page: 1, page_size: 20, results: [advocate], order_note: "" } },
    });
    await renderRoute("/find?practice_area=family");
    expect(await screen.findByRole("link", { name: "Adv. Meera Joshi" })).toHaveAttribute("href", "/advocates/a1");
    expect(screen.getByText("16 years since enrolment")).toBeInTheDocument();
    expect(screen.getByText("Enrolment verified by platform")).toBeInTheDocument();
    expect(screen.getByText(/Paid plans never change the order/)).toBeInTheDocument();
    expect(screen.queryByText(/rating|review|best/i)).not.toBeInTheDocument();
    expect(calls.find((c) => c.path === "/directory/advocates/")?.query).toBe("practice_area=family");
    await userEvent.selectOptions(screen.getByLabelText("District"), "Pune");
    expect(calls.filter((c) => c.path === "/directory/advocates/").at(-1)?.query).toContain("district=Pune");
  });
});

describe("booking", () => {
  it("holds a time, shows the countdown and sends the request", async () => {
    const start = "2026-12-07T17:30:00+05:30";
    const held = { public_id: "ap1", advocate: { public_id: "a1", full_name: "Adv. Meera Joshi" }, client: { public_id: "u1", full_name: "Ramesh" }, my_role: "client", start, end: "2026-12-07T18:00:00+05:30", mode: "online", status: "held", hold_expires_at: new Date(Date.now() + 600_000).toISOString(), original_start: null, proposed_by_advocate_note: "", decline_reason: "", fee_display: "1000.00", thread: null, created_at: "" };
    const { calls } = fakeApi({
      ...reference,
      "GET /auth/me/": { body: meFixture({ account_type: "client", membership: null, can_have_advocate_profile: false }) },
      "GET /notifications/unread-count/": { body: { unread: 0 } },
      "GET /site/config/": { body: { public_directory: true } },
      "GET /directory/advocates/a1/": { body: { ...advocate, fee_note: "" } },
      "GET /directory/advocates/a1/slots/": { body: [{ start, end: "2026-12-07T18:00:00+05:30", modes: ["online"] }] },
      "POST /appointments/hold/": { status: 201, body: held },
      "GET /me/problems/": { body: [] },
      "POST /appointments/ap1/request/": { body: { ...held, status: "requested" } },
      "GET /appointments/ap1/": { body: { ...held, status: "requested", note: "Custody", problem: null, meeting_url: "" } },
    });
    await renderRoute("/advocates/a1");
    expect(await screen.findByText(/Fee: ₹1,000, payable directly to the advocate/)).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "17:30" }));
    await userEvent.click(screen.getByRole("button", { name: /Continue with 07-12-2026 17:30/ }));
    expect(await screen.findByRole("timer")).toHaveTextContent(/kept for you/);
    expect(calls.find((c) => c.path === "/appointments/hold/")?.body).toEqual({ advocate: "a1", start, mode: "online" });
    await userEvent.type(screen.getByLabelText(/Short note/), "Custody");
    await userEvent.click(screen.getByRole("button", { name: "Send request" }));
    expect(await screen.findByText("Waiting for advocate")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/appointments/ap1/request/")?.body).toEqual({ note: "Custody" });
  });
});

describe("describe your problem", () => {
  it("shows suggestions, follow-up questions and the disclaimer", async () => {
    fakeApi({
      ...reference,
      "GET /auth/me/": loggedOut,
      "GET /site/config/": { body: { public_directory: true } },
      "POST /directory/triage/": { body: { practice_areas: ["family"], district: "", source: "rules", disclaimer: "This is only to help you find an advocate. It is not legal advice.",
        follow_up: [{ key: "where", question: "Which district is this about?", kind: "district" }, { key: "when", question: "When did it happen (roughly)?", kind: "date" }] } },
    });
    await renderRoute("/describe");
    await userEvent.type(await screen.findByLabelText("Your problem"), "divorce and custody");
    await userEvent.click(screen.getByRole("button", { name: "Suggest advocates" }));
    expect(await screen.findByText("Advocates who handle: Family / matrimonial")).toBeInTheDocument();
    expect(screen.getByLabelText("Which district is this about?")).toBeInTheDocument();
    expect(screen.getAllByText("This is only to help you find an advocate. It is not legal advice.").length).toBe(2);
  });
});

describe("advocate side", () => {
  it("accepts a request and shows the shared problem and chat", async () => {
    const appt = { public_id: "ap1", advocate: { public_id: "a1", full_name: "Senior Advocate" }, client: { public_id: "c9", full_name: "Ramesh Patil", email: "ramesh@example.test" }, my_role: "advocate", start: "2026-12-07T17:30:00+05:30", end: "2026-12-07T18:00:00+05:30", mode: "online", status: "requested", hold_expires_at: null, original_start: null, proposed_by_advocate_note: "", decline_reason: "", fee_display: null, thread: "t1", created_at: "", note: "Custody", problem: { text: "माझा घटस्फोट", language: "mr", practice_areas: ["family"], district: "Pune", answers: {} }, meeting_url: "" };
    fakeApi({
      "GET /auth/me/": { body: meFixture() },
      "GET /notifications/unread-count/": { body: { unread: 0 } },
      "GET /site/config/": { body: { public_directory: true } },
      "GET /appointments/ap1/": { body: appt },
      "POST /appointments/ap1/accept/": { body: { ...appt, status: "accepted", meeting_url: "https://meet.jit.si/AdvocateAssistant-x" } },
      "GET /chats/t1/messages/": { body: { thread: { public_id: "t1", appointment: { public_id: "ap1", start: appt.start, status: "requested" }, other: { public_id: "c9", full_name: "Ramesh Patil" }, unread: 0, last_message_at: null, last_message: "", can_write: true },
        messages: [{ public_id: "m1", sender: { public_id: "u1", full_name: "Senior Advocate" }, mine: true, body: "Please bring the documents", attachment: null, created_at: "2026-12-03T10:00:00Z", read: true }] } },
    });
    await renderRoute("/app/appointments/ap1");
    expect(await screen.findByText("माझा घटस्फोट")).toBeInTheDocument();
    const chat = await screen.findByRole("region", { name: "Conversation with Ramesh Patil" });
    expect(within(chat).getByText(/Read$/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Accept" }));
    expect(await screen.findByRole("link", { name: "Join video consultation" })).toHaveAttribute("href", "https://meet.jit.si/AdvocateAssistant-x");
  });
});
