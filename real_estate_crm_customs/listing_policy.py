"""Portable website document policy, independent of internal inventory readiness.

Only the closed rule vocabulary below is supported; policy is data, never code.
The app JSON owns every business default. Pure reads/evaluation need no Frappe.
Publication must use normalize_policy to check permissioned Unit Type references.
"""

from copy import deepcopy
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata

from real_estate_crm_customs.delivery_policy import DELIVERY_LABELS, DeliveryError, delivery_month, delivery_state

DEFAULT_POLICY_PATH = Path(__file__).with_name("listing_policy.default.json")
BUILTIN_KEYS = frozenset({"unit_layout", "payment_sheet", "unit_photo", "building_design"})
STATUSES = frozenset(DELIVERY_LABELS.values())
POLICY_KEYS = frozenset({"precedence", "rtm_statuses", "pending_statuses", "documents"})
DOCUMENT_KEYS = frozenset({"key", "label", "trigger", "exclude_empty_land", "exclude_types", "severity"})
MAX_JSON_BYTES = 65536
MAX_DOCUMENTS = 50
MAX_EXCLUDED_TYPES = 100
MAX_TYPE_REFERENCES = 500
MAX_KEY_LENGTH = 60
MAX_LABEL_LENGTH = 100
# Structural/security identifiers cannot masquerade as extra evidence keys.
RESERVED_KEYS = frozenset({
    "name", "doctype", "docstatus", "parent", "parenttype", "parentfield", "idx",
    "owner", "creation", "modified", "modified_by", "file", "file_url", "document_key",
    "website_documents", "list_on_website", "owner_documents", "listing_agreement_file",
    "listing_agreement", "ownership_document_file", "owner_id_document_file", "owner_id",
    "ownership_proof", "ownership_contract", "title_deed", "contract_file", "contract_attachment",
    "constructor", "prototype", "frappe", "eval", "exec", "script", "javascript", "rules",
    "unit_number", "sku", "physical_unit_type", "unit_type", "unit_category", "inventory_type",
    "destination", "developer", "project", "master_compound", "owner_lead", "status",
    "closing_interest", "sold_interest", "listing_purpose", "listing_status", "listing_status_reason",
    "pricing_method", "sale_price_status", "rent_price_status", "evidence_verified_on", "evidence_verified_by",
    "delivery_date", "delivery_month", "delivery_status", "delivery_timing_status", "delivery_legacy_ready",
    "handover_confirmed", "handover_confirmed_on", "handover_confirmed_by", "is_empty_land", "reentry_hold",
    "paid", "remaining", "installments_status", "total_gross", "total_selling_price", "total_at_contract",
    "over_price", "over_type", "over_is_gross", "over_net", "over_gross", "down_payment", "property_tax",
    "commission", "total_price_net", "maintenance_included", "paid_maintenance", "remaining_maintenance",
    "total_maintenance", "sale_price_set", "maintenance", "price", "rental_monthly_rate", "rental_daily_rate",
    "listing_agreement_type", "listing_agreement_reference", "listing_agreement_signed_on",
    "listing_agreement_expires_on", "listing_commission_percent", "website_unlisted_reason",
    "active_buyer_interest_count", "total_buyer_interest_count", "scheduled_showings", "created_by",
})


class ListingPolicyError(ValueError):
    """Pure policy validation error; public publication uses Frappe ValidationError."""


def is_custom_key(key):
    """Whether a key is a safe identifier in the extra-evidence namespace."""
    return bool(isinstance(key, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,59}", key)
                and key not in BUILTIN_KEYS | RESERVED_KEYS)


def _invalid(message):
    raise ListingPolicyError("Listing document policy: " + message)


def _plain_text(value, maximum, label):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        _invalid(f"{label} must be non-empty text of at most {maximum} characters.")
    if any(unicodedata.category(char).startswith("C") or char in "<>{}`" for char in value):
        _invalid(f"{label} must be plain text without markup, templates or control characters.")
    return value.strip()


def _status_list(value, label):
    if not isinstance(value, list) or len(value) > len(STATUSES):
        _invalid(f"{label} must be an array of at most {len(STATUSES)} delivery statuses.")
    if any(not isinstance(item, str) or item not in STATUSES for item in value):
        _invalid(f"{label} contains an unsupported delivery status. Allowed: {', '.join(sorted(STATUSES))}.")
    if len(value) != len(set(value)):
        _invalid(f"{label} must not repeat a delivery status.")
    return list(value)


def _normalize(values):
    if isinstance(values, str):
        if len(values.encode("utf-8")) > MAX_JSON_BYTES:
            _invalid(f"JSON must not exceed {MAX_JSON_BYTES} bytes.")
        try:
            values = json.loads(values, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError) as exc:
            _invalid(f"provide valid JSON with no duplicate object keys ({exc}).")
    if not isinstance(values, dict) or values.keys() != POLICY_KEYS:
        _invalid("expected exactly precedence, rtm_statuses, pending_statuses and documents.")
    if not isinstance(values["precedence"], str) or values["precedence"] not in {"rtm", "pending", "both"}:
        _invalid("precedence must be rtm, pending or both.")
    result = {"precedence": values["precedence"],
              "rtm_statuses": _status_list(values["rtm_statuses"], "rtm_statuses"),
              "pending_statuses": _status_list(values["pending_statuses"], "pending_statuses"),
              "documents": []}
    documents = values["documents"]
    if not isinstance(documents, list) or not len(BUILTIN_KEYS) <= len(documents) <= MAX_DOCUMENTS:
        _invalid(f"documents must contain all four built-ins and at most {MAX_DOCUMENTS} rows; disable a built-in with trigger never.")
    keys, labels, references = set(), set(), set()
    for index, raw in enumerate(documents, 1):
        if not isinstance(raw, dict) or raw.keys() != DOCUMENT_KEYS:
            _invalid(f"document row {index} must have exactly {', '.join(sorted(DOCUMENT_KEYS))}.")
        key = raw["key"]
        if not isinstance(key, str) or (key not in BUILTIN_KEYS and not is_custom_key(key)):
            _invalid(f"document row {index} needs a safe lowercase slug key (maximum {MAX_KEY_LENGTH} characters), not a reserved field or executable expression.")
        if key in keys:
            _invalid(f"document key {key} is repeated; use one stable key per document.")
        keys.add(key)
        label = _plain_text(raw["label"], MAX_LABEL_LENGTH, f"Label for {key}")
        identity = unicodedata.normalize("NFKC", label).casefold()
        if identity in labels:
            _invalid(f"document label {label} is repeated; labels must be unique.")
        labels.add(identity)
        if not isinstance(raw["trigger"], str) or raw["trigger"] not in {"always", "outstanding", "rtm", "pending", "never"}:
            _invalid(f"trigger for {key} must be always, outstanding, rtm, pending or never; executable rules are not supported.")
        if not isinstance(raw["severity"], str) or raw["severity"] not in {"required", "warning"}:
            _invalid(f"severity for {key} must be required or warning.")
        if type(raw["exclude_empty_land"]) is not bool:
            _invalid(f"exclude_empty_land for {key} must be a JSON boolean.")
        excluded = raw["exclude_types"]
        if not isinstance(excluded, list) or len(excluded) > MAX_EXCLUDED_TYPES:
            _invalid(f"exclude_types for {key} must be an array of at most {MAX_EXCLUDED_TYPES} Unit Type names.")
        excluded = [_plain_text(name, 140, f"Excluded Unit Type for {key}") for name in excluded]
        if len(excluded) != len(set(excluded)):
            _invalid(f"exclude_types for {key} must not repeat a Unit Type.")
        references.update(excluded)
        if len(references) > MAX_TYPE_REFERENCES:
            _invalid(f"at most {MAX_TYPE_REFERENCES} distinct Unit Types may be referenced.")
        result["documents"].append({"key": key, "label": label, "trigger": raw["trigger"],
                                    "exclude_empty_land": raw["exclude_empty_land"],
                                    "exclude_types": excluded, "severity": raw["severity"]})
    if not BUILTIN_KEYS <= keys:
        _invalid("all four built-ins must remain: " + ", ".join(sorted(BUILTIN_KEYS - keys)) + "; disable them with trigger never.")
    if len(json.dumps(result, ensure_ascii=False).encode("utf-8")) > MAX_JSON_BYTES:
        _invalid(f"normalized JSON must not exceed {MAX_JSON_BYTES} bytes.")
    return result


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate object key {key}")
        result[key] = value
    return result


def _publication_error(message):
    try:
        import frappe
    except ImportError:
        raise ListingPolicyError(message) from None
    raise frappe.ValidationError(message)


def normalize_policy(input_json_or_dict):
    """Validate the exact wire schema and all permissioned exclusion references.

    Built-in keys are stable, but their labels, triggers, severity and exclusions
    are entirely editable. Invalid publication raises a helpful ValidationError.
    """
    try:
        result = _normalize(input_json_or_dict)
    except (ListingPolicyError, TypeError, UnicodeError, RecursionError) as exc:
        _publication_error(str(exc))
    names = {name for rule in result["documents"] for name in rule["exclude_types"]}
    if names:
        try:
            import frappe
            visible = set(frappe.get_list("Real Estate Unit Type", filters={"name": ["in", sorted(names)]},
                                          pluck="name", limit_page_length=0))
        except Exception:
            _publication_error("Listing document policy: excluded Unit Types could not be checked with your read permissions.")
        if names != visible:
            _publication_error("Listing document policy: an excluded Unit Type is missing or inaccessible. Choose readable Unit Types before publishing.")
    return result


@lru_cache(maxsize=1)
def _default_policy():
    return _normalize(DEFAULT_POLICY_PATH.read_text(encoding="utf-8"))


def get_policy(settings=None, *, strict=False):
    """Read a Settings document's Long Text listing_policy, or portable defaults.

    Empty new-site settings use the portable defaults. Publication callers use
    strict=True so a malformed policy cannot silently remove a manager's gate.
    Reads deliberately do not
    revalidate manager references with an agent's narrower master permissions.
    Only the default JSON is cached here; every caller receives a fresh copy.
    The Settings cached document owns published revision invalidation.
    """
    default = deepcopy(_default_policy())
    if settings is None:
        try:
            import frappe
            settings = frappe.get_cached_doc("Real Estate CRM Settings")
        except Exception:
            if strict:
                raise ListingPolicyError("Cannot read listing settings.") from None
            return default
    try:
        getter = getattr(settings, "get", None)
        raw = getter("listing_policy") if callable(getter) else getattr(settings, "listing_policy", None)
        if raw in (None, ""):
            return default
        return _normalize(raw)
    except (ListingPolicyError, TypeError, AttributeError, UnicodeError, RecursionError):
        if strict:
            raise ListingPolicyError("Invalid saved Listing Document Policy.") from None
        return default


def _positive(value):
    if isinstance(value, bool):
        return False
    try:
        number = Decimal(str(value))
        return number.is_finite() and number > 0
    except (InvalidOperation, TypeError, ValueError):
        return False


def applicable_documents(unit, policy, *, today, handover_mode, confirmed_empty):
    """Pure, non-mutating evaluation of normalized policy against actual facts.

    A valid expected date and site date are necessary for delivery triggers. A
    stale delivery label is never handover evidence. Legacy Ready is read only
    from delivery_legacy_ready, just as the shared delivery policy requires.
    """
    rtm = pending = False
    if handover_mode in ("Confirmed", "Calendar"):
        try:
            if delivery_month(unit.get("delivery_date")) and delivery_month(today):
                state = delivery_state(unit.get("delivery_date"), today,
                                       confirmed=unit.get("handover_confirmed") in (1, True, "1"),
                                       mode=handover_mode,
                                       legacy_ready=unit.get("delivery_legacy_ready") in (1, True, "1"))
                status = state["delivery_status"]
                rtm = status in policy["rtm_statuses"]
                pending = status in policy["pending_statuses"]
        except (DeliveryError, ValueError, TypeError, OverflowError):
            pass
    if rtm and pending:
        if policy["precedence"] == "rtm":
            pending = False
        elif policy["precedence"] == "pending":
            rtm = False
    outstanding = _positive(unit.get("remaining")) or unit.get("installments_status") == "Outstanding"
    triggers = {"always": True, "never": False, "rtm": rtm, "pending": pending, "outstanding": outstanding}
    result = []
    for rule in policy["documents"]:
        if not triggers[rule["trigger"]]:
            continue
        if rule["exclude_empty_land"] and confirmed_empty in (1, True, "1"):
            continue
        if unit.get("physical_unit_type") in rule["exclude_types"]:
            continue
        result.append(dict(deepcopy(rule), custom=rule["key"] not in BUILTIN_KEYS))
    return result
