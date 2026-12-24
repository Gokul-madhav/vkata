/** Landing page text (English; translations later). Only real product facts: no made-up
 * customers, logos, reviews or usage numbers. */
export const STEPS = [
  {
    tag: "Build",
    title: "Describe your business. Get a voice agent.",
    body: "Tell Vakta what you sell, who you call and what a good call sounds like. In about a minute you get an agent with a script, answers to common questions and the right tone, in English or any of 10 Indian languages.",
  },
  {
    tag: "Test",
    title: "Talk to it before anyone else does.",
    body: "Open the test console and speak to your agent right in the browser. Change a line in plain words (\"be shorter\", \"mention free delivery\") and try again.",
  },
  {
    tag: "Publish",
    title: "Publish, then ring your own phone.",
    body: "One click makes the agent live. Press Ring my phone and hear exactly what your customers will hear.",
  },
  {
    tag: "Instant leads",
    title: "A lead page that calls back in 5 minutes.",
    body: "Vakta builds a polished page for your business with your photos and logo. When someone leaves their number, your agent calls them about 5 minutes later. Already have a website? Send its form to Vakta instead.",
  },
  {
    tag: "Incoming calls",
    title: "Never miss a call again.",
    body: "Your agent answers the number we connect for you. It picks up day or night. It answers questions, takes callback requests and notes what the caller wanted. Incoming calls are a monthly add-on.",
  },
  {
    tag: "Campaigns",
    title: "Call your whole list, politely.",
    body: "Import contacts and start a campaign. Vakta checks consent and your do-not-call list, keeps to legal calling hours and retries people who didn't pick up.",
  },
  {
    tag: "Results",
    title: "See every call, and what came of it.",
    body: "Recordings, transcripts, interested leads and follow-ups in one place, with simple charts for how your agents are doing.",
  },
  {
    tag: "Assistant",
    title: "A friendly helper on every screen.",
    body: "Ask the Vakta assistant anything: \"what should I do next?\", \"show my recent calls\", \"take me to campaigns\". It looks things up, opens pages for you, and only changes things when you click.",
  },
] as const;

export const FEATURES = [
  { icon: "languages", title: "Speaks like your customers", body: "English, Hindi, Telugu, Tamil, Kannada, Malayalam, Bengali, Marathi, Gujarati, Punjabi and Odia, including mixed speech like Telugu + English." },
  { icon: "shield", title: "Compliance built in", body: "Consent, do-not-call and calling-hour rules are checked before every campaign and lead call." },
  { icon: "zap", title: "Fast callbacks", body: "Leads hear from you in about 5 minutes, while they still care." },
  { icon: "phone", title: "Your own numbers", body: "Outgoing and incoming calls on numbers you own." },
  { icon: "sparkles", title: "Edit with AI", body: "Change your agent or lead page by just saying what you want." },
  { icon: "coins", title: "Pay for what you use", body: "1 credit = 1 minute of calls. Top up any time with UPI or card." },
] as const;

export const PACKS = [
  { credits: 100, rupees: 499 },
  { credits: 500, rupees: 2299, popular: true },
  { credits: 1000, rupees: 3999 },
] as const;

export const NUMBER_RULE =
  "Your own business number. Automated calls to customers must come from a landline, 140 or 1600 number; a mobile number can't be used. If you don't have one, contact us and we help you get one.";

export const CREDITS_RULE =
  "1 credit is 1 minute of calls. Building a lead page uses 2 credits. Testing by text or web call uses a small part of a credit. Building an agent with AI, and changing it with AI, also uses credits: as much as that AI work costs, shown under Billing. A paid plan's credits renew each month, and credits you buy are added to the current month.";

export const FAQ = [
  { q: "Do I need any technical skills?", a: "No. You describe your business in plain words, and Vakta builds the agent. Everything else is buttons." },
  { q: "Which languages does the agent speak?", a: "English, Hindi, Telugu, Tamil, Kannada, Malayalam, Bengali, Marathi, Gujarati, Punjabi and Odia. You choose the languages for each agent, and mixed speech such as Telugu + English works too." },
  { q: "Is it legal to call my leads?", a: "Vakta is for calling people who agreed to hear from you. Before every campaign or lead call it checks consent, your do-not-call list, your business approval and the 9 am to 9 pm window. Promotional campaigns also need a DND lookup, and are held back until that is available." },
  { q: "Which number do the calls come from?", a: NUMBER_RULE },
  { q: "How do credits work?", a: CREDITS_RULE },
  { q: "Can it answer calls to my number?", a: "Yes, with the Incoming calls add-on. The phone rings for a few seconds, then your agent answers with a greeting you write." },
  { q: "Can I get the results into my own tools?", a: "Yes. Send them to Google Sheets, or to your own software with signed webhooks." },
  { q: "Can I hear the calls?", a: "Yes. Each call has a transcript and a short summary. It also has a recording when your agent tells callers that the call is recorded: you switch that on for each agent." },
] as const;
