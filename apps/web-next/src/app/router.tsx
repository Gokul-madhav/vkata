import { lazy, Suspense, type ComponentType } from "react";
import { firebaseOn } from "../auth/firebase";
import { createBrowserRouter, Outlet } from "react-router";

import { LoadingBlock } from "../components/kit";
import { loadPage } from "../lib/loadPage";

import { AuthProvider } from "../auth/AuthProvider";
import { AnonymousOnly, RequireAuth, RequireOrg, RequireRole } from "../auth/guards";
import { NotFoundPage } from "../pages/NotFoundPage";
import { RouteErrorPage } from "../pages/RouteErrorPage";
import { loadHome, loadShell } from "./preload";

/** Each screen is its own chunk, loaded on first visit. */
function page<K extends string>(load: () => Promise<{ [P in K]: ComponentType }>, name: K) {
  const C = lazy(async (): Promise<{ default: ComponentType }> => ({ default: (await loadPage(load))[name] }));
  return (
    <Suspense fallback={<LoadingBlock rows={5} />}>
      <C />
    </Suspense>
  );
}

export const routes = [
  {
    element: (
      <AuthProvider>
        <Outlet />
      </AuthProvider>
    ),
    // Last resort: anything the inner error page (inside the Shell) does not catch.
    errorElement: <RouteErrorPage />,
    children: [
      {
        element: <AnonymousOnly />,
        children: [
          // Firebase sign-in when the VITE_FIREBASE_* settings are set, else Vakta's own login.
          ...(firebaseOn
            ? [
                { path: "login", element: page(() => import("../pages/auth/FirebaseAuth"), "FirebaseLoginPage") },
                { path: "login/email-link", element: page(() => import("../pages/auth/FirebaseAuth"), "EmailLinkPage") },
                { path: "register", element: page(() => import("../pages/auth/FirebaseAuth"), "FirebaseRegisterPage") },
                { path: "forgot-password", element: page(() => import("../pages/auth/FirebaseAuth"), "FirebaseForgotPage") },
              ]
            : [
                { path: "login", element: page(() => import("../pages/auth/AuthPages"), "LoginPage") },
                { path: "register", element: page(() => import("../pages/auth/AuthPages"), "RegisterPage") },
                { path: "forgot-password", element: page(() => import("../pages/auth/AuthPages"), "ForgotPasswordPage") },
              ]),
        ],
      },
      { path: "welcome", element: page(() => import("../pages/landing/LandingPage"), "LandingPage") },
      // Public company and policy pages (Razorpay checks these).
      { path: "about", element: page(() => import("../pages/legal/LegalPages"), "AboutPage") },
      { path: "contact", element: page(() => import("../pages/legal/LegalPages"), "ContactUsPage") },
      { path: "pricing", element: page(() => import("../pages/legal/LegalPages"), "PricingPage") },
      { path: "terms", element: page(() => import("../pages/legal/LegalPages"), "TermsPage") },
      { path: "privacy", element: page(() => import("../pages/legal/LegalPages"), "PrivacyPage") },
      { path: "refunds", element: page(() => import("../pages/legal/LegalPages"), "RefundsPage") },
      { path: "delivery", element: page(() => import("../pages/legal/LegalPages"), "DeliveryPage") },
      { path: "reset-password", element: page(() => import("../pages/auth/AuthPages"), "ResetPasswordPage") },
      { path: "verify-email", element: page(() => import("../pages/auth/AuthPages"), "VerifyEmailPage") },
      { path: "invite", element: page(() => import("../pages/auth/AuthPages"), "AcceptInvitePage") },
      {
        element: <RequireAuth />,
        children: [
          { path: "onboarding", element: page(() => import("../pages/auth/AuthPages"), "OnboardingPage") },
          {
            element: <RequireOrg />,
            children: [
              {
                path: "/",
                element: page(loadShell, "Shell"),
                children: [
                  {
                    // One screen failing keeps the menu on the page.
                    errorElement: <RouteErrorPage />,
                    children: [
                      { index: true, element: page(loadHome, "OverviewPage") },
                      {
                        element: <RequireRole minimum="manager" />,
                        children: [
                          { path: "agents/build", element: page(() => import("../pages/agents/BuildAgentPage"), "BuildAgentPage") },
                          { path: "agents/new", element: page(() => import("../pages/agents/AgentsPage"), "AgentWizardPage") },
                          { path: "agents/:agentId/test", element: page(() => import("../pages/agents/AgentTestPage"), "AgentTestPage") },
                          { path: "contacts/import", element: page(() => import("../pages/contacts/ImportPage"), "ImportPage") },
                          { path: "campaigns/new", element: page(() => import("../pages/campaigns/CampaignsPage"), "CampaignFormPage") },
                          { path: "campaigns/:campaignId/edit", element: page(() => import("../pages/campaigns/CampaignsPage"), "CampaignFormPage") },
                        ],
                      },
                      { path: "kit", element: page(() => import("../pages/KitPage"), "KitPage") },
                      { path: "calls", element: page(() => import("../pages/calls/CallsPage"), "CallsPage") },
                      { path: "calls/:callId", element: page(() => import("../pages/calls/CallPage"), "CallPage") },
                      { path: "agents", element: page(() => import("../pages/agents/AgentsPage"), "AgentsPage") },
                      { path: "agents/:agentId", element: page(() => import("../pages/agents/AgentPage"), "AgentPage") },
                      { path: "knowledge", element: page(() => import("../pages/agents/KnowledgePage"), "KnowledgePage") },
                      { path: "contacts", element: page(() => import("../pages/contacts/ContactsPage"), "ContactsPage") },
                      { path: "contacts/:contactId", element: page(() => import("../pages/contacts/ContactPage"), "ContactPage") },
                      { path: "campaigns", element: page(() => import("../pages/campaigns/CampaignsPage"), "CampaignsPage") },
                      { path: "campaigns/:campaignId", element: page(() => import("../pages/campaigns/CampaignPage"), "CampaignPage") },
                      { path: "followups", element: page(() => import("../pages/followups/FollowUpsPage"), "FollowUpsPage") },
                      { path: "calendar", element: page(() => import("../pages/calendar/CalendarPage"), "CalendarPage") },
                      { path: "analytics", element: page(() => import("../pages/analytics/AnalyticsPage"), "AnalyticsPage") },
                      { path: "integrations", element: page(() => import("../pages/settings/IntegrationsPage"), "IntegrationsPage") },
                      { path: "billing", element: page(() => import("../pages/settings/BillingPage"), "BillingPage") },
                      { path: "settings/team", element: page(() => import("../pages/settings/TeamPage"), "TeamPage") },
                      { path: "settings/org", element: page(() => import("../pages/settings/OrgSettingsPage"), "OrgSettingsPage") },
                      { path: "settings/compliance", element: page(() => import("../pages/settings/CompliancePage"), "CompliancePage") },
                      { path: "admin", element: page(() => import("../pages/admin/AdminPage"), "AdminPage") },
                      { path: "status", element: page(() => import("../pages/StatusPages"), "StatusPage") },
                      { path: "phases", element: page(() => import("../pages/StatusPages"), "PhasesPage") },
                      { path: "*", element: <NotFoundPage /> },
                    ],
                  },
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
