"""Writes that move money, reach a real person or change the public profile: a table, previewed unless --confirm."""
import json
import sys
import uuid

from .base import CliError, done, kv
from .session import call

GATED = {  # name -> (method, path, help, body builder(args) or None for multipart/--data, positional args)
    "bump-use": ("POST", "/api/v3/visibility/bumps", "use package bumps on listings (spends package balance)", lambda a: {"bumps": [{"id": str(uuid.uuid4()), "type": a.type, "item_id": i, "duration_days": a.days} for i in a.ids]}, ["ids*"]),
    "bump-schedule": ("POST", "/api/v3/visibility/bumps/schedule", "schedule a bump (Pro)", lambda a: [{"id": str(uuid.uuid4()), "item_id": a.id, "start_date": a.start, "end_date": a.end, "bump_type": a.type}], ["id"]),
    "bump-schedule-cancel": ("PUT", "/api/v3/visibility/bumps/schedule/{id}/cancel", "cancel a scheduled bump", lambda a: {}, ["id"]),
    "bump-buy": ("POST", "/api/v3/visibility/bump/purchase", "BUY a bump for a listing (charges money)", lambda a: {"id": str(uuid.uuid4()), "charged_with": a.charged_with, "detail": [{"item_id": a.id, "bump_id": a.bump_id, "apply_loyalty": False}]}, ["id", "bump_id"]),
    "charge-cancel": ("PUT", "/api/v3/payments/charges/{id}/cancel/by_buyer", "cancel a pending charge", lambda a: {}, ["id"]),
    "payout": ("POST", "/api/v3/payments/pay_user_bank_account_from_user_wallet", "move wallet money to my bank account (body via --data)", None, []),
    "billing-info-set": ("PUT", "/api/v3/payments/billing-info", "set invoicing data (body via --data)", None, []),
    "buyer-phone": ("PUT", "/api/v3/conversations/{id}/buyer-phone-number", "store the buyer's phone on a conversation", lambda a: {"phone_number": a.phone}, ["id", "phone"]),
    "delivery-received": ("POST", "/api/v3/delivery/transaction/{id}/shipping/delivery/manual_by_buyer", "buyer side: confirm the parcel arrived", lambda a: None, ["id"]),
    "expire-claim-period": ("PATCH", "/api/v3/delivery/transactions/{id}/claim_period/by_buyer", "buyer side: end the claim period", lambda a: None, ["id"]),
    "delivery-local-cancel": ("POST", "/api/v3/delivery/local-transaction/{id}/cancel", "reject a local (hand-to-hand) transaction", lambda a: {"status": "rejected"}, ["id"]),
    "kyc-ack": ("PATCH", "/api/v3/delivery/user_preferences/kyc/status/ack", "acknowledge the KYC status notice", lambda a: None, []),
    "consents-set": ("POST", "/api/v3/user-consents", "set privacy consents (body via --data)", None, []),
    "email-change": ("POST", "/api/v3/users/me/email/change", "request an e-mail change", lambda a: {}, []),
    "stripe-attach": ("PUT", "/api/v3/payments/c2b/stripe/payment_methods/{id}/attach", "attach a Stripe payment method (card)", lambda a: {}, ["id"]),
    "stripe-default": ("PUT", "/api/v3/payments/c2b/stripe/payment_methods/{id}/default", "make a Stripe card the default", lambda a: {}, ["id"]),
    "stripe-detach": ("POST", "/api/v3/payments/c2b/stripe/payment_methods/{id}/detach", "detach (remove) a Stripe card", lambda a: {}, ["id"]),
    "bizum-phone-add": ("POST", "/api/v3/payments/bizum-phones", "add a Bizum phone number", lambda a: {"phone_number": a.phone}, ["phone"]),
    "bizum-phone-change": ("PUT", "/api/v3/payments/bizum-phones", "change the Bizum phone number", lambda a: {"phone_number": a.phone}, ["phone"]),
    "bizum-phone-delete": ("DELETE", "/api/v3/payments/bizum-phones", "remove the Bizum phone number", lambda a: None, []),
    "billing-info-delete": ("DELETE", "/api/v3/payments/billing-info/{id}", "delete invoicing data", None, ["id"]),
    "payment-intent": ("POST", "/api/v3/payments/c2b/stripe/payment_intents/{id}", "start paying an order (ID = payment method type segment; body {order_id})", lambda a: {"order_id": a.order}, ["id"]),
    "payment-intent-confirm": ("POST", "/api/v3/payments/c2b/stripe/payment_intents/{id}/confirm", "CONFIRM a payment (charges money)", lambda a: {"order_id": a.order, "payment_method_id": a.method}, ["id"]),
    "pack-order": ("POST", "/api/v3/payments/c2b/pack-order/create", "order a pack (body via --data)", None, []),
    "bump-pro-items": ("POST", "/api/v3/protool/purchaseItems", "Pro: bump items in bulk (body via --data)", None, []),
    "autorenew-cancel": ("PUT", "/api/v3/protool/autorenew/update", "stop auto-renew of a listing", lambda a: [{"item_id": a.id, "autorenew": False}], ["id"]),
    "subscription-cancel": ("PUT", "/api/v3/payments/c2b/stripe/subscription/cancel/{id}", "cancel a Pro subscription", lambda a: None, ["id"]),
    "subscription-continue": ("PUT", "/api/v3/payments/c2b/stripe/subscription/unsubscription/cancel/{id}", "undo a pending subscription cancellation", lambda a: None, ["id"]),
    "subscription-edit": ("PUT", "/api/v3/payments/c2b/stripe/subscription/{id}", "change the plan of a subscription", lambda a: {"plan_id": a.plan}, ["id", "plan"]),
    "subscription-retry": ("PUT", "/api/v3/payments/c2b/stripe/subscription/payment_attempt/{id}", "retry a failed subscription payment (ID = attempt UUID)", lambda a: {"invoice_id": a.invoice, "payment_method_id": a.method}, ["id"]),
    "profile-set": ("POST", "/api/v3/users/me/", "edit my profile fields (--field KEY=VALUE, e.g. first_name last_name birth_date gender; public profile)", lambda a: kv(a.field), []),
    "profile-location": ("PUT", "/api/v3/users/me/location", "set my location (public approximate area)", lambda a: {"latitude": a.lat, "longitude": a.lon}, []),
    "email-set": ("POST", "/api/v3/users/me/email", "set the account e-mail", lambda a: {"email_address": a.email}, []),
    "password-change": ("POST", "/api/v3/users/me/password", "change the password (credential change; never run by an agent)", lambda a: stdin_passwords(), []),
    "account-delete": ("POST", "/api/v3/users/me/unsubscribe/", "DELETE THE ACCOUNT", lambda a: {"reason_id": a.reason, "other_reason": a.other}, []),
    "pro-info": ("POST", "/api/v3/protool/extraInfo", "Pro profile info (body via --data)", None, []),
    "store-location": ("POST", "/api/v3/users/me/bumped-profile/store-location", "Pro store location (body via --data)", None, []),
    "call-hide": ("PUT", "/api/v3/protool/calls/{id}/hide", "hide a Pro call lead", lambda a: {}, ["id"]),
    "call-unhide": ("PUT", "/api/v3/protool/calls/{id}/unhide", "unhide a Pro call lead", lambda a: {}, ["id"]),
}


def stdin_passwords():
    """Old and new password, one per line on stdin: secrets never travel in process arguments."""
    lines = [l.rstrip("\r\n") for l in sys.stdin.readlines()[:2]]
    if len(lines) < 2 or not all(lines): raise CliError("password-change reads two lines from stdin: the current password, then the new one", 2)
    return {"old_password": lines[0], "new_password": lines[1]}


def gated_write(s, args):
    method, path, _, body, _ = GATED[args.cmd]
    try: data = body(args) if body else (json.loads(args.data) if args.data else None)
    except ValueError: raise CliError("--data is not valid JSON", 2) from None
    call(s, method, path.format(id=getattr(args, "id", "")), json=data)
    done(f"{args.cmd}: ok")
