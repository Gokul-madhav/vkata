"""api settings. Every value comes from an environment variable (see .env.example)."""

from __future__ import annotations

from datetime import time
from decimal import Decimal
from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, model_validator

from shared_schemas.settings import BaseServiceSettings


def _is_local(url: str) -> bool:
    return (urlsplit(url).hostname or "") in ("", "localhost", "127.0.0.1", "0.0.0.0", "::1")  # noqa: S104


class ApiSettings(BaseServiceSettings):
    service_name: str = "api"

    # The api connects as the non-owner role `app_user` so Row Level Security applies
    # (docs/data-model.md section 6). Migrations connect as the owner.
    database_url: str = "postgresql+asyncpg://app_user:vkata_app@localhost:5432/vkata"
    database_migration_url: str = ""  # empty = database_url
    database_pool_size: int = 5
    database_echo: bool = False
    redis_url: str = "redis://localhost:6379/0"

    # Comma-separated, e.g. "http://localhost:5173,https://app.example.com".
    cors_origins: str = "http://localhost:5173"

    # Public HTTPS/WSS URLs (locally: the tunnel, docs/runbooks/local-tunnel.md). Used for the
    # Plivo Answer URL, webhooks and the <Stream> URL from Phase 5 on.
    public_api_url: str = ""
    public_voice_ws_url: str = ""

    # How the api reaches the voice-engine on the private network (status page; drain in Phase 6).
    voice_engine_internal_url: str = "http://localhost:8001"

    # S3-compatible object storage: MinIO locally, AWS S3 later (configuration only).
    s3_endpoint_url: str = ""  # empty = AWS default endpoint for s3_region
    # The same storage as a browser reaches it, for the links people open (recordings). Needed when
    # s3_endpoint_url is a private name (Docker's "minio"). Empty = use s3_endpoint_url.
    s3_public_endpoint_url: str = ""
    s3_region: str = "ap-south-1"
    s3_bucket: str = "vkata-local"
    s3_access_key_id: str = ""
    s3_secret_access_key: SecretStr = SecretStr("")
    s3_force_path_style: bool = True  # MinIO needs path-style; AWS S3 accepts it too

    ready_timeout_s: float = 2.0
    # /health/all: the background jobs count as stopped after this long without a heartbeat.
    heartbeat_max_age_s: int = 420

    # ---- auth (Phase 2) ----
    jwt_secret: SecretStr = SecretStr("local-dev-only-jwt-secret-change-me-0000")
    jwt_issuer: str = "vkata-api"
    access_token_ttl_s: int = 900  # 15 min
    refresh_token_ttl_days: int = 30
    refresh_cookie_name: str = "vk_refresh"
    # Browsers accept Secure cookies on http://localhost, so this stays true locally too.
    cookie_secure: bool = True
    # Firebase Authentication. Set the project id to turn on "/auth/firebase" (web-next signs
    # in with Firebase). AUTH_PASSWORD_LOGIN=false turns off vkata's own email + password
    # endpoints (register, login, forgot/reset password) once no app uses them.
    firebase_project_id: str = ""
    auth_password_login: bool = True
    email_verify_ttl_h: int = 48
    password_reset_ttl_min: int = 60
    invitation_ttl_days: int = 7

    # Links in emails point at the web app.
    web_base_url: str = "http://localhost:5174"
    # console = written to the api log (dev); smtp = really sent (common/email.py).
    email_backend: Literal["console", "smtp"] = "console"
    smtp_host: str = ""
    smtp_port: int = 587  # 587 = STARTTLS, 465 = TLS
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    email_from: str = "vkata <no-reply@vkata.local>"

    # Rate limits: "<max>/<window seconds>", counted in Redis per hashed IP or email.
    rate_login_ip: str = "20/300"
    rate_login_email: str = "5/300"
    rate_signup_ip: str = "10/3600"
    rate_reset_ip: str = "10/3600"
    rate_reset_email: str = "3/3600"
    rate_resend_user: str = "3/3600"
    rate_invite_org: str = "30/3600"
    # Read by uvicorn itself: the proxy addresses whose X-Forwarded-For is believed. Without it,
    # everyone behind the load balancer shares one address in the per-IP limits (warned at start).
    forwarded_allow_ips: str = ""

    # ---- agents and knowledge (Phase 3, ADR 0006) ----
    anthropic_api_key: SecretStr = SecretStr("")  # test console (conversation LLM)
    openai_api_key: SecretStr = SecretStr("")  # embeddings
    embedding_provider: Literal["openai", "fake"] = "openai"  # fake = tests only
    embedding_model: str = "text-embedding-3-small"
    embedding_batch_size: int = 128  # inputs per API request (OpenAI allows up to 2048)
    llm_timeout_s: float = 20.0
    knowledge_max_upload_mb: int = 10
    knowledge_max_pages: int = 500
    knowledge_max_chars: int = 2_000_000  # extracted text per document
    # ~600 chars ≈ one topic (a project, an FAQ): small enough that one detail is not diluted
    # by the rest of a long section (live check, ADR 0006), and k=4 still fits a phone turn.
    knowledge_chunk_chars: int = 600
    knowledge_chunk_overlap: int = 100
    knowledge_top_k: int = 4
    # Chunks scoring below this cosine similarity are not given to the LLM (still shown in
    # the console). Tune per embedding model.
    knowledge_min_score: float = 0.2
    rate_test_chat_user: str = "60/600"
    # Test calls from one org to numbers outside its test numbers (consent ticked per call).
    rate_test_call_org: str = "30/3600"
    # Signs and verifies service tokens between voice-engine and api (`aud=vkata:internal`).
    internal_service_secret: SecretStr = SecretStr("local-dev-only-internal-secret-change-me-00")
    agent_config_cache_ttl_s: int = 3600  # versions are immutable; TTL only bounds memory

    # ---- Phase 4: contacts, compliance, campaigns (compliance.md, ADR 0007) ----
    # Platform-wide calling window (contact's local time). TRAI's 3rd Amendment sets no hours;
    # this is a conservative cap that org and campaign windows can only narrow.
    calling_window_start: time = time(9, 0)
    calling_window_end: time = time(21, 0)
    # Landlines for service/transactional calls by non-BFSI sectors outside the 1601 phase:
    # not settled by the regulation text (legal review). Promotional from a landline is never
    # allowed regardless.
    allow_landline_commercial: bool = True
    # TCCCPR 2(y): explicit consent counts once registered in the DLT Consent Register.
    require_dlt_consent_registration: bool = True
    consent_validity_promotional_days: int = 180  # D6, pending legal review
    consent_validity_service_days: int = 7  # TCCCPR 2(bh)(ii)
    consent_validity_transactional_minutes: int = 30
    # Customer-preference (DND) checks for promotional calls. No sender-side lookup exists
    # yet, so promotional dials fail closed.
    dnd_mode: Literal["fail_closed"] = "fail_closed"
    # fake = tests/local only (refused in staging/production); plivo = real calls (Phase 5).
    telephony_provider: Literal["fake", "plivo"] = "fake"
    # Per provider account (Plivo India limits verified 2026-11-25, ADR 0007: 50 at once, 2 CPS).
    # Calls in flight across all orgs. Plivo India allows 50, but the voice-engine's capacity is
    # not measured yet: 2 for the pilot (owner decision 2026-12-11). Raise after a ramp-up test.
    provider_max_concurrent: int = 2
    max_sessions_per_task: int = 20  # the voice engine's own limit: only compared at the start
    provider_cps: int = 2  # call attempts per second
    # Deployment cap per org, on top of the plan's own limit (Phase 9): the lower one wins.
    org_default_max_concurrent: int = 2
    call_slot_lease_s: int = 1800  # a slot is reclaimed if its call never reports an end
    dispatch_batch: int = 20  # jobs one dispatcher pass may start per campaign
    # A dial the provider refused before anything rang (rate limit, its concurrency limit,
    # unreachable) is tried again a minute later this many times without using up an attempt.
    dial_error_retries: int = 3
    contact_import_max_mb: int = 10
    contact_import_max_rows: int = 50_000
    # FakeProvider only: seconds between simulated call events.
    fake_call_step_s: float = 2.0

    # ---- Phase 5: telephony (ADR 0002, docs/telephony.md) ----
    plivo_auth_id: str = ""
    plivo_auth_token: SecretStr = SecretStr("")
    # Incoming calls (modules/inbound): the Plivo Application our answering numbers point to.
    plivo_inbound_app_name: str = "vkata-inbound"
    plivo_api_base: str = "https://api.plivo.com/v1"
    plivo_timeout_s: float = 10.0
    # Comma-separated E.164 numbers. When set, only these numbers are ever dialled (any
    # provider). Outside staging/production a real provider refuses to dial without it, so a
    # local mistake can't ring strangers.
    dial_allowlist: str = ""
    ring_timeout_s: int = 30
    # Plivo time_limit = agent max call duration + this buffer (hard stop at the provider).
    call_time_limit_buffer_s: int = 60
    # Stream audio format (ADR 0001: mu-law 8 kHz is Plivo's recommended option).
    stream_content_type: str = "audio/x-mulaw;rate=8000"
    voice_session_ttl_s: int = 120  # the Answer URL's token for the voice-engine
    # Phase 5 fallback: the Answer XML speaks the AI-identity and recording disclosures with
    # Plivo <Speak> (en-US voice). Off from Phase 6: the voice pipeline speaks them in the
    # agent's own voice and language (and then skips them if this is on).
    answer_speak_disclosures: bool = False
    # transfer_to_human: how long the <Dial> to the human rings.
    transfer_ring_timeout_s: int = 30
    # Incoming calls ring this many seconds before the agent picks up (Plivo <Wait> before the
    # stream delays answering; the caller hears normal ringing and nothing is billed). 0 = at once.
    inbound_ring_s: int = Field(default=3, ge=0, le=15)
    # Incoming calls are a paid monthly add-on (Billing -> Incoming calls; price in Vakta admin).
    # Without an active add-on an incoming call hears "not taking calls". False = free for all.
    inbound_addon_required: bool = True
    # Browser voice test (agent console): where the browser opens the voice WebSocket, and how
    # long its single-use ticket lives.
    browser_voice_ws_url: str = "ws://localhost:8001"
    voice_test_ticket_ttl_s: int = 60
    # Record answered calls with Plivo's Record API (only when the agent has a recording
    # disclosure line and it is spoken).
    record_calls: bool = True
    # Local development only: record every answered call (test calls and campaign calls) even
    # when the agent has no recording line, so nothing extra is spoken. Locally a real provider
    # only dials DIAL_ALLOWLIST and approved test numbers. Refused in staging/production: real
    # customers must be told the call is recorded (compliance.md H, DPDP notice).
    record_calls_silently: bool = False
    # Per-call cost (calls/costs.py). Rupees per US dollar for dollar prices (Claude, Plivo's
    # reported charge), the currency of the provider's TotalCost (it sends none: USD on this
    # account), and the rough hosting share: monthly server + phone number rental (single
    # server ≈ ₹3,700, ADR 0003, + ₹200 Plivo number) spread over the call minutes expected
    # in a month (pilot: ~100 calls/day x 3 min).
    cost_usd_inr: Decimal = Decimal("88")
    cost_provider_currency: str = "USD"
    cost_infra_inr_month: Decimal = Decimal("3900")
    cost_infra_minutes_month: int = 9000
    recording_max_s: int = 3600
    recording_max_mb: int = 200
    recording_fetch_attempts: int = 5
    # Call intelligence (Phase 7): post-call analysis with structured JSON output. A separate
    # model from the conversation one; an org can override it in organization settings
    # ("analysis_model"). Opus 5.5 by default; Sonnet 5.5 / Haiku 5.5 cost less per call.
    analysis_model: str = "claude-opus-5-5"
    analysis_effort: str = "low"
    # Server-side refusal fallbacks (beta) for the models that support them.
    analysis_fallbacks: bool = True
    analysis_timeout_s: float = 120.0
    # Wait after a call ends before analysing it (the voice-engine's last transcript batch).
    analysis_delay_s: int = 20
    analysis_max_attempts: int = 3
    analysis_max_transcript_chars: int = 60000

    # Agent builder + assistant (describe an agent in a few words; change it by chat).
    # Empty model = use ANALYSIS_MODEL (the model already known to work for this workspace).
    agent_builder_model: str = ""
    agent_builder_effort: str = "medium"
    agent_builder_fallbacks: bool = True
    agent_builder_timeout_s: float = 150.0
    rate_agent_builder_user: str = "40/600"
    # Buying credits with Razorpay. Off until the key id and secret are set (test keys in dev).
    razorpay_key_id: str = ""
    razorpay_key_secret: SecretStr = SecretStr("")
    razorpay_webhook_secret: SecretStr = SecretStr("")
    # Credit packs: "code:credits:rupees,..." (1 credit = 1 call minute). Only the starting
    # list: once the platform admin saves packs (Admin -> Credit packs), the saved list wins.
    credit_packs: str = "starter:100:499,growth:500:2299,scale:1000:3999"
    # In-app assistant (chat bubble): effort for its model turns, and its own rate limit.
    assistant_effort: str = "low"
    rate_assistant_user: str = "60/600"
    # Instant leads (modules/instant): public lead form / intake URL, per visitor IP and per
    # agent; and what building a lead web page costs (1 credit = 1 minute of calls).
    rate_instant_ip: str = "20/600"
    rate_instant_agent: str = "300/3600"
    rate_booking_ip: str = "20/600"  # tries to book on the public booking page
    rate_booking_org: str = "300/3600"
    rate_booking_mail: str = "40/86400"  # emails about online bookings, per business
    instant_page_credits: int = 2

    # ---- Phase 9: usage, billing, integrations (ADR 0010) ----
    # Fernet key(s) for secrets at rest (webhook signing secrets, OAuth tokens). Comma-separated:
    # the first encrypts, all decrypt (rotation). Empty in development = derived from JWT_SECRET.
    encryption_keys: SecretStr = SecretStr("")
    # "manual" = plans changed by the owner (dev) or an operator; Razorpay comes later.
    billing_provider: Literal["manual"] = "manual"
    # True = owners may switch plans without paying (local trials only; refused in production).
    billing_self_serve_plans: bool = False
    # Platform admins (the vkata operator, not a customer): comma-separated emails. Such a user,
    # with a confirmed email, gets the Admin screens: every business, KYC/DLT approval, plans
    # and prices, credit packs, calling numbers. When set, businesses can no longer approve
    # their own KYC or DLT headers (they submit, the platform admin approves).
    platform_admin_emails: str = ""
    webhook_timeout_s: float = 10.0
    webhook_max_attempts: int = 6
    # Local receivers (http://, localhost, private IPs). Never in staging/production.
    webhook_allow_private_urls: bool = False
    # Where Google sends people back after sign-in (Sheets, Calendar). The client id and secret are
    # not here: each business adds its own on the Integrations page.
    google_oauth_redirect_url: str = (
        "http://localhost:8000/api/v1/integrations/google-sheets/callback"
    )
    # Reconciliation (beat every 60 s): calls with no provider news for this long are polled.
    reconcile_after_s: int = 120
    # A dialled call with no provider id and no callback after this long is failed, never
    # retried (the provider may have placed it: retrying could ring the person twice).
    reconcile_lost_after_s: int = 900
    # An answered call whose stream never started is hung up after this long.
    reconcile_no_stream_s: int = 90

    @property
    def dial_allowlist_set(self) -> frozenset[str]:
        return frozenset(n.strip() for n in self.dial_allowlist.split(",") if n.strip())

    @property
    def dial_guard_required(self) -> bool:
        """A real provider on a development server: never dial a number nobody listed."""
        return self.telephony_provider != "fake" and self.environment not in (
            "staging",
            "production",
        )

    @property
    def dial_guard_on(self) -> bool:
        return self.dial_guard_required or bool(self.dial_allowlist_set)

    @property
    def platform_admin_set(self) -> frozenset[str]:
        return frozenset(
            e.strip().lower() for e in self.platform_admin_emails.split(",") if e.strip()
        )

    @property
    def migration_url(self) -> str:
        return self.database_migration_url or self.database_url

    @model_validator(mode="after")
    def _production_safety(self) -> Self:  # noqa: PLR0912 - one branch per rule
        if self.environment not in ("staging", "production"):
            return self
        problems = []
        secret = self.jwt_secret.get_secret_value()
        if len(secret) < 32 or secret.startswith("local-dev-only"):
            problems.append("JWT_SECRET must be set to a random value of 32+ characters")
        internal = self.internal_service_secret.get_secret_value()
        if len(internal) < 32 or internal.startswith("local-dev-only"):
            problems.append(
                "INTERNAL_SERVICE_SECRET must be set to a random value of 32+ characters"
            )
        if self.telephony_provider == "fake":
            problems.append("TELEPHONY_PROVIDER=fake is for tests and local development only")
        if self.environment == "production" and self.dial_allowlist_set:
            problems.append(
                "DIAL_ALLOWLIST is for development and staging only: it lets every org place "
                "test calls to those numbers"
            )
        if self.calling_window_start < time(9, 0) or self.calling_window_end > time(21, 0):
            problems.append(
                "CALLING_WINDOW_START/END must stay within 09:00-21:00 IST (TRAI calling hours); "
                "a wider window is for local testing only"
            )
        if self.telephony_provider == "plivo" and not self.public_api_url.startswith("https://"):
            problems.append("PUBLIC_API_URL must be an https:// URL for Plivo callbacks")
        if any(h in self.s3_public_endpoint_url for h in ("//localhost", "//127.0.0.1")):
            problems.append(
                "S3_PUBLIC_ENDPOINT_URL points at localhost: recording links would open on the "
                "listener's own computer. Set the storage's real address, or leave it empty on AWS"
            )
        if self.embedding_provider == "fake":
            problems.append("EMBEDDING_PROVIDER=fake is for tests only")
        if self.email_backend == "console":
            problems.append("EMAIL_BACKEND=console is for local development only")
        elif not self.smtp_host:
            problems.append("SMTP_HOST must be set when EMAIL_BACKEND=smtp")
        if self.billing_self_serve_plans:
            problems.append("BILLING_SELF_SERVE_PLANS lets businesses take paid plans for free")
        keys = self.encryption_keys.get_secret_value()
        if not keys:
            problems.append("ENCRYPTION_KEYS must be set (Fernet key: see .env.example)")
        if self.webhook_allow_private_urls:
            problems.append("WEBHOOK_ALLOW_PRIVATE_URLS is for local development only")
        if self.record_calls_silently:
            problems.append(
                "RECORD_CALLS_SILENTLY is for local development only: real calls must say "
                "they are recorded"
            )
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE must be true outside local development")
        problems += self._address_problems() + self._account_problems()
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def _address_problems(self) -> list[str]:
        """Addresses that would only work on a developer's computer."""
        out = []
        for name, value, scheme in (
            ("PUBLIC_API_URL", self.public_api_url, "https://"),
            ("PUBLIC_VOICE_WS_URL", self.public_voice_ws_url, "wss://"),
            ("BROWSER_VOICE_WS_URL", self.browser_voice_ws_url, "wss://"),
            ("WEB_BASE_URL", self.web_base_url, "https://"),
        ):
            if not value.startswith(scheme) or _is_local(value):
                out.append(f"{name} must be a public {scheme} address")
        if _is_local(self.google_oauth_redirect_url):
            out.append("GOOGLE_OAUTH_REDIRECT_URL points at localhost")
        if any(o == "*" or _is_local(o) for o in self.cors_origin_list):
            out.append("CORS_ORIGINS must list the web app's own address, not * or localhost")
        return out

    def _account_problems(self) -> list[str]:
        """Passwords from the public example files, missing accounts, developer switches."""
        out = []
        urls = (self.database_url, self.migration_url)
        if any(p in u for u in urls for p in (":vkata_app@", ":vkata@")):
            out.append("DATABASE_URL uses the default password from the example file")
        if self.s3_secret_access_key.get_secret_value() == "vkata-minio-secret":
            out.append("S3_SECRET_ACCESS_KEY is the default password from the example file")
        if self.telephony_provider == "plivo" and not (
            self.plivo_auth_id and self.plivo_auth_token.get_secret_value()
        ):
            out.append("PLIVO_AUTH_ID and PLIVO_AUTH_TOKEN must be set")
        try:
            for key in filter(None, self.encryption_keys.get_secret_value().split(",")):
                Fernet(key.strip())
        except ValueError:
            out.append("ENCRYPTION_KEYS is not a valid Fernet key")
        if "vkata.local" in self.email_from:
            out.append("EMAIL_FROM must be an address of your own domain")
        if not self.platform_admin_set:
            out.append("PLATFORM_ADMIN_EMAILS must be set: without it nobody reviews businesses")
        out += self._half_set()
        if self.database_echo:
            out.append("DATABASE_ECHO writes customer data to the logs")
        if self.environment == "production":
            if self.razorpay_key_id.startswith("rzp_test_"):
                out.append("RAZORPAY_KEY_ID is a test key: customers would pay with fake money")
            if self.log_level == "DEBUG":
                out.append("LOG_LEVEL=DEBUG is for development only")
        return out

    def _half_set(self) -> list[str]:
        """Settings that only work together."""
        out = []
        razorpay = {
            "RAZORPAY_KEY_ID": self.razorpay_key_id,
            "RAZORPAY_KEY_SECRET": self.razorpay_key_secret.get_secret_value(),
            "RAZORPAY_WEBHOOK_SECRET": self.razorpay_webhook_secret.get_secret_value(),
        }
        login = {
            "SMTP_USER": self.smtp_user,
            "SMTP_PASSWORD": self.smtp_password.get_secret_value(),
        }
        for group in (razorpay, login):
            empty = [name for name, value in group.items() if not value]
            if empty and len(empty) < len(group):
                out.append(f"{' and '.join(empty)} must be set too, or none of {', '.join(group)}")
        if self.provider_max_concurrent > self.max_sessions_per_task:
            out.append(
                "PROVIDER_MAX_CONCURRENT is higher than MAX_SESSIONS_PER_TASK: people would be "
                "rung and hear nothing"
            )
        return out

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> ApiSettings:
    return ApiSettings()
