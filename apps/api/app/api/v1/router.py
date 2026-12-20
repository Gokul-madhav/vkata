"""Versioned public API: every feature module router is mounted here."""

from fastapi import APIRouter

from app.api.v1 import system
from app.modules.agent_builder.router import router as agent_builder_router
from app.modules.agents.router import router as agents_router
from app.modules.analysis.router import router as analysis_router
from app.modules.analytics.router import router as analytics_router
from app.modules.appointments.router import router as calendar_router
from app.modules.assistant.router import router as assistant_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.billing.details import router as billing_details_router
from app.modules.billing.payments_router import router as payments_router
from app.modules.billing.router import router as billing_router
from app.modules.calls.router import router as calls_router
from app.modules.campaigns.live_router import router as campaign_live_router
from app.modules.campaigns.router import router as campaigns_router
from app.modules.compliance.router import router as compliance_router
from app.modules.contacts.imports_router import router as contact_imports_router
from app.modules.contacts.router import router as contacts_router
from app.modules.followups.router import router as followups_router
from app.modules.inbound.router import router as inbound_router
from app.modules.instant.router import router as instant_router
from app.modules.integrations.router import router as integrations_router
from app.modules.knowledge.router import router as knowledge_router
from app.modules.members.router import router as members_router
from app.modules.organizations.router import router as orgs_router
from app.modules.platform_admin.router import router as platform_admin_router
from app.modules.telephony.router import router as telephony_router

api_v1 = APIRouter(prefix="/api/v1")
api_v1.include_router(system.router)
api_v1.include_router(auth_router)
api_v1.include_router(orgs_router)
api_v1.include_router(members_router)
api_v1.include_router(audit_router)
api_v1.include_router(agents_router)
api_v1.include_router(agent_builder_router)
api_v1.include_router(knowledge_router)
api_v1.include_router(compliance_router)
api_v1.include_router(contact_imports_router)
api_v1.include_router(contacts_router)
api_v1.include_router(campaigns_router)
api_v1.include_router(campaign_live_router)
api_v1.include_router(calls_router)
api_v1.include_router(telephony_router)
api_v1.include_router(analysis_router)
api_v1.include_router(analytics_router)
api_v1.include_router(followups_router)
api_v1.include_router(calendar_router)
api_v1.include_router(billing_router)
api_v1.include_router(billing_details_router)
api_v1.include_router(integrations_router)
api_v1.include_router(instant_router)
api_v1.include_router(inbound_router)
api_v1.include_router(assistant_router)
api_v1.include_router(payments_router)
api_v1.include_router(platform_admin_router)
