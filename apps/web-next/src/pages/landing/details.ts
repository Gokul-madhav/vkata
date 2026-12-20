/** Text and numbers for the hands-on landing sections (Interactive.tsx). Only real product
 * facts; the sample-call businesses are made up and the page says so. */
export const GREETINGS = [
  { code: "en", label: "English", text: "Hello! This is {agent} from {business}. Is this a good time to talk?" },
  { code: "hi", label: "हिन्दी", text: "नमस्ते! मैं {business} से {agent} बोल रही हूँ। क्या अभी बात कर सकते हैं?" },
  { code: "te", label: "తెలుగు", text: "నమస్తే! నేను {business} నుండి {agent} మాట్లాడుతున్నాను. ఇప్పుడు మాట్లాడవచ్చా?" },
  { code: "ta", label: "தமிழ்", text: "வணக்கம்! நான் {business}-லிருந்து {agent} பேசுகிறேன். இப்போது பேசலாமா?" },
  { code: "kn", label: "ಕನ್ನಡ", text: "ನಮಸ್ಕಾರ! ನಾನು {business} ನಿಂದ {agent} ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ. ಈಗ ಮಾತನಾಡಬಹುದೇ?" },
  { code: "ml", label: "മലയാളം", text: "നമസ്കാരം! ഞാൻ {business}-ൽ നിന്ന് {agent} ആണ് സംസാരിക്കുന്നത്. ഇപ്പോൾ സംസാരിക്കാമോ?" },
] as const;

export type Interest = "medium" | "high";
export interface Turn {
  ask: string;
  reply: string;
  note: string;
  interest: Interest;
  next: string;
}
export interface Scenario {
  id: string;
  label: string;
  business: string;
  agent: string;
  turns: Turn[];
}

export const SCENARIOS: [Scenario, ...Scenario[]] = [
  {
    id: "bakery",
    label: "Bakery",
    business: "Sunrise Bakery",
    agent: "Priya",
    turns: [
      { ask: "Do you make eggless cakes?", reply: "Yes, every cake on our menu can be made eggless. Is it for a birthday?", note: "Wants an eggless cake", interest: "medium", next: "Send the cake menu" },
      { ask: "How much is a 1 kg chocolate cake?", reply: "A 1 kg chocolate cake is 850 rupees, and delivery within 5 km is free.", note: "Asked the price of 1 kg chocolate", interest: "medium", next: "Send the cake menu" },
      { ask: "I need it on Saturday at 5.", reply: "Saturday at 5, noted. Our team will confirm the order with you shortly.", note: "Needs it Saturday, 5 pm", interest: "high", next: "Confirm the Saturday order" },
    ],
  },
  {
    id: "clinic",
    label: "Clinic",
    business: "Asha Dental",
    agent: "Meera",
    turns: [
      { ask: "Are you open on Sunday?", reply: "Yes, on Sundays we are open from 10 am to 1 pm.", note: "Asked about Sunday hours", interest: "medium", next: "Call back about a visit" },
      { ask: "What does a cleaning cost?", reply: "A cleaning is 900 rupees and takes about 30 minutes.", note: "Asked the price of a cleaning", interest: "medium", next: "Call back about a visit" },
      { ask: "Can I come on Sunday at 11?", reply: "I've noted Sunday at 11. The clinic will call to confirm your time.", note: "Wants Sunday, 11 am", interest: "high", next: "Confirm the Sunday appointment" },
    ],
  },
  {
    id: "homes",
    label: "Real estate",
    business: "Lakeview Homes",
    agent: "Kavya",
    turns: [
      { ask: "Where is the project?", reply: "It's in Kompally, about 10 minutes from the Outer Ring Road.", note: "Asked about the location", interest: "medium", next: "Send the location and brochure" },
      { ask: "What does a 2 BHK cost?", reply: "2 BHK homes start at 62 lakh rupees. Shall I have the price sheet sent to you?", note: "Looking for a 2 BHK", interest: "medium", next: "Send the price sheet" },
      { ask: "Can we visit this weekend?", reply: "Of course. I'll ask the team to confirm a site visit for this weekend.", note: "Wants a visit this weekend", interest: "high", next: "Confirm the site visit" },
    ],
  },
  {
    id: "coaching",
    label: "Coaching",
    business: "Vidya Classes",
    agent: "Anu",
    turns: [
      { ask: "When does the next batch start?", reply: "The next batch starts on the 5th, with morning and evening timings.", note: "Asked about the next batch", interest: "medium", next: "Send the batch timings" },
      { ask: "What are the fees?", reply: "The full course is 18,000 rupees, and you can pay in three parts.", note: "Asked about fees", interest: "medium", next: "Send the fee details" },
      { ask: "Is there a free demo class?", reply: "Yes! I'll note a demo class for you, and the centre will confirm the day.", note: "Wants a demo class", interest: "high", next: "Confirm the demo class" },
    ],
  },
];

/** Everything in the product, by area. Each line is something that works today. */
export const INSIDE = [
  {
    tag: "Agents",
    title: "Build an agent that sounds like you",
    items: [
      ["Made from a few words", "Describe your business and the AI writes the whole agent as a draft."],
      ["Knowledge", "Add FAQs, PDF, Word or text files, and the agent answers from them."],
      ["Voice and background", "Choose a voice, and a background sound such as an office or a café."],
      ["Call steps", "Set the order of the conversation and the details to collect."],
      ["Change by chat", "Say \"never offer discounts\", check the change, then apply it."],
      ["Safe versions", "Publishing saves a fixed version, so you always know what was said."],
    ],
  },
  {
    tag: "Calling",
    title: "Reach people, and be reachable",
    items: [
      ["Campaigns", "Call a whole list inside the hours you choose, and watch it live."],
      ["Retries", "People who didn't pick up are tried again later."],
      ["Instant leads", "New leads get a call about 5 minutes after leaving their number."],
      ["Incoming calls", "An agent answers your number with your own greeting (add-on)."],
      ["Test calls", "Talk in the browser, or ring your own phone first."],
      ["Several calls at once", "From 2 at a time on the free plan to 20 on Growth."],
    ],
  },
  {
    tag: "Leads & contacts",
    title: "Bring your people in",
    items: [
      ["Lead web page", "Your logo, photos, colours and form, in five different looks."],
      ["Your own website", "Already have a form? Send its leads to Vakta."],
      ["Share kit", "A QR code, WhatsApp share and an Instagram bio line."],
      ["Import", "Upload contacts from CSV or Excel. Repeated numbers are cleaned up."],
      ["Tags", "Group your contacts so they're easy to find."],
      ["Consent records", "Keep a record of who agreed to be called, and when."],
    ],
  },
  {
    tag: "Results",
    title: "Know what came of every call",
    items: [
      ["Recordings and transcripts", "Listen back, or read along."],
      ["AI summary", "Outcome, buying interest, mood and objections for each conversation."],
      ["Follow-ups", "Callback and visit requests become a to-do list for your team."],
      ["Analytics", "See how agents and campaigns are doing over time."],
      ["Corrections", "Fix a result the AI got wrong."],
      ["Assistant", "Ask for what you need, and it finds it or opens the page."],
    ],
  },
  {
    tag: "Team & tools",
    title: "Fits the way you already work",
    items: [
      ["Roles", "Owner, admin, manager, agent and viewer."],
      ["Google Sheets", "Finished calls can be added to your spreadsheet as new rows."],
      ["WhatsApp", "Details, booking confirmations and missed-call messages from your own WhatsApp Business number."],
      ["Google Calendar", "Bookings made by your agent appear in your calendar."],
      ["Slack and HubSpot", "Interested leads in your Slack channel, and call notes on the person in HubSpot."],
      ["Webhooks", "Signed messages to your own software, retried if they fail."],
      ["Audit log", "A record of who changed what, which the app can't edit."],
      ["Private by design", "Every business sees only its own data, enforced in the database."],
      ["Easy sign-in", "Google, a phone code, an email link or a password."],
    ],
  },
] as const;

/** Starting prices, as seeded in the database (migrations 0010 and 0018). Vakta admin can
 * change the live ones: if it does, change them here too. */
export const PLANS = [
  { code: "trial", name: "Trial", rupees: 0, minutes: 100, calls: 2, agents: 2, seats: 3 },
  { code: "starter", name: "Starter", rupees: 4999, minutes: 1000, calls: 5, agents: 5, seats: 5 },
  { code: "growth", name: "Growth", rupees: 19999, minutes: 5000, calls: 20, agents: 20, seats: 20 },
] as const;
export const INBOUND_ADDON = { rupees: 999, days: 30 } as const;
