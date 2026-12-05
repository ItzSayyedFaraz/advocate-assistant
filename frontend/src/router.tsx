import type { RouteObject } from "react-router";

import { AppLayout } from "./components/layout/AppLayout";
import { AccountPage } from "./features/account/AccountPage";
import { AdvocateProfilePage } from "./features/advocate/AdvocateProfilePage";
import { CheckEmailPage } from "./features/auth/CheckEmailPage";
import { ForgotPasswordPage } from "./features/auth/ForgotPasswordPage";
import { InviteAcceptPage } from "./features/auth/InviteAcceptPage";
import { LoginPage } from "./features/auth/LoginPage";
import { GuestOnly, RequireAuth } from "./features/auth/RequireAuth";
import { ResetPasswordPage } from "./features/auth/ResetPasswordPage";
import { SignupPage } from "./features/auth/SignupPage";
import { VerifyEmailPage } from "./features/auth/VerifyEmailPage";
import { AuditPage } from "./features/chamber/AuditPage";
import { ChamberPage } from "./features/chamber/ChamberPage";
import { TeamPage } from "./features/chamber/TeamPage";
import { CaseDetailPage } from "./features/cases/CaseDetailPage";
import { CaseEditPage, CaseNewPage } from "./features/cases/CaseFormPage";
import { CasesPage } from "./features/cases/CasesPage";
import { ClientDetailPage } from "./features/clients/ClientDetailPage";
import { ClientsPage } from "./features/clients/ClientsPage";
import { DashboardPage } from "./features/dashboard/DashboardPage";
import { NotificationsPage } from "./features/notifications/NotificationsPage";
import { SettingsPage } from "./features/settings/SettingsPage";
import { HomePage } from "./pages/HomePage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { RouteErrorPage } from "./pages/RouteErrorPage";

/** Heavier pages (calendar, editor, tasks, reviews, documents) load on demand to keep the first download small. */
export const routes: RouteObject[] = [
  {
    path: "/",
    element: <AppLayout />,
    errorElement: <RouteErrorPage />,
    children: [
      { index: true, element: <HomePage /> },
      {
        element: <GuestOnly />,
        children: [
          { path: "login", element: <LoginPage /> },
          { path: "signup", element: <SignupPage /> },
          { path: "forgot-password", element: <ForgotPasswordPage /> },
        ],
      },
      { path: "check-email", element: <CheckEmailPage /> },
      { path: "verify-email", element: <VerifyEmailPage /> },
      { path: "reset-password", element: <ResetPasswordPage /> },
      { path: "invite/accept", element: <InviteAcceptPage /> },
      { path: "find", lazy: async () => ({ Component: (await import("./features/directory/FindAdvocatePage")).FindAdvocatePage }) },
      { path: "advocates/:advocateId", lazy: async () => ({ Component: (await import("./features/directory/AdvocatePublicPage")).AdvocatePublicPage }) },
      { path: "describe", lazy: async () => ({ Component: (await import("./features/directory/DescribeProblemPage")).DescribeProblemPage }) },
      { path: "how-it-works", lazy: async () => ({ Component: (await import("./features/public/InfoPages")).HowItWorksPage }) },
      { path: "help", lazy: async () => ({ Component: (await import("./features/public/InfoPages")).HelpPage }) },
      { path: "privacy", lazy: async () => ({ Component: (await import("./features/public/InfoPages")).PrivacyPage }) },
      { path: "terms", lazy: async () => ({ Component: (await import("./features/public/InfoPages")).TermsPage }) },
      {
        path: "app",
        element: <RequireAuth />,
        children: [
          { index: true, element: <DashboardPage /> },
          { path: "cases", element: <CasesPage /> },
          { path: "cases/new", element: <CaseNewPage /> },
          { path: "cases/:caseId", element: <CaseDetailPage /> },
          { path: "cases/:caseId/edit", element: <CaseEditPage /> },
          { path: "clients", element: <ClientsPage /> },
          { path: "clients/:clientId", element: <ClientDetailPage /> },
          { path: "tasks", lazy: async () => ({ Component: (await import("./features/tasks/TasksPage")).TasksPage }) },
          { path: "tasks/:taskId", lazy: async () => ({ Component: (await import("./features/tasks/TaskDetailPage")).TaskDetailPage }) },
          { path: "reviews", lazy: async () => ({ Component: (await import("./features/reviews/ReviewsPage")).ReviewsPage }) },
          { path: "reviews/:reviewId", lazy: async () => ({ Component: (await import("./features/reviews/ReviewDetailPage")).ReviewDetailPage }) },
          { path: "documents/:recordId", lazy: async () => ({ Component: (await import("./features/documents/DocumentPage")).DocumentPage }) },
          { path: "copies/:copyId", lazy: async () => ({ Component: (await import("./features/documents/CopyPage")).CopyPage }) },
          { path: "cases/:caseId/files", lazy: async () => ({ Component: (await import("./features/files/CaseFilesPage")).CaseFilesPage }) },
          { path: "drafts/:draftId", lazy: async () => ({ Component: (await import("./features/drafts/DraftEditorPage")).DraftEditorPage }) },
          { path: "templates", lazy: async () => ({ Component: (await import("./features/library/TemplatesPage")).TemplatesPage }) },
          { path: "downloads", lazy: async () => ({ Component: (await import("./features/library/DownloadsPage")).DownloadsPage }) },
          { path: "tools", lazy: async () => ({ Component: (await import("./features/tools/ToolsPage")).ToolsPage }) },
          { path: "dictation", lazy: async () => ({ Component: (await import("./features/dictation/DictationPage")).DictationPage }) },
          { path: "appointments", lazy: async () => ({ Component: (await import("./features/appointments/AppointmentsPage")).AppointmentsPage }) },
          { path: "appointments/:appointmentId", lazy: async () => ({ Component: (await import("./features/appointments/AppointmentDetailPage")).AppointmentDetailPage }) },
          { path: "availability", lazy: async () => ({ Component: (await import("./features/appointments/AvailabilityPage")).AvailabilityPage }) },
          { path: "messages", lazy: async () => ({ Component: (await import("./features/chat/MessagesPage")).MessagesPage }) },
          { path: "messages/:threadId", lazy: async () => ({ Component: (await import("./features/chat/MessagesPage")).MessagesPage }) },
          { path: "research", lazy: async () => ({ Component: (await import("./features/research/ResearchSearchPage")).ResearchSearchPage }) },
          { path: "research/judgments/:judgmentId", lazy: async () => ({ Component: (await import("./features/research/JudgmentPage")).JudgmentPage }) },
          { path: "research/acts", lazy: async () => ({ Component: (await import("./features/research/ActsPages")).ActsPage }) },
          { path: "research/acts/:code", lazy: async () => ({ Component: (await import("./features/research/ActsPages")).ActPage }) },
          { path: "research/acts/:code/sections/:number", lazy: async () => ({ Component: (await import("./features/research/ActsPages")).SectionPage }) },
          { path: "research/saved", lazy: async () => ({ Component: (await import("./features/research/SavedPage")).SavedPage }) },
          { path: "research/documents/:documentId", lazy: async () => ({ Component: (await import("./features/research/DocumentPage")).DocumentPage }) },
          { path: "research/admin", lazy: async () => ({ Component: (await import("./features/research/LibraryAdminPage")).LibraryAdminPage }) },
          { path: "assistant", lazy: async () => ({ Component: (await import("./features/assistant/AssistantPage")).AssistantPage }) },
          { path: "assistant/:sessionId", lazy: async () => ({ Component: (await import("./features/assistant/SessionPage")).SessionPage }) },
          { path: "research/about", lazy: async () => ({ Component: (await import("./features/research/SavedPage")).AboutDataPage }) },
          { path: "forum", lazy: async () => ({ Component: (await import("./features/forum/ForumPage")).ForumPage }) },
          { path: "forum/new", lazy: async () => ({ Component: (await import("./features/forum/NewDiscussionPage")).NewDiscussionPage }) },
          { path: "forum/discussions/:discussionId", lazy: async () => ({ Component: (await import("./features/forum/DiscussionPage")).DiscussionPage }) },
          { path: "forum/moderation", lazy: async () => ({ Component: (await import("./features/forum/ModerationPage")).ModerationPage }) },
          { path: "subscription", lazy: async () => ({ Component: (await import("./features/subscription/SubscriptionPage")).SubscriptionPage }) },
          { path: "subscription/checkout/:subscriptionId", lazy: async () => ({ Component: (await import("./features/subscription/CheckoutPage")).CheckoutPage }) },
          { path: "support", lazy: async () => ({ Component: (await import("./features/support/SupportPage")).SupportPage }) },
          { path: "support/:ticketId", lazy: async () => ({ Component: (await import("./features/support/SupportPage")).SupportTicketPage }) },
          { path: "admin", lazy: async () => ({ Component: (await import("./features/admin/AdminPage")).AdminPage }) },
          { path: "admin/tickets/:ticketId", lazy: async () => ({ Component: (await import("./features/admin/AdminDetailPages")).AdminTicketPage }) },
          { path: "admin/support/:grantId", lazy: async () => ({ Component: (await import("./features/admin/AdminDetailPages")).AdminSupportPage }) },
          { path: "calendar", lazy: async () => ({ Component: (await import("./features/calendar/CalendarPage")).CalendarPage }) },
          { path: "notifications", element: <NotificationsPage /> },
          { path: "settings", element: <SettingsPage /> },
          { path: "account", element: <AccountPage /> },
          { path: "advocate-profile", element: <AdvocateProfilePage /> },
          { path: "chamber", element: <ChamberPage /> },
          { path: "team", element: <TeamPage /> },
          { path: "audit", element: <AuditPage /> },
        ],
      },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];
