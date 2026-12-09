from dataclasses import dataclass
from typing import Protocol
import uuid

import stripe

from app.core.config import Settings


@dataclass(frozen=True)
class PaymentAttemptResult:
    payment_intent_id: str
    status: str  # succeeded | requires_action | failed
    amount_cents: int
    currency: str
    failure_reason: str | None = None


@dataclass(frozen=True)
class PaymentVerificationResult:
    verified: bool
    payment_intent_id: str
    status: str
    amount_cents: int
    currency: str
    failure_reason: str | None = None


class PaymentGateway(Protocol):
    def create_and_confirm_payment(
        self,
        *,
        amount_cents: int,
        currency: str,
        payment_method: str,
        order_number: str,
        idempotency_key: str,
    ) -> PaymentAttemptResult:
        ...

    def verify_payment(
        self,
        *,
        payment_intent_id: str,
        expected_amount_cents: int,
        expected_currency: str,
    ) -> PaymentVerificationResult:
        ...

    def refund_payment(self, *, payment_intent_id: str, reason: str | None = None) -> bool:
        ...


class SimulatedStripeTestGateway:
    """Deterministic Stripe Test Mode simulator for local dev and automated tests.

    Recognizes standard Stripe test payment method tokens:
    - pm_card_visa / pm_card_mastercard -> succeeded
    - pm_card_chargeDeclined / pm_card_declined -> failed
    - pm_card_authenticationRequired -> requires_action
    """

    def __init__(self) -> None:
        self._intents: dict[str, PaymentAttemptResult] = {}

    def create_and_confirm_payment(
        self,
        *,
        amount_cents: int,
        currency: str,
        payment_method: str,
        order_number: str,
        idempotency_key: str,
    ) -> PaymentAttemptResult:
        pi_id = f"pi_sim_{uuid.uuid4().hex[:24]}"
        token = payment_method.strip()

        if token in {"pm_card_chargeDeclined", "pm_card_declined"}:
            result = PaymentAttemptResult(
                payment_intent_id=pi_id,
                status="failed",
                amount_cents=amount_cents,
                currency=currency.lower(),
                failure_reason="Your card was declined (Stripe Test Mode simulation).",
            )
        elif token == "pm_card_authenticationRequired":
            result = PaymentAttemptResult(
                payment_intent_id=pi_id,
                status="requires_action",
                amount_cents=amount_cents,
                currency=currency.lower(),
                failure_reason="3D Secure authentication required; autonomous confirmation failed.",
            )
        else:
            result = PaymentAttemptResult(
                payment_intent_id=pi_id,
                status="succeeded",
                amount_cents=amount_cents,
                currency=currency.lower(),
            )

        self._intents[pi_id] = result
        return result

    def verify_payment(
        self,
        *,
        payment_intent_id: str,
        expected_amount_cents: int,
        expected_currency: str,
    ) -> PaymentVerificationResult:
        intent = self._intents.get(payment_intent_id)
        if not intent:
            return PaymentVerificationResult(
                verified=False,
                payment_intent_id=payment_intent_id,
                status="not_found",
                amount_cents=0,
                currency=expected_currency.lower(),
                failure_reason="PaymentIntent not found.",
            )

        verified = (
            intent.status == "succeeded"
            and intent.amount_cents == expected_amount_cents
            and intent.currency == expected_currency.lower()
        )
        return PaymentVerificationResult(
            verified=verified,
            payment_intent_id=intent.payment_intent_id,
            status=intent.status,
            amount_cents=intent.amount_cents,
            currency=intent.currency,
            failure_reason=intent.failure_reason,
        )

    def refund_payment(self, *, payment_intent_id: str, reason: str | None = None) -> bool:
        return True


class StripeTestModeGateway:
    """Backend-owned Stripe Test Mode gateway using official Stripe SDK."""

    def __init__(self, secret_key: str) -> None:
        if not secret_key.startswith("sk_test_"):
            raise ValueError("Only Stripe Test Mode secret keys (sk_test_*) are permitted.")
        self._client = stripe.StripeClient(api_key=secret_key)

    def create_and_confirm_payment(
        self,
        *,
        amount_cents: int,
        currency: str,
        payment_method: str,
        order_number: str,
        idempotency_key: str,
    ) -> PaymentAttemptResult:
        try:
            intent = self._client.payment_intents.create(
                params={
                    "amount": amount_cents,
                    "currency": currency.lower(),
                    "payment_method": payment_method,
                    "confirm": True,
                    "automatic_payment_methods": {
                        "enabled": True,
                        "allow_redirects": "never",
                    },
                    "description": f"Velora Order {order_number}",
                    "metadata": {"order_number": order_number},
                },
                options={"idempotency_key": idempotency_key},
            )
            status_val = intent.status
            mapped = "succeeded" if status_val == "succeeded" else (
                "requires_action" if status_val == "requires_action" else "failed"
            )
            return PaymentAttemptResult(
                payment_intent_id=intent.id,
                status=mapped,
                amount_cents=int(intent.amount),
                currency=str(intent.currency).lower(),
                failure_reason=(
                    getattr(intent.last_payment_error, "message", None)
                    if getattr(intent, "last_payment_error", None)
                    else None
                ),
            )
        except stripe.CardError as exc:
            err = exc.error
            pi_obj = getattr(err, "payment_intent", None) if err else None
            pi_id = (
                pi_obj.get("id")
                if isinstance(pi_obj, dict)
                else getattr(pi_obj, "id", None)
            ) or f"pi_err_{uuid.uuid4().hex[:16]}"
            return PaymentAttemptResult(
                payment_intent_id=pi_id,
                status="failed",
                amount_cents=amount_cents,
                currency=currency.lower(),
                failure_reason=exc.user_message or str(exc),
            )
        except stripe.StripeError as exc:
            return PaymentAttemptResult(
                payment_intent_id=f"pi_err_{uuid.uuid4().hex[:16]}",
                status="failed",
                amount_cents=amount_cents,
                currency=currency.lower(),
                failure_reason=str(exc),
            )

    def verify_payment(
        self,
        *,
        payment_intent_id: str,
        expected_amount_cents: int,
        expected_currency: str,
    ) -> PaymentVerificationResult:
        try:
            intent = self._client.payment_intents.retrieve(payment_intent_id)
            amount_received = int(getattr(intent, "amount_received", 0) or intent.amount)
            verified = (
                intent.status == "succeeded"
                and amount_received == expected_amount_cents
                and str(intent.currency).lower() == expected_currency.lower()
            )
            return PaymentVerificationResult(
                verified=verified,
                payment_intent_id=intent.id,
                status=str(intent.status),
                amount_cents=amount_received,
                currency=str(intent.currency).lower(),
            )
        except stripe.StripeError as exc:
            return PaymentVerificationResult(
                verified=False,
                payment_intent_id=payment_intent_id,
                status="error",
                amount_cents=0,
                currency=expected_currency.lower(),
                failure_reason=str(exc),
            )

    def refund_payment(self, *, payment_intent_id: str, reason: str | None = None) -> bool:
        try:
            self._client.refunds.create(params={"payment_intent": payment_intent_id})
            return True
        except stripe.StripeError:
            return False


_SIMULATED_GATEWAY = SimulatedStripeTestGateway()


def build_payment_gateway(settings: Settings) -> PaymentGateway:
    mode = settings.PAYMENT_MODE.lower().strip()
    key = settings.STRIPE_SECRET_KEY.strip()
    use_real_stripe = (
        mode == "stripe"
        or (
            mode == "auto"
            and key.startswith("sk_test_")
            and key != "sk_test_placeholder"
            and len(key) >= 24
        )
    )
    if use_real_stripe:
        return StripeTestModeGateway(key)
    return _SIMULATED_GATEWAY
