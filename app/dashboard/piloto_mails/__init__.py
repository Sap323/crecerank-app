"""Mails del piloto automático (onboarding + seguimiento). Independiente del digest."""

from app.dashboard.piloto_mails.models import PilotoActionBatch, PilotoMailSend  # noqa: F401

MAIL1_KEY = "mail1_ready"
MAIL_KEY_AUDIT = "auditoria"
MAIL_KEY_CRED = "credibilidad"
MAIL_KEY_MENTION = "mencion"
TEMPLATE_MAIL1 = "piloto_onboarding_ready"
TEMPLATE_AUDIT = "piloto_audit_mail"
TEMPLATE_CRED = "piloto_credibility_test"
TEMPLATE_MENTION = "piloto_mention_mail"
PILOTO_TEMPLATES = frozenset({TEMPLATE_MAIL1, TEMPLATE_AUDIT, TEMPLATE_CRED, TEMPLATE_MENTION})
PILOTO_MAIL_KEYS = frozenset({MAIL1_KEY, MAIL_KEY_AUDIT, MAIL_KEY_CRED, MAIL_KEY_MENTION})
