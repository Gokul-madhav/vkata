/** Landing page text (English; translations later). Only real product facts: no made-up
 * customers, logos, reviews or usage numbers. */
export const STEPS = [
  {
    tag: "Build",
    title: "Describe your business. Get a voice agent.",
    body: "Tell Vakta what you sell, who you call and what a good call sounds like. In about a minute you get an agent with a script, answers to common questions and the right tone, in Telugu, Hindi or English.",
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
    body: "Point your business number at an agent and it answers every call, day or night: it answers questions, books callbacks and notes what the caller wanted.",
  },
  {
    tag: "Campaigns",
    title: "Call your whole list, politely.",
    body: "Import contacts and start a campaign. Vakta checks consent and DND, keeps to legal calling hours and retries people who didn't pick up.",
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
  { icon: "languages", title: "Speaks like your customers", body: "Natural Telugu, Hindi and English, switching when the caller does." },
  { icon: "shield", title: "Compliance built in", body: "Consent records, DND checks and calling-hour rules on every single call." },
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

export const FAQ = [
  { q: "Do I need any technical skills?", a: "No. You describe your business in plain words, and Vakta builds the agent. Everything else is buttons." },
  { q: "Which languages does the agent speak?", a: "Telugu, Hindi and English today. The agent follows the caller if they switch." },
  { q: "Is it legal to call my leads?", a: "Vakta only calls people who gave consent, checks DND, and keeps to allowed calling hours. Every call goes through these checks." },
  { q: "How do credits work?", a: "1 credit is 1 minute of calls. Building a lead page uses 2 credits. You can buy more credits any time from Billing." },
  { q: "Can I hear the calls?", a: "Yes. Each call has a recording, a transcript and a short summary of what happened." },
] as const;
