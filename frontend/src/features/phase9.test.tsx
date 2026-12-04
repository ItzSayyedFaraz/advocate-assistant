import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { fakeApi, meFixture } from "../test/fakeApi";
import { renderRoute } from "../test/render";

const base = {
  "GET /notifications/unread-count/": { body: { unread: 0 } },
  "GET /site/config/": { body: { public_directory: false } },
  "GET /auth/me/": { body: meFixture() },
  "GET /reference/courts/": { body: [] },
};
const topics = [
  { slug: "criminal", name_en: "Criminal law", name_mr: "फौजदारी कायदा", followed: false },
  { slug: "news", name_en: "Legal news & judgments", name_mr: "कायदेविषयक बातम्या व निकाल", followed: false },
];
const forumMe = (o: Record<string, unknown> = {}) => ({
  can_read: true, can_post: true, is_moderator: false, verified: true, own_pin_hours: 48, own_pin_limit: 1,
  read_access: "advocates", topics, ...o,
});
const person = (name: string, id = name) => ({ public_id: id, full_name: name, verified: true });
const summary = {
  public_id: "d1", title: "Anticipatory bail after arrest?", topic: topics[0], author: person("Asha Kulkarni", "u2"),
  court: null, tags: ["bail"], headline: null, judgment: null, status: "visible", pin: "own", pinned_until: "2031-03-03T10:00:00+05:30",
  comment_count: 1, agree_count: 1, disagree_count: 0, created_at: "2031-03-01T10:00:00+05:30",
  last_activity_at: "2031-03-01T11:00:00+05:30", edited: false,
};
function detail(o: Record<string, unknown> = {}) {
  return {
    ...summary, body: "The court clarified the test for anticipatory bail in this synthetic matter.", removed_reason: "",
    comments: [{ public_id: "c1", parent: null, depth: 0, author: person("Bhim Rao", "u3"), body: "Section 482 BNSS applies.",
      status: "visible", removed_reason: "", mine: false, created_at: "2031-03-01T10:30:00+05:30", edited: false }],
    stances: [{ public_id: "s1", author: person("Chetan Pawar", "u4"), position: "agree", reason: "It follows settled law on liberty.",
      status: "visible", removed_reason: "", mine: false, updated_at: "2031-03-01T10:40:00+05:30" }],
    poll: null, attachments: [], mine: false, bookmarked: false, following: false, following_author: false, edit_count: 0, appeal: null,
    comment_count: 1, agree_count: 1, disagree_count: 0, ...o,
  };
}
const headline = {
  public_id: "h1", title: "High Court on tenancy (synthetic)", summary: "Our own summary.", source_url: "https://news.example.test/a",
  source_name: "Example News", published_at: "2031-03-01T09:00:00+05:30", from_feed: true, hidden: false, created_at: "2031-03-01T09:00:00+05:30",
};

describe("Advocate forum", () => {
  it("lists discussions with pins and counts, headlines with source links, and searches", async () => {
    const { calls } = fakeApi({
      ...base,
      "GET /forum/me/": { body: forumMe() },
      "GET /forum/discussions/": { body: { count: 1, next: null, previous: null, results: [summary] } },
      "GET /forum/headlines/": { body: [headline] },
    });
    await renderRoute("/app/forum");
    expect(await screen.findByRole("link", { name: "Anticipatory bail after arrest?" })).toBeInTheDocument();
    expect(screen.getByText("Pinned by author")).toBeInTheDocument();
    expect(screen.getByText(/1 comments · 1 agree · 0 disagree/)).toBeInTheDocument();
    const news = screen.getByRole("link", { name: "High Court on tenancy (synthetic)" });
    expect(news).toHaveAttribute("href", "https://news.example.test/a");
    expect(news).toHaveAttribute("rel", "noopener noreferrer nofollow");
    expect(screen.getByText(/Never post client-confidential information/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Forum" })).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Search discussions"), "bail");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(calls.some((c) => c.path === "/forum/discussions/" && c.query.includes("q=bail"))).toBe(true);
  });

  it("lets an unverified advocate read but not post, and shuts clients out", async () => {
    fakeApi({
      ...base,
      "GET /forum/me/": { body: forumMe({ can_post: false, verified: false }) },
      "GET /forum/discussions/": { body: { count: 0, next: null, previous: null, results: [] } },
      "GET /forum/headlines/": { body: [] },
    });
    await renderRoute("/app/forum");
    expect(await screen.findByText(/Posting, comments and agree\/disagree are open to advocates verified/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New discussion" })).not.toBeInTheDocument();
    expect(await screen.findByText("No discussions match.")).toBeInTheDocument();
  });

  it("shows clients that the forum is for advocates only", async () => {
    fakeApi({
      ...base,
      "GET /auth/me/": { body: meFixture({ account_type: "client", membership: null }) },
      "GET /forum/me/": { body: forumMe({ can_read: false, can_post: false, topics: [] }) },
    });
    await renderRoute("/app/forum");
    expect(await screen.findByText("The forum is for advocates only.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Forum" })).not.toBeInTheDocument();
  });

  it("starts a discussion only after the confidentiality confirmation", async () => {
    const { calls } = fakeApi({
      ...base,
      "GET /forum/me/": { body: forumMe() },
      "POST /forum/discussions/": (init) => {
        const body = JSON.parse(String(init?.body));
        return body.confirm_no_confidential
          ? { status: 201, body: detail({ public_id: "d9", title: body.title }) }
          : { status: 400, body: { detail: "Invalid", code: "invalid", errors: { confirm_no_confidential: ["Confirm."] } } };
      },
      "GET /forum/discussions/d9/": { body: detail({ public_id: "d9", title: "Bail conditions after BNSS" }) },
    });
    await renderRoute("/app/forum/new");
    await userEvent.selectOptions(await screen.findByLabelText("Topic"), "criminal");
    await userEvent.type(screen.getByLabelText("Title"), "Bail conditions after BNSS");
    await userEvent.type(screen.getByLabelText("Your text"), "What conditions are courts imposing after the new code came in?");
    await userEvent.click(screen.getByRole("button", { name: "Publish" }));
    expect(await screen.findByText("Please confirm that the post contains no client-confidential information.")).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("I confirm this post contains no client-confidential information."));
    await userEvent.click(screen.getByRole("button", { name: "Publish" }));
    expect(await screen.findByRole("heading", { name: "Bail conditions after BNSS" })).toBeInTheDocument();
    const sent = calls.filter((c) => c.method === "POST" && c.path === "/forum/discussions/").at(-1)?.body as Record<string, unknown>;
    expect(sent).toMatchObject({ topic: "criminal", title: "Bail conditions after BNSS", confirm_no_confidential: true, poll: null });
  });

  it("agrees with a written reason, replies to a comment and reports a comment", async () => {
    const { calls } = fakeApi({
      ...base,
      "GET /forum/me/": { body: forumMe() },
      "GET /forum/discussions/d1/": { body: detail() },
      "PUT /forum/discussions/d1/stance/": { body: {} },
      "POST /forum/discussions/d1/comments/": { status: 201, body: {} },
      "POST /forum/reports/": { status: 201, body: { public_id: "r1" } },
    });
    await renderRoute("/app/forum/discussions/d1");
    expect(await screen.findByRole("heading", { name: "Anticipatory bail after arrest?" })).toBeInTheDocument();
    expect(screen.getByText(/Votes are opinions of advocates, not a finding that the law is correct/)).toBeInTheDocument();
    const agreeSide = screen.getByRole("region", { name: "Agree" });
    expect(within(agreeSide).getByText("It follows settled law on liberty.")).toBeInTheDocument();
    const submit = screen.getByRole("button", { name: "Submit my view" });
    await userEvent.type(screen.getByLabelText("Your reason"), "Too short");
    expect(submit).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Your reason"), " - the bench applied the triple test correctly.");
    await userEvent.click(screen.getByRole("radio", { name: "Disagree" }));
    await userEvent.click(submit);
    const stance = calls.find((c) => c.method === "PUT")?.body as Record<string, unknown>;
    expect(stance.position).toBe("disagree");
    expect(String(stance.reason).length).toBeGreaterThanOrEqual(20);

    await userEvent.click(screen.getByRole("button", { name: "Reply" }));
    await userEvent.type(screen.getByLabelText("Your reply"), "Agreed, with conditions.");
    const replyForm = screen.getByLabelText("Your reply").closest("form")!;
    await userEvent.click(within(replyForm).getByRole("button", { name: "Post" }));
    const reply = calls.find((c) => c.method === "POST" && c.path === "/forum/discussions/d1/comments/")?.body as Record<string, unknown>;
    expect(reply).toMatchObject({ parent: "c1", body: "Agreed, with conditions." });

    const comment = document.getElementById("c-c1")!;
    await userEvent.click(within(comment).getByRole("button", { name: "Report" }));
    await userEvent.selectOptions(within(comment).getByLabelText("What is wrong?"), "confidential");
    await userEvent.click(within(comment).getByRole("button", { name: "Send report" }));
    expect(await within(comment).findByText("Thank you. The moderators will look at it.")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/forum/reports/")?.body).toMatchObject({ target_type: "comment", target: "c1", category: "confidential" });
  });

  it("shows the author a removal with its reason and lets them appeal", async () => {
    const { calls } = fakeApi({
      ...base,
      "GET /forum/me/": { body: forumMe() },
      "GET /forum/discussions/d1/": {
        body: detail({ status: "removed", removed_reason: "Client details.", mine: true, pin: "", pinned_until: null,
          appeal: { action: "a1", state: null, can_appeal: true } }),
      },
      "POST /forum/appeals/": { status: 201, body: { public_id: "ap1", state: "pending" } },
    });
    await renderRoute("/app/forum/discussions/d1");
    expect(await screen.findByText(/A moderator removed this discussion. Reason: Client details./)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Appeal: why should this be restored?"), "The names were invented, not a client.");
    await userEvent.click(screen.getByRole("button", { name: "Send appeal" }));
    expect(calls.find((c) => c.path === "/forum/appeals/")?.body).toMatchObject({ action: "a1" });
  });

  it("moderators remove reported posts with a reason", async () => {
    const { calls } = fakeApi({
      ...base,
      "GET /auth/me/": { body: meFixture({ account_type: "moderator", membership: null, can_have_advocate_profile: false }) },
      "GET /forum/me/": { body: forumMe({ can_post: false, is_moderator: true, verified: false }) },
      "GET /forum/moderation/queue/": {
        body: {
          reports: [{ target_type: "comment", target: "c1", discussion: { public_id: "d1", title: "Bail" }, author: person("Asha"),
            text: "My client Mr X said...", status: "visible", author_warnings: 1,
            reports: [{ category: "confidential", details: "", reporter: "Bhim", created_at: "2031-03-01T10:00:00+05:30" }] }],
          appeals: [],
        },
      },
      "GET /forum/headlines/": { body: [] },
      "GET /forum/feeds/": { body: [] },
      "POST /forum/moderation/actions/": { status: 201, body: { public_id: "m1", action: "remove" } },
    });
    await renderRoute("/app/forum/moderation");
    expect(await screen.findByText("My client Mr X said...")).toBeInTheDocument();
    expect(screen.getByText("This author has 1 earlier warning(s).")).toBeInTheDocument();
    const remove = screen.getByRole("button", { name: "Remove" });
    expect(remove).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Reason (shown to the author)"), "Client-confidential details.");
    await userEvent.click(remove);
    expect(calls.find((c) => c.path === "/forum/moderation/actions/")?.body).toMatchObject({
      action: "remove", target_type: "comment", target: "c1", reason: "Client-confidential details.",
    });
  });
});
