/** Text of the public pages Razorpay asks for (About, Contact, Pricing, Terms, Privacy, Refunds)
 * plus Delivery. Plain data: a string is a paragraph, an array is a bullet list.
 * `{key}` prints a COMPANY value (a line whose value is empty is left out); `[[/path|words]]` is a link.
 * Every line must match what the product does: change both together. */
export type Block = Line | readonly Line[];
/** `any`: the first version whose company details are all filled in (company.ts); a line with no
 * such version is left out, so the public pages never show a gap. */
export type Line = string | { any: readonly string[] };
export interface Section {
  title: string;
  body: readonly Block[];
}
export interface Doc {
  path: string;
  title: string;
  intro: Line;
  /** Shows "Last updated". */
  policy: boolean;
  sections: readonly Section[];
}

const CONTACT: Section = {
  title: "Contact us",
  body: [
    { any: ["{legalName}, {address}", "{legalName}"] },
    "Email: {email}",
    "Phone: {phone} ({hours})",
    "All the ways to reach us are on the [[/contact|contact page]].",
  ],
};

export const ABOUT: Doc = {
  path: "/about",
  title: "About us",
  intro: "Vakta helps Indian businesses talk to their customers on the phone with AI voice agents.",
  policy: false,
  sections: [
    {
      title: "What we do",
      body: [
        "Vakta is online software. A business describes what it sells and who it calls, and Vakta builds a voice agent that can hold a phone conversation in English, Hindi, Telugu, Tamil, Kannada, Malayalam, Bengali, Marathi, Gujarati, Punjabi or Odia.",
        "Businesses use it to:",
        [
          "call back people who asked to be contacted",
          "call customers who agreed to hear from them, such as for reminders",
          "answer incoming calls",
          "see recordings, transcripts and results in one place",
        ],
      ],
    },
    {
      title: "How we work",
      body: [
        "Vakta is for calling people who agreed to be called. Before every campaign or lead call, it checks consent, the do-not-call list, the business's approval and the calling hours of 9 am to 9 pm.",
      ],
    },
    {
      title: "Who runs Vakta",
      body: [{ any: ["Vakta is owned and run by {legalName}, based at {address}.", "Vakta is owned and run by {legalName}."] }, "Questions? See the [[/contact|contact page]]."],
    },
  ],
};

export const CONTACT_PAGE: Doc = {
  path: "/contact",
  title: "Contact us",
  intro: "How to reach us about your account, a payment, or a call you received.",
  policy: false,
  sections: [
    { title: "Customer support", body: ["Email: {email}", "Phone: {phone} ({hours})"] },
    { title: "Registered business", body: ["{legalName}", "{address}"] },
    {
      title: "Payments and refunds",
      body: [
        {
          any: [
            "Email {email} with your Vakta account email and the Razorpay payment ID, which starts with pay_. See the [[/refunds|refund policy]] for what we refund and how long it takes.",
            "Keep the Razorpay payment ID, which starts with pay_: we use it to find your payment. See the [[/refunds|refund policy]] for what we refund and how long it takes.",
          ],
        },
      ],
    },
    {
      title: "Got a call you did not want?",
      body: [
        "Tell the agent to stop calling, and your number goes on that business's do-not-call list.",
        "You can also email {email} with your number, the number that called you and the time of the call, and we will look into it.",
      ],
    },
    {
      title: "Complaints",
      body: [
        "{grievanceName}, {grievanceTitle}",
        { any: ["Email: {email}. Phone: {phone}.", "Email: {email}.", "Phone: {phone}."] },
        "We confirm a complaint within 48 hours and aim to settle it within one month.",
      ],
    },
  ],
};

export const TERMS: Doc = {
  path: "/terms",
  title: "Terms and conditions",
  intro: "The agreement between you and us when you use Vakta.",
  policy: true,
  sections: [
    {
      title: "Who these terms are between",
      body: [
        {
          any: [
            "Vakta is run by {legalName}, {address} (\"we\", \"us\"). \"You\" means the business that opens an account and everyone who uses it for that business.",
            "\"We\" and \"us\" mean the company that runs Vakta. \"You\" means the business that opens an account and everyone who uses it for that business.",
          ],
        },
        "By creating an account or paying for Vakta, you accept these terms, the [[/privacy|privacy policy]] and the [[/refunds|refund policy]]. If you accept for a business, you confirm you are allowed to. You must be at least 18.",
      ],
    },
    {
      title: "What Vakta does",
      body: [
        "Vakta lets you build AI voice agents that make and answer phone calls, run call campaigns, publish lead pages, and see recordings, transcripts and summaries of calls.",
        "It relies on phone networks and other companies' services, so we cannot promise that it will always be available or that every call will connect.",
      ],
    },
    {
      title: "Your account",
      body: [
        [
          "Give correct details, including the business documents we ask for, and keep them up to date.",
          "Keep your sign-in details safe. You are responsible for what happens in your account.",
          "We must approve your business before you can run campaigns, and we may refuse or withdraw approval.",
          { any: ["Tell us straight away at {email} if you think someone else has used your account.", "Tell us straight away if you think someone else has used your account."] },
        ],
      ],
    },
    {
      title: "Rules for calling people",
      body: [
        "You decide who is called and what your agent says, so you are responsible for your calls. You must:",
        [
          "call only people who gave you clear consent for that kind of call, and keep proof of it",
          "stop calling anyone who asks you to",
          "follow Indian law, including TRAI's rules on commercial calls, DLT registration and the Digital Personal Data Protection Act, 2023",
          "tell people when a call is recorded or uses AI, wherever the law requires it",
          "use only phone numbers you have the right to use",
        ],
        "The checks built into Vakta help you, but they do not replace your own duty to follow the law.",
      ],
    },
    {
      title: "What is not allowed",
      body: [
        "You must not use Vakta for:",
        [
          "spam, or calls to bought or scraped phone lists",
          "fraud, or pretending to be another person, business, bank or government office",
          "asking people for OTPs, PINs, passwords or card numbers",
          "threats, harassment, hate or adult content",
          "gambling, illegal goods or services, or anything else banned by law",
          "emergency services, or any use where a failed call could hurt someone",
          "breaking into, overloading, copying or reselling Vakta without our written permission",
        ],
      ],
    },
    {
      title: "AI can make mistakes",
      body: [
        "Agents, transcripts and summaries are made by AI and can be wrong. Test your agent before you publish it, and check anything important before you act on it. Vakta does not give legal, medical or financial advice.",
      ],
    },
    {
      title: "Prices and payment",
      body: [
        [
          "Current prices are on the [[/pricing|pricing page]], in Indian rupees. The amount shown at checkout is the full amount you pay.",
          "Payments are handled by Razorpay. We never see or store your full card number, CVV, UPI PIN or bank password.",
          "Credit packs and add-ons are one-time payments. We do not charge you again automatically.",
          "We may change prices. A new price applies only to what you buy after the change.",
        ],
      ],
    },
    {
      title: "Credits",
      body: [
        [
          "1 credit is 1 minute of calls. Some other things also use credits, such as 2 credits to build a lead page. Testing an agent by text or web call, the agent builder and the in-app assistant use a small part of a credit, based on the AI and voice they use. A test on a real phone is charged like any call.",
          "A paid plan's credits renew once a month. The Billing page shows the date. Unused plan credits do not carry over.",
          "The Free plan has 1 agent and 10 credits. The credits are given one time per account, with the first business you create. They do not renew.",
          "Credits you buy are added to your current billing month. Any left at the end of that month expire.",
          "Credits can be used only inside Vakta. They are not money, earn no interest, and cannot be moved to another account or exchanged for cash. Refunds follow the [[/refunds|refund policy]].",
        ],
      ],
    },
    {
      title: "Your content and data",
      body: [
        "Your contacts, scripts, files, recordings and results stay yours. You allow us, and the companies that help us run Vakta, to use them to provide the service to you. You confirm you have the right to give them to us.",
        "Vakta itself, including its software, design and name, belongs to us.",
      ],
    },
    {
      title: "Closing or pausing an account",
      body: [
        { any: ["You can stop using Vakta at any time, and can ask us to close your account by emailing {email}.", "You can stop using Vakta at any time, and can ask us to close your account."] },
        "We may pause or close an account that breaks these terms or the law, is used for fraud, or puts people or other customers at risk. Where we can, we will tell you first and give you a chance to fix the problem.",
      ],
    },
    {
      title: "Limits on our responsibility",
      body: [
        "Vakta is provided as it is. As far as the law allows, we are not responsible for lost profit, lost business or other indirect loss, and our total responsibility to you is limited to what you paid us in the 3 months before the problem.",
        "If someone makes a claim against us because of your calls, your content or your breach of these terms, you will cover our reasonable losses and costs.",
        "Nothing here removes rights that the law does not allow us to remove.",
      ],
    },
    {
      title: "Law and disputes",
      body: [{
          any: [
            "Indian law applies. Please contact us first so we can try to settle things. If we cannot, the courts in {courtCity}, India will decide.",
            "Indian law applies. Please contact us first so we can try to settle things. If we cannot, the courts in India will decide.",
          ],
        }],
    },
    {
      title: "Changes to these terms",
      body: ["We may update these terms. The new version goes on this page with a new date, and we will email account owners about important changes before they apply."],
    },
    CONTACT,
  ],
};

export const PRIVACY: Doc = {
  path: "/privacy",
  title: "Privacy policy",
  intro: "What personal data Vakta collects, why, who sees it, and what you can ask us to do with it.",
  policy: true,
  sections: [
    {
      title: "Who is responsible for the data",
      body: [
        { any: ["Vakta is run by {legalName}, {address}.", "Vakta is run by {legalName}."] },
        [
          "For data about our own customers and website visitors, we decide how it is used.",
          "For data about the people our customers call, or who call them, that business decides. We handle the data for that business, on its instructions.",
        ],
      ],
    },
    {
      title: "Data we collect",
      body: [
        [
          "Account: name, email, phone number if you sign in with it, business name, and your password in hashed form.",
          "Business approval: the business identity and telecom registration details you submit.",
          "Contacts you add: names, phone numbers, consent records and any other details you upload.",
          "Lead pages: what a person types in the form, and the consent they ticked.",
          "Calls: numbers, time, length, transcript, summary, and a recording if recording is on for that agent.",
          "Payments: what you bought, the amount, and Razorpay's order and payment IDs. Card, UPI and bank details go to Razorpay and not to us.",
          "Technical: IP address, browser type, error reports and a log of important actions in the account.",
        ],
      ],
    },
    {
      title: "Why we use it",
      body: [
        [
          "to run Vakta: make and answer calls, and show you the results",
          "to check consent, do-not-call lists and calling hours",
          "to take payments, give refunds and keep accounts",
          "to keep accounts safe and stop misuse",
          "to answer your questions and tell you about your account",
          "to follow the law",
        ],
        "We use data with consent, or for other uses the law allows. We do not sell personal data or use it for advertising.",
      ],
    },
    {
      title: "Who we share it with",
      body: [
        "We share only what each company needs for its part:",
        [
          "Plivo: phone calls and recordings",
          "Sarvam AI: turning speech into text and text into speech, and backup AI replies",
          "Anthropic: the AI model that writes replies and call summaries",
          "Google: sign-in, and Google Sheets or Google Calendar if you connect them",
          "Meta (WhatsApp), Slack and HubSpot: only if you connect them",
          "Razorpay: payments and refunds",
          "our hosting, email and error-tracking providers",
        ],
        "Data also goes to any tool you connect yourself, such as a webhook. We may share data with authorities when the law requires it.",
        "Some of these companies process data outside India. We send it only where Indian law allows.",
      ],
    },
    {
      title: "If you got a call from a business using Vakta",
      body: [
        { any: ["That business holds your details and decides how they are used. Ask it to correct or delete them, or tell the agent to stop calling. You can also write to us at {email} and we will pass your request to the business.", "That business holds your details and decides how they are used. Ask it to correct or delete them, or tell the agent to stop calling. You can also write to us and we will pass your request to the business."] },
      ],
    },
    {
      title: "How long we keep it",
      body: [
        [
          "Call recordings: 15 days after the call. Then they are deleted automatically.",
          "The words of a call (transcript): 180 days after the call. The short summary stays with the call.",
          "Account, contact and other call data: while the account is open, or until the business erases it.",
          "When a business erases a contact, we remove the person's details, transcripts and recordings. We keep the phone number on a do-not-call list so that the person is not called again.",
          "When an account is closed at the owner's request, we delete its personal data within 30 days.",
          "Payment, tax and legal records: as long as the law requires.",
        ],
      ],
    },
    {
      title: "How we protect it",
      body: [
        "Passwords are hashed, each business's data is kept apart from every other's, access depends on a person's role, and important actions are logged. No system is perfectly safe. If a breach affects your data, we will tell you and the authorities as the law requires.",
      ],
    },
    {
      title: "Cookies and browser storage",
      body: [
        "We use one cookie to keep you signed in, and browser storage to remember choices such as language and theme. Google sign-in and Razorpay may set their own cookies when you use them. We do not use advertising cookies.",
      ],
    },
    {
      title: "Your rights",
      body: [
        { any: ["You can ask us for a copy of your personal data, to correct or delete it, or to withdraw your consent. You can also name someone to use these rights if you die or are unable to. Email {email} from your account's email address. We may need to check who you are.", "You can ask us for a copy of your personal data, to correct or delete it, or to withdraw your consent. You can also name someone to use these rights if you die or are unable to. Write to us from your account's email address. We may need to check who you are."] },
        "If you withdraw consent that a feature needs, that feature will stop working for you.",
      ],
    },
    { title: "Children", body: ["Vakta is for businesses. It is not meant for anyone under 18, and we do not knowingly open accounts for them."] },
    {
      title: "Complaints",
      body: [
        {
          any: [
            "Write to {grievanceName}, {grievanceTitle}, at {email} or call {phone}. We confirm a complaint within 48 hours and aim to settle it within one month. If you are not satisfied, you can complain to the Data Protection Board of India.",
            "We confirm a complaint within 48 hours and aim to settle it within one month. If you are not satisfied, you can complain to the Data Protection Board of India.",
          ],
        },
      ],
    },
    { title: "Changes to this policy", body: ["New versions go on this page with a new date. We will email account owners about important changes."] },
    CONTACT,
  ],
};

export const REFUNDS: Doc = {
  path: "/refunds",
  title: "Cancellation and refund policy",
  intro: "You can ask for a full refund within 7 days of paying if you have not used what you bought.",
  policy: true,
  sections: [
    {
      title: "Cancelling",
      body: [
        [
          "Credit packs, monthly plans and the Incoming calls add-on are one-time payments. Nothing renews by itself, so there is nothing to cancel.",
          "The add-on stops at the end of the days you paid for, unless you buy it again.",
          "A paid plan works until the end of the month you paid for. Then your account goes back to the Free plan, unless you pay for another month.",
        ],
      ],
    },
    {
      title: "When you get a full refund",
      body: [
        [
          "Credit pack: you ask within 7 days of paying and have used none of its credits. Your plan's own credits are counted as used first.",
          "Incoming calls add-on: you ask within 7 days of paying and no incoming call has been answered with it.",
          "Monthly plan: you ask within 7 days of paying and have used none of its minutes.",
          "You were charged twice, or charged the wrong amount. We refund the extra amount, even after 7 days.",
          "You paid but did not get your credits, add-on or plan, and we cannot fix it.",
        ],
        "You can still ask within the 7 days if your unused credits expired at the end of the month.",
      ],
    },
    {
      title: "When we do not refund",
      body: [
        [
          "credits, minutes or add-on days that you have used, or a pack you have partly used",
          "other requests made more than 7 days after paying",
          "calls that were not answered, or did not lead to a sale",
          "accounts closed for breaking the [[/terms|terms]]",
        ],
        "If a fault in Vakta wasted your credits, tell us. We will give the credits back or refund their value.",
      ],
    },
    {
      title: "How to ask",
      body: [{
          any: [
            "Email {email} from your account's email address with the Razorpay payment ID (it starts with pay_) and the reason. You can also call {phone}, {hours}.",
            "Email {email} from your account's email address with the Razorpay payment ID (it starts with pay_) and the reason.",
            "Write to us from your account's email address with the Razorpay payment ID (it starts with pay_) and the reason. See the [[/contact|contact page]].",
          ],
        }],
    },
    {
      title: "How long it takes",
      body: [
        [
          "We reply within 2 working days.",
          "If we approve the refund, we start it within 3 working days of that reply.",
          "The money usually reaches you 5 to 7 working days after that.",
        ],
        "Refunds go back to the card, UPI account or bank account you paid from, through Razorpay. If that is not possible, we will agree on a bank transfer with you. We do not take any fee from a refund.",
      ],
    },
    {
      title: "Failed payments",
      body: [
        "If money left your account but the payment failed, your bank usually returns it by itself within 5 to 7 working days. If it does not, email us the payment details and we will check with Razorpay.",
      ],
    },
    CONTACT,
  ],
};

export const DELIVERY: Doc = {
  path: "/delivery",
  title: "Shipping and delivery policy",
  intro: "Vakta is online software. We do not ship any physical goods, and there are no delivery charges.",
  policy: true,
  sections: [
    {
      title: "When you get what you paid for",
      body: [
        [
          "Credits and add-ons: in your account as soon as the payment is confirmed, normally within a few minutes.",
          "Monthly plans: start as soon as the payment is confirmed, normally within a few minutes.",
        ],
        "You can build and test agents as soon as you sign up. Calling your own customers also needs your business and phone number to be approved. This depends on your documents and on telecom registration, so it can take longer.",
      ],
    },
    {
      title: "If something does not arrive",
      body: [
        { any: ["Refresh the Billing page first. If your credits are still missing after 1 hour, email {email} with the Razorpay payment ID. We will add them or refund you under the [[/refunds|refund policy]].", "Refresh the Billing page first. If your credits are still missing after 1 hour, send us the Razorpay payment ID. We will add them or refund you under the [[/refunds|refund policy]]."] },
      ],
    },
    CONTACT,
  ],
};

export const PRICING: Doc = {
  path: "/pricing",
  title: "Pricing",
  intro: "All prices are in Indian rupees (INR). 1 credit is 1 minute of calls.",
  policy: false,
  sections: [
    {
      title: "Good to know",
      body: [
        [
          "The amount shown at checkout is the full amount you pay.",
          "Pay by UPI, card or net banking through Razorpay.",
          "Credit packs, monthly plans and add-ons are one-time payments. Nothing is charged automatically.",
          "A paid plan's credits renew once a month and do not carry over. The Free plan's 10 credits are given one time.",
          "Bought credits are added to your current billing month and expire when it ends.",
          "Building a lead page uses 2 credits.",
        ],
        "You can ask for a refund within 7 days if you have not used what you bought. See the [[/refunds|refund policy]].",
      ],
    },
  ],
};
