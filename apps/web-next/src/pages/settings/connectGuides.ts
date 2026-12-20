/** "How to get your keys": the steps and drawn example screens for each app on the Integrations
 * page. Button and menu names are the ones in each company's own docs (checked 2026-12-20); they
 * change now and then, so check them here when a customer gets stuck. */
/** One line of a drawn screen. `mark` puts a ring and these words next to the thing to use. */
export type ShotRow =
  | { kind: "text"; text: string }
  | { kind: "button"; text: string; mark?: string }
  | { kind: "field"; label: string; value: string; mark?: string }
  | { kind: "tick"; text: string; mark?: string }
  | { kind: "toggle"; text: string; mark?: string };

export interface Shot {
  url: string;
  title: string;
  menu?: string[];
  /** The menu item that is open. */
  open?: string;
  rows: ShotRow[];
}

export interface GuideStep {
  title: string;
  body: string[];
  link?: { href: string; label: string };
  shot: Shot;
}

export interface Guide {
  need: string;
  steps: GuideStep[];
}

export interface KeyField {
  name: string;
  label: string;
  example: string;
  secret?: boolean;
  /** The guide step (from 0) that shows where to find it. */
  step: number;
}

const GOOGLE_FIELDS: KeyField[] = [
  { name: "client_id", label: "Client ID", example: "Ends with .apps.googleusercontent.com", step: 3 },
  { name: "client_secret", label: "Client secret", example: "Google shows it only once, when you create the client.", secret: true, step: 3 },
];

export const KEY_FIELDS: Record<string, KeyField[]> = {
  whatsapp: [
    { name: "phone_number_id", label: "Phone number ID", example: "Only digits, like 106540352242922. It is not your phone number.", step: 1 },
    { name: "waba_id", label: "WhatsApp Business account ID", example: "Only digits. Meta may call it Messaging account ID.", step: 1 },
    { name: "access_token", label: "Access token", example: "A long code that usually starts with EAA.", secret: true, step: 4 },
  ],
  slack: [{ name: "webhook_url", label: "Webhook URL", example: "Starts with https://hooks.slack.com/services/", secret: true, step: 3 }],
  google_sheets: GOOGLE_FIELDS,
  google_calendar: GOOGLE_FIELDS,
  hubspot: [{ name: "access_token", label: "Service key", example: "Starts with pat-", secret: true, step: 2 }],
};

const META_MENU = ["Quickstart", "API Setup", "Configuration"];
const SETTINGS_MENU = ["People", "System users", "Apps", "WhatsApp accounts"];

const WHATSAPP: Guide = {
  need: "You need a Facebook account and a phone number that is not used on WhatsApp now. Setting up takes a few pages on Meta's site.",
  steps: [
    {
      title: "Create an app on Meta",
      body: [
        "Sign in with your Facebook account and click Create App.",
        "Type a name and your email. Choose “Connect with customers through WhatsApp”, then Next.",
        "Choose your business, or create one, and click Create app.",
      ],
      link: { href: "https://developers.facebook.com/apps", label: "Open Meta apps" },
      shot: {
        url: "developers.facebook.com/apps",
        title: "Apps",
        rows: [
          { kind: "button", text: "Create App", mark: "1. Click" },
          { kind: "tick", text: "Connect with customers through WhatsApp", mark: "2. Choose this" },
          { kind: "button", text: "Next" },
        ],
      },
    },
    {
      title: "Copy the two IDs",
      body: [
        "Click Start using the API. The API Setup page opens.",
        "Choose your WhatsApp account, or create one there. Then choose a number under From.",
        "Copy the Phone number ID and the account ID into the boxes below.",
      ],
      link: { href: "https://developers.facebook.com/apps", label: "Open Meta apps" },
      shot: {
        url: "developers.facebook.com/apps",
        title: "API Setup",
        menu: META_MENU,
        open: "API Setup",
        rows: [
          { kind: "field", label: "From", value: "+91 90000 11111" },
          { kind: "field", label: "Phone number ID", value: "106540352242922", mark: "Copy this" },
          { kind: "field", label: "WhatsApp Business account ID", value: "102290129340398", mark: "Copy this" },
        ],
      },
    },
    {
      title: "Add your own number",
      body: [
        "Meta first gives you a test number. It is only for trying things out.",
        "On the same page, add your business number. Meta sends a code by SMS or call to check that it is yours.",
        "If the number is on WhatsApp already, delete that WhatsApp account first. Chats in it are lost, so a new number is safer.",
        "Choose the new number under From and copy its Phone number ID. Each number has its own.",
      ],
      shot: {
        url: "developers.facebook.com/apps",
        title: "API Setup",
        menu: META_MENU,
        open: "API Setup",
        rows: [
          { kind: "button", text: "Add phone number", mark: "1. Click" },
          { kind: "field", label: "Phone number", value: "+91 90000 11111" },
          { kind: "field", label: "Code from the SMS", value: "••••••", mark: "2. Type the code" },
        ],
      },
    },
    {
      title: "Make a system user",
      body: [
        "A system user is an account for software, so Vakta keeps working when staff change.",
        "In Business settings, open System users and click Add. Type a name such as Vakta and choose Admin.",
        "Select it and click Assign assets. Tick your app and your WhatsApp account, with Full control for both.",
      ],
      link: { href: "https://business.facebook.com/settings/system-users", label: "Open Business settings" },
      shot: {
        url: "business.facebook.com/settings",
        title: "System users",
        menu: SETTINGS_MENU,
        open: "System users",
        rows: [
          { kind: "button", text: "Add", mark: "1. Click" },
          { kind: "field", label: "Name and role", value: "Vakta · Admin" },
          { kind: "button", text: "Assign assets", mark: "2. Your app and WhatsApp account" },
        ],
      },
    },
    {
      title: "Generate the access token",
      body: [
        "With the system user selected, click Generate token and choose your app.",
        "Choose how long the token works. If you choose 60 days, messages stop after 60 days until you paste a new token here. Choose a longer time if Meta offers one.",
        "Tick the three permissions in the picture. Click Generate token, copy it and paste it below.",
        "Keep the token private. Anyone who has it can send messages as your business.",
      ],
      link: { href: "https://business.facebook.com/settings/system-users", label: "Open Business settings" },
      shot: {
        url: "business.facebook.com/settings",
        title: "Generate token",
        menu: SETTINGS_MENU,
        open: "System users",
        rows: [
          { kind: "tick", text: "business_management", mark: "1. Tick all three" },
          { kind: "tick", text: "whatsapp_business_management" },
          { kind: "tick", text: "whatsapp_business_messaging" },
          { kind: "button", text: "Generate token", mark: "2. Click" },
          { kind: "field", label: "Token", value: "EAAJBsbCmS80BO4h…", mark: "3. Copy this" },
        ],
      },
    },
    {
      title: "Write your messages",
      body: [
        "WhatsApp must approve a message before a business can send it first. Such a message is called a template.",
        "In WhatsApp Manager, open Message templates and make one. Use text only, with blanks written as {{1}} and {{2}}.",
        "Meta checks it, which can take up to 24 hours. After that you can choose it here.",
        "Meta charges you for these messages. If it asks for a payment method, add one in WhatsApp Manager.",
      ],
      link: { href: "https://business.facebook.com/latest/whatsapp_manager/message_templates", label: "Open Message templates" },
      shot: {
        url: "business.facebook.com/latest/whatsapp_manager",
        title: "Message templates",
        menu: ["Overview", "Account tools", "Message templates"],
        open: "Message templates",
        rows: [
          { kind: "field", label: "Name", value: "missed_call" },
          { kind: "field", label: "Body", value: "Hi {{1}}, {{2}} tried to call you. Reply here or call us back.", mark: "Your words, with blanks" },
          { kind: "field", label: "Samples", value: "{{1}} Anita   {{2}} Sunrise Bakery" },
        ],
      },
    },
  ],
};

const SLACK_MENU = ["Basic Information", "Incoming Webhooks", "OAuth & Permissions"];
const SLACK: Guide = {
  need: "You need a Slack workspace where you may add apps.",
  steps: [
    {
      title: "Create a Slack app",
      body: ["Click Create New App. Choose Pick features, then Continue.", "Type a name such as Vakta and choose your workspace."],
      link: { href: "https://api.slack.com/apps?new_app=1", label: "Open Slack apps" },
      shot: {
        url: "api.slack.com/apps",
        title: "Your Apps",
        rows: [
          { kind: "button", text: "Create New App", mark: "1. Click" },
          { kind: "field", label: "App Name", value: "Vakta", mark: "2. Type a name" },
          { kind: "field", label: "Workspace", value: "Sunrise Bakery" },
        ],
      },
    },
    {
      title: "Switch on webhooks",
      body: ["Open Incoming Webhooks in the app's settings.", "Switch on Activate Incoming Webhooks."],
      link: { href: "https://api.slack.com/apps", label: "Open Slack apps" },
      shot: {
        url: "api.slack.com/apps",
        title: "Incoming Webhooks",
        menu: SLACK_MENU,
        open: "Incoming Webhooks",
        rows: [{ kind: "toggle", text: "Activate Incoming Webhooks", mark: "Switch on" }],
      },
    },
    {
      title: "Choose the channel",
      body: ["Click Add New Webhook to Workspace.", "Choose the channel for the updates and click Authorize. For a private channel, join it first."],
      shot: {
        url: "api.slack.com/apps",
        title: "Incoming Webhooks",
        menu: SLACK_MENU,
        open: "Incoming Webhooks",
        rows: [
          { kind: "button", text: "Add New Webhook to Workspace", mark: "1. Click" },
          { kind: "field", label: "Channel", value: "# sales-leads", mark: "2. Choose" },
          { kind: "button", text: "Authorize", mark: "3. Click" },
        ],
      },
    },
    {
      title: "Copy the webhook URL",
      body: ["The link is listed under Webhook URLs for Your Workspace. Copy all of it and paste it below.", "Keep it private. Anyone who has it can post in that channel."],
      shot: {
        url: "api.slack.com/apps",
        title: "Webhook URLs for Your Workspace",
        menu: SLACK_MENU,
        open: "Incoming Webhooks",
        rows: [{ kind: "field", label: "Webhook URL", value: "https://hooks.slack.com/services/T0000/B0000/XXXX", mark: "Copy this" }],
      },
    },
  ],
};

const HUBSPOT_MENU = ["Contacts", "Development", "Keys › Service keys"];
const HUBSPOT: Guide = {
  need: "You must be a Super Admin in HubSpot, or have the Developer tools access permission.",
  steps: [
    {
      title: "Open service keys",
      body: ["In the left menu, open Development, then Keys, then Service keys.", "Click Create service key at the top right and type a name such as Vakta."],
      link: { href: "https://app.hubspot.com/", label: "Open HubSpot" },
      shot: {
        url: "app.hubspot.com",
        title: "Service keys",
        menu: HUBSPOT_MENU,
        open: "Keys › Service keys",
        rows: [
          { kind: "button", text: "Create service key", mark: "1. Click" },
          { kind: "field", label: "Name", value: "Vakta", mark: "2. Type a name" },
        ],
      },
    },
    {
      title: "Choose what Vakta may do",
      body: [
        "Click Add new scope. Search for contacts and tick read and write. Search for notes and tick read and write.",
        "Click Update, then Create, and confirm.",
      ],
      shot: {
        url: "app.hubspot.com",
        title: "Add new scope",
        menu: HUBSPOT_MENU,
        open: "Keys › Service keys",
        rows: [
          { kind: "tick", text: "crm.objects.contacts.read", mark: "1. Tick all four" },
          { kind: "tick", text: "crm.objects.contacts.write" },
          { kind: "tick", text: "crm.objects.notes.read" },
          { kind: "tick", text: "crm.objects.notes.write" },
          { kind: "button", text: "Update", mark: "2. Click, then Create" },
        ],
      },
    },
    {
      title: "Copy the key",
      body: ["Click the key's name in the list. Click Show, then Copy, and paste it below.", "Keep it private. It can read and change your contacts."],
      shot: {
        url: "app.hubspot.com",
        title: "Vakta",
        menu: HUBSPOT_MENU,
        open: "Keys › Service keys",
        rows: [
          { kind: "field", label: "Service key", value: "pat-na1-••••••••-••••-••••", mark: "Copy this" },
          { kind: "button", text: "Show" },
          { kind: "button", text: "Copy", mark: "Click" },
        ],
      },
    },
  ],
};

const GOOGLE_MENU = ["Branding", "Audience", "Clients", "Data Access"];
/** Stands for the address the api gives (`redirect_url`); ConnectGuide puts it in. */
export const REDIRECT = "{redirect}";
const GOOGLE: Guide = {
  need: "You need a Google account. You do this once, and the same two keys work for Google Sheets and Google Calendar.",
  steps: [
    {
      title: "Switch on the two APIs",
      body: ["In Google Cloud, create a project or choose one.", "In the API Library, search for Google Sheets API and click Enable. Do the same for Google Calendar API."],
      link: { href: "https://console.cloud.google.com/apis/library", label: "Open the API Library" },
      shot: {
        url: "console.cloud.google.com/apis/library",
        title: "API Library",
        rows: [
          { kind: "text", text: "Google Sheets API" },
          { kind: "button", text: "Enable", mark: "Click" },
          { kind: "text", text: "Google Calendar API" },
          { kind: "button", text: "Enable", mark: "Click" },
        ],
      },
    },
    {
      title: "Describe the app",
      body: [
        "Open Google Auth platform and click Get Started. Type the app name and your email, and choose External.",
        "If your business uses Google Workspace, choose Internal instead and skip the rest of this step.",
        "Under Audience, click Publish app. If you leave it on Testing, Google disconnects Vakta after 7 days.",
      ],
      link: { href: "https://console.cloud.google.com/auth/audience", label: "Open Audience" },
      shot: {
        url: "console.cloud.google.com/auth",
        title: "Audience",
        menu: GOOGLE_MENU,
        open: "Audience",
        rows: [
          { kind: "field", label: "Publishing status", value: "Testing" },
          { kind: "button", text: "Publish app", mark: "Click" },
        ],
      },
    },
    {
      title: "Create the client",
      body: ["Open Clients and click Create Client. Choose Web application.", "Under Authorized redirect URIs, click Add URI and paste this address exactly:", REDIRECT],
      link: { href: "https://console.cloud.google.com/auth/clients", label: "Open Clients" },
      shot: {
        url: "console.cloud.google.com/auth/clients",
        title: "Create client",
        menu: GOOGLE_MENU,
        open: "Clients",
        rows: [
          { kind: "field", label: "Application type", value: "Web application" },
          { kind: "field", label: "Authorized redirect URIs", value: REDIRECT, mark: "Paste the address" },
          { kind: "button", text: "Create", mark: "Click" },
        ],
      },
    },
    {
      title: "Copy the two keys",
      body: [
        "Copy the Client ID and the Client secret straight away and paste them below. Google shows the secret only once.",
        "Click Continue to Google, choose your account and tick every box.",
        "Google may say it hasn't verified this app. It is your own app, so you can click Advanced and go on.",
      ],
      shot: {
        url: "console.cloud.google.com/auth/clients",
        title: "Client created",
        menu: GOOGLE_MENU,
        open: "Clients",
        rows: [
          { kind: "field", label: "Client ID", value: "1234567890-abc….apps.googleusercontent.com", mark: "Copy this" },
          { kind: "field", label: "Client secret", value: "••••••••••••", mark: "Copy this" },
        ],
      },
    },
  ],
};

export const GUIDES: Record<string, Guide> = { whatsapp: WHATSAPP, slack: SLACK, hubspot: HUBSPOT, google_sheets: GOOGLE, google_calendar: GOOGLE };
