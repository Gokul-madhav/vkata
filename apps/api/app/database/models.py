"""Import every model so Base.metadata is complete (Alembic, tests)."""

from app.common.idempotency import IdempotencyKey
from app.modules.agents.models import Agent, AgentVersion
from app.modules.analysis.models import AnalysisCorrection, AnalysisQueue, CallAnalysis
from app.modules.appointments.models import Appointment, BookingLink
from app.modules.audit.models import AuditLog
from app.modules.auth.models import RefreshToken, User
from app.modules.billing.models import Plan, Subscription, UsageDaily
from app.modules.calls.models import Call, CallEvent, CallWebhookEvent, Recording, TestNumber
from app.modules.campaigns.models import CallSlot, Campaign, CampaignContact, DispatchRegistry
from app.modules.compliance.models import OrgComplianceProfile, PhoneNumber
from app.modules.contacts.models import (
    ConsentRecord,
    Contact,
    ContactImport,
    ContactTag,
    Suppression,
)
from app.modules.conversations.models import (
    FollowUpTask,
    TranscriptSegment,
    TurnMetric,
    UsageRecord,
)
from app.modules.inbound.models import InboundRoute
from app.modules.instant.models import InstantLead, InstantRoute, InstantSetup
from app.modules.integrations.models import (
    DeliveryQueue,
    Integration,
    OutboundDelivery,
    WebhookEndpoint,
)
from app.modules.knowledge.models import KnowledgeChunk, KnowledgeDocument
from app.modules.members.models import Invitation, OrganizationMember
from app.modules.organizations.models import Organization
from app.modules.platform_admin.models import PlatformSetting

__all__ = [
    "Agent",
    "AgentVersion",
    "AnalysisCorrection",
    "AnalysisQueue",
    "Appointment",
    "AuditLog",
    "BookingLink",
    "Call",
    "CallAnalysis",
    "CallEvent",
    "CallSlot",
    "CallWebhookEvent",
    "Campaign",
    "CampaignContact",
    "ConsentRecord",
    "Contact",
    "ContactImport",
    "ContactTag",
    "DeliveryQueue",
    "DispatchRegistry",
    "FollowUpTask",
    "IdempotencyKey",
    "InboundRoute",
    "InstantLead",
    "InstantRoute",
    "InstantSetup",
    "Integration",
    "Invitation",
    "KnowledgeChunk",
    "KnowledgeDocument",
    "OrgComplianceProfile",
    "Organization",
    "OrganizationMember",
    "OutboundDelivery",
    "PhoneNumber",
    "Plan",
    "PlatformSetting",
    "Recording",
    "RefreshToken",
    "Subscription",
    "Suppression",
    "TestNumber",
    "TranscriptSegment",
    "TurnMetric",
    "UsageDaily",
    "UsageRecord",
    "User",
    "WebhookEndpoint",
]
