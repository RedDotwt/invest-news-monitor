"""Registration and authentication."""
import logging
import re

from ..config import Settings
from ..models import User
from ..repositories import UserRepository
from ..security import hash_password, verify_password
from .errors import ValidationFailed
from .plans import PlanService

logger = logging.getLogger(__name__)
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthService:
    def __init__(self, users: UserRepository, plans: PlanService) -> None:
        self.users = users
        self.plans = plans

    def register(self, email: str, password: str, full_name: str) -> User:
        email = email.strip().lower()
        if not _EMAIL_RE.match(email):
            raise ValidationFailed("Enter a valid email address.")
        if len(password) < 8:
            raise ValidationFailed("Use a password with at least 8 characters.")
        if self.users.get_by_email(email):
            raise ValidationFailed("An account with this email already exists.")
        user = User(email=email, password_hash=hash_password(password), full_name=full_name.strip()[:120],
                    plan_id=self.plans.default_plan().id)
        self.users.add(user)
        self.users.commit()
        logger.info("New user registered: %s", email)
        return user

    def authenticate(self, email: str, password: str) -> User | None:
        user = self.users.get_by_email(email.strip())
        if user and verify_password(password, user.password_hash):
            return user
        logger.warning("Failed login attempt for %s", email.strip())
        return None

    def ensure_admin(self, settings: Settings) -> None:
        if self.users.get_by_email(settings.admin_email):
            return
        premium = next((p for p in self.plans.list_plans() if p.code == "premium"), self.plans.default_plan())
        admin = User(email=settings.admin_email.lower(), password_hash=hash_password(settings.admin_password),
                     full_name="Administrator", is_admin=True, plan_id=premium.id)
        self.users.add(admin)
        self.users.commit()
        logger.info("Administrator account created: %s", settings.admin_email)
