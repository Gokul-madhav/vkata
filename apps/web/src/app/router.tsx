import { createBrowserRouter, Outlet } from "react-router";

import { AuthProvider } from "../auth/AuthProvider";
import { AnonymousOnly, RequireAuth, RequireOrg } from "../auth/guards";
import { AgentListPage } from "../pages/agents/AgentListPage";
import { AgentPage } from "../pages/agents/AgentPage";
import { AgentTestPage } from "../pages/agents/AgentTestPage";
import { AgentWizardPage } from "../pages/agents/AgentWizardPage";
import { AcceptInvitePage } from "../pages/auth/AcceptInvitePage";
import { ForgotPasswordPage } from "../pages/auth/ForgotPasswordPage";
import { LoginPage } from "../pages/auth/LoginPage";
import { RegisterPage } from "../pages/auth/RegisterPage";
import { ResetPasswordPage } from "../pages/auth/ResetPasswordPage";
import { VerifyEmailPage } from "../pages/auth/VerifyEmailPage";
import { CampaignFormPage } from "../pages/campaigns/CampaignFormPage";
import { CampaignListPage } from "../pages/campaigns/CampaignListPage";
import { CampaignPage } from "../pages/campaigns/CampaignPage";
import { ContactPage } from "../pages/contacts/ContactPage";
import { ContactsPage } from "../pages/contacts/ContactsPage";
import { ImportPage } from "../pages/contacts/ImportPage";
import { CallPage } from "../pages/calls/CallPage";
import { CallsPage } from "../pages/calls/CallsPage";
import { AnalyticsPage } from "../pages/analytics/AnalyticsPage";
import { FollowUpsPage } from "../pages/followups/FollowUpsPage";
import { BillingPage } from "../pages/billing/BillingPage";
import { IntegrationsPage } from "../pages/integrations/IntegrationsPage";
import { HomePage } from "../pages/HomePage";
import { PhasesPage } from "../pages/PhasesPage";
import { KnowledgePage } from "../pages/knowledge/KnowledgePage";
import { NotFoundPage } from "../pages/NotFoundPage";
import { OnboardingPage } from "../pages/OnboardingPage";
import { CompliancePage } from "../pages/settings/CompliancePage";
import { OrgSettingsPage } from "../pages/settings/OrgSettingsPage";
import { TeamPage } from "../pages/settings/TeamPage";
import { StatusPage } from "../pages/StatusPage";
import { Layout } from "./Layout";

export const routes = [
  {
    // Inside the router, so every page (including email-link pages) can read the session.
    element: (
      <AuthProvider>
        <Outlet />
      </AuthProvider>
    ),
    children: [
      {
        element: <AnonymousOnly />,
        children: [
          { path: "login", element: <LoginPage /> },
          { path: "register", element: <RegisterPage /> },
          { path: "forgot-password", element: <ForgotPasswordPage /> },
        ],
      },
      // Reachable signed in or out: links from emails.
      { path: "reset-password", element: <ResetPasswordPage /> },
      { path: "verify-email", element: <VerifyEmailPage /> },
      { path: "invite", element: <AcceptInvitePage /> },
      {
        element: <RequireAuth />,
        children: [
          { path: "onboarding", element: <OnboardingPage /> },
          {
            element: <RequireOrg />,
            children: [
              {
                path: "/",
                element: <Layout />,
                children: [
                  { index: true, element: <HomePage /> },
                  { path: "agents", element: <AgentListPage /> },
                  { path: "agents/new", element: <AgentWizardPage /> },
                  { path: "agents/:agentId", element: <AgentPage /> },
                  { path: "agents/:agentId/test", element: <AgentTestPage /> },
                  { path: "knowledge", element: <KnowledgePage /> },
                  { path: "contacts", element: <ContactsPage /> },
                  { path: "contacts/import", element: <ImportPage /> },
                  { path: "contacts/:contactId", element: <ContactPage /> },
                  { path: "campaigns", element: <CampaignListPage /> },
                  { path: "campaigns/new", element: <CampaignFormPage /> },
                  { path: "campaigns/:campaignId", element: <CampaignPage /> },
                  { path: "campaigns/:campaignId/edit", element: <CampaignFormPage /> },
                  { path: "calls", element: <CallsPage /> },
                  { path: "calls/:callId", element: <CallPage /> },
                  { path: "followups", element: <FollowUpsPage /> },
                  { path: "analytics", element: <AnalyticsPage /> },
                  { path: "integrations", element: <IntegrationsPage /> },
                  { path: "billing", element: <BillingPage /> },
                  { path: "phases", element: <PhasesPage /> },
                  { path: "settings/team", element: <TeamPage /> },
                  { path: "settings/org", element: <OrgSettingsPage /> },
                  { path: "settings/compliance", element: <CompliancePage /> },
                  { path: "status", element: <StatusPage /> },
                  { path: "*", element: <NotFoundPage /> },
                ],
              },
            ],
          },
        ],
      },
    ],
  },
];

export const router = createBrowserRouter(routes);
