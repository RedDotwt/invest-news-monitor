"""Subscription plans (simulated billing - no payment is processed)."""
import logging

from ..events import EntityChanged, EventBus
from ..models import SubscriptionPlan, User
from ..repositories import PlanRepository, UserRepository
from .errors import NotFound

logger = logging.getLogger(__name__)

DEFAULT_PLAN_CODE = "free"

DEFAULT_PLANS = [
    dict(code="free", name="Free", price_eur=0.0, history_days=7, all_impacts=False, can_export=False,
         has_alerts=False, description="This week's calendar, medium and high impact events."),
    dict(code="pro", name="Pro", price_eur=9.99, history_days=90, all_impacts=True, can_export=True,
         has_alerts=False, description="90 days of history, all impact levels and CSV export."),
    dict(code="premium", name="Premium", price_eur=24.99, history_days=365, all_impacts=True,
         can_export=True, has_alerts=True, description="One year of history, CSV export and result alerts."),
]


class PlanService:
    def __init__(self, plans: PlanRepository, users: UserRepository, bus: EventBus) -> None:
        self.plans = plans
        self.users = users
        self.bus = bus

    def list_plans(self) -> list[SubscriptionPlan]:
        return list(self.plans.all_active())

    def default_plan(self) -> SubscriptionPlan:
        plan = self.plans.get_by_code(DEFAULT_PLAN_CODE)
        if plan is None:  # administrator deleted it: fall back to the cheapest active plan
            active = self.plans.all_active()
            if not active:
                raise NotFound("No subscription plans exist.")
            plan = active[0]
        return plan

    def subscribe(self, user: User, plan_code: str) -> SubscriptionPlan:
        plan = self.plans.get_by_code(plan_code)
        if plan is None:
            raise NotFound(f"Plan '{plan_code}' does not exist.")
        user.plan_id = plan.id
        user.plan = plan
        self.users.commit()
        logger.info("User %s switched to plan %s", user.email, plan.code)
        self.bus.publish(EntityChanged("user_plan", user.id, f"subscribed to {plan.code}"))
        return plan

    def seed_defaults(self) -> None:
        if self.plans.count() == 0 and self.plans.count(only_deleted=True) == 0:
            for data in DEFAULT_PLANS:
                self.plans.add(SubscriptionPlan(**data))
            self.plans.commit()
