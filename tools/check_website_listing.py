"""Use the bench interpreter from sites/ against a disposable *.localhost site.

Requires fresh app defaults. Exercises the v16 dispatcher, actual Unit controller,
private File storage and manager policy. Rolls back and removes fixture files.
"""

from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import sys
from uuid import uuid4

import frappe
from frappe.handler import execute_cmd
from frappe.utils import add_days, nowdate
from frappe.utils.file_manager import save_file
from PIL import Image
from pypdf import PdfWriter
from werkzeug.wrappers import Request

from real_estate_crm_customs import form_policy, website_listing
from real_estate_crm_customs.inventory_readiness import UNIT, inventory_readiness


def post(method, **params):
    frappe.local.form_dict = frappe._dict(params)
    frappe.local.request = Request.from_values(method="POST")
    return execute_cmd(method if method.startswith("frappe.") else "real_estate_crm_customs." + method)


def check(title, condition, *context):
    if not condition:
        raise AssertionError((title, *context))
    print("PASS", title, flush=True)


def reject(title, op, text="", error=frappe.ValidationError):
    frappe.db.savepoint("rejected")
    try:
        op()
    except error as exc:
        check(title, text in str(exc), str(exc))
    else:
        raise AssertionError("Unexpectedly accepted: " + title)
    finally:
        frappe.db.rollback(save_point="rejected")
        frappe.clear_messages()


def run(site):
    if not __debug__ or not site.endswith(".localhost") or Path(site).name != site:
        raise RuntimeError("Use a disposable local bench with assertions enabled.")
    frappe.init(site=site, sites_path=str(Path.cwd()))
    frappe.connect()
    frappe.set_user("Administrator")
    tag = uuid4().hex[:7]
    files = []

    def private(photo=False):
        label = tag + uuid4().hex
        stream = BytesIO()
        if photo:
            Image.new("RGB", (16, 16), "#" + label[-6:]).save(stream, format="PNG")
        else:
            pdf = PdfWriter()
            pdf.add_blank_page(width=144, height=144)
            pdf.add_metadata({"/Title": label})
            pdf.write(stream)
        filename = label + (".png" if photo else ".pdf")
        # Frappe can add a content suffix during insert, leaving the original
        # write behind on rollback. Track just the newly generated fixture paths.
        original = Path(frappe.get_site_path("private", "files", filename)).resolve()
        assert not original.exists()
        files.append(original)
        file = save_file(filename, stream.getvalue(), None, None, is_private=1)
        actual = Path(file.get_full_path()).resolve()
        assert actual.parent == original.parent and actual.name.startswith(label)
        files.append(actual)
        return file.file_url

    def preview(**values):
        data = post("website_listing.preview_listing", values=json.dumps(values))
        assert "/private/" not in json.dumps(data)
        return data

    def batch(*names):
        data = post("website_listing.list_readiness", names=json.dumps(names))
        assert "/private/" not in json.dumps(data)
        return data

    def publish(cfg, policy):
        return post("form_policy.save_configuration", rules=json.dumps(cfg["rules"]),
                    expected_revision=cfg["revision"], listing_policy=json.dumps(policy))

    try:
        cfg = post("form_policy.get_configuration")
        runtime = post("website_listing.get_listing_policy")
        check("same published revision", runtime["revision"] == cfg["revision"])
        reject("preview cannot replace protected fields", lambda: preview(listing_status="Listed"))
        reject("preview rejects query objects", lambda: preview(physical_unit_type={"name": ["like", "%"]}))
        reject("batch max 100", lambda: batch(*(["a"] * 101)))
        frappe.db.set_single_value("FCRM Settings", "currency", "EGP")
        dst = frappe.get_doc(dict(doctype="Real Estate Destination", destination_name="QA-" + tag,
                                  destination_code=tag.upper(), country="Egypt")).insert()
        future = str(add_days(nowdate(), 400))[:7]
        inputs = dict(physical_unit_type="Residential Land", unit_category="Land / Plots", is_empty_land=1,
                      delivery_date=future, installments_status="None")
        base = dict(inputs, doctype=UNIT, inventory_type="Primary", unit_number=tag + "-P", destination=dst.name,
                    paid=20000, over_price=10000, over_type="Gross", area_uom="Sq M", land_area=500)
        check("no false payment or layout for empty land", preview(**inputs)["missing"] == ["Building Design"])
        check("layout applies to ordinary Units", "Layout (Floor Plan)" in preview(delivery_date=future)["missing"])
        check("positive balance requires sheet", "Payment Sheet" in preview(**inputs, remaining=1)["missing"])
        check("explicit outstanding without amount", "Payment Sheet" in preview(**dict(inputs, installments_status="Outstanding"))["missing"])
        check("delivered replaces design with pictures", preview(**inputs, handover_confirmed=1)["missing"] == ["Unit Pictures"])
        draft = frappe.get_doc(dict(base, unit_number=tag + "-D", paid=None, over_price=None,
                                    website_unlisted_reason="forged")).insert()
        check("unpriced draft allowed and fake reason ignored", not draft.list_on_website and not draft.website_unlisted_reason)
        reject("opt-in rejects missing proof on insert", lambda: post("frappe.client.insert",
               doc=dict(base, list_on_website=1)), "Building Design")
        design = private()
        check("preview validates staged private File", not preview(**inputs, building_design=design)["missing"])
        row = post("frappe.client.insert", doc=dict(base, list_on_website=1, building_design=design))
        unit = frappe.get_doc(UNIT, row["name"])
        check("publish and bind staged File atomically", unit.list_on_website and
              frappe.db.get_value("File", {"file_url": design}, "attached_to_name") == unit.name)
        rows = batch(unit.name, draft.name, "no-such-unit")
        check("live batched listed vs draft, unknown omitted", set(rows) == {unit.name, draft.name}
              and rows[unit.name]["listed"] and not rows[draft.name]["ready"], rows)
        check("another Unit cannot borrow an existing File", preview(name=draft.name, building_design=design)["missing"] == ["Building Design"])
        draft.building_design = design
        reject("reject cross-unit reuse on save", draft.save, "private")
        unit.remaining = 999
        unit.installments_status = "Outstanding"
        unit.save()
        check("balance correction pauses without blocking save", not unit.list_on_website and "Payment Sheet" in unit.website_unlisted_reason)
        check("missing website docs do not block inventory", inventory_readiness(unit)["ready"])
        unit.payment_sheet = private()
        unit.save()
        check("fixing a gap never auto-publishes", not unit.list_on_website and batch(unit.name)[unit.name]["ready"])
        unit.list_on_website = 1
        unit.save()
        check("explicit relist clears pause", unit.list_on_website and not unit.website_unlisted_reason)
        unit.handover_confirmed = 1
        unit.save()
        check("actual handover pauses pending pictures", not unit.list_on_website and "Unit Pictures" in unit.website_unlisted_reason)
        unit.unit_photo = private(photo=True)
        photo_path = files[-1]
        unit.list_on_website = 1
        unit.save()
        check("real photo accepted", batch(unit.name)[unit.name]["listed"])
        policy = deepcopy(cfg["listing_policy"])
        policy["documents"].append(dict(key="energy_certificate", label="Energy certificate", severity="warning",
                                         trigger="always", exclude_empty_land=False, exclude_types=[]))
        warned = publish(cfg, policy)
        check("new policy invalidates cached revision", warned["revision"] == post("website_listing.get_listing_policy")["revision"] != cfg["revision"])
        summary = batch(unit.name)[unit.name]
        check("custom warning does not block", summary["listed"] and summary["warnings"] == ["Energy certificate"], summary)
        policy["documents"][-1]["severity"] = "required"
        required = publish(warned, policy)
        check("pending worker cannot expose stale opt-in", not batch(unit.name)[unit.name]["listed"])
        check("recheck pauses exactly once", website_listing.recheck_listed(names=[unit.name]) == 1
              and website_listing.recheck_listed(names=[unit.name]) == 0)
        unit.reload()
        check("pause reason persisted", not unit.list_on_website and "Energy certificate" in unit.website_unlisted_reason)
        certificate = private()
        certificate_path = files[-1]
        extra = [{"document_key": "energy_certificate", "file": certificate}]
        check("custom staged preview", not preview(name=unit.name, website_documents=extra)["missing"])
        unit.set("website_documents", extra)
        unit.list_on_website = 1
        unit.save()
        unit.reload()
        check("custom document bound to parent and key", frappe.db.get_value("File", {"file_url": certificate},
              "attached_to_field") == "website_documents.energy_certificate" and batch(unit.name)[unit.name]["listed"])
        certificate_bytes = certificate_path.read_bytes()
        certificate_path.write_bytes(b"corrupt custom evidence")
        check("corrupt custom bytes fail preview and batch", "Energy certificate" in preview(name=unit.name)["missing"]
              and not batch(unit.name)[unit.name]["listed"])
        unit.save()
        unit.reload()
        check("unchanged corrupt custom evidence pauses without stranding save", not unit.list_on_website
              and "Energy certificate" in unit.website_unlisted_reason)
        unit.save()
        reject("corrupt saved custom evidence cannot relist", lambda: post("frappe.client.set_value",
               doctype=UNIT, name=unit.name, fieldname="list_on_website", value=1), "Cannot list")
        certificate_path.write_bytes(certificate_bytes)
        unit.reload()
        unit.list_on_website = 1
        unit.save()
        check("repaired custom evidence permits explicit relist", batch(unit.name)[unit.name]["listed"])
        restored = post("form_policy.restore_configuration", expected_revision=required["revision"])
        check("manager rollback restores severity", restored["listing_policy"] == warned["listing_policy"])
        photo_path.unlink(missing_ok=True)
        check("lost physical object fails live read", not batch(unit.name)[unit.name]["listed"])
        check("daily repair pauses missing file", website_listing.recheck_listed() == 1)
        unit.reload()
        unit.save()
        check("unchanged missing File never strands internal save", not unit.list_on_website)
        owner = frappe.get_doc(dict(doctype="CRM Lead", first_name=tag + "Owner", mobile_no="+201099998877",
                                    party_type="Owner", owner_intent="Sell", interest_status="Interested", status="New")).insert()
        intake = {k: v for k, v in base.items() if k not in ("doctype", "inventory_type", "unit_category")}
        intake.update(unit_number=tag + "-O", building_design=private(), list_on_website=1)
        reject("Owner intake cannot bypass evidence approval", lambda: post("owner_workflow.create_owner_unit",
               lead=owner.name, unit_data=intake, client_request_id=tag + "blocked"), "owner listing")
        intake.update(list_on_website=0, listing_purpose="For Sale or Rent", rental_monthly_rate=3000,
                      website_documents=[{"document_key": "energy_certificate", "file": private()}])
        saved = post("owner_workflow.create_owner_unit", lead=owner.name, unit_data=intake, client_request_id=tag + "ok")
        check("Owner intake stores private documents without publishing", not batch(saved["unit"])[saved["unit"]]["listed"])
        retry = post("owner_workflow.create_owner_unit", lead=owner.name, unit_data=intake, client_request_id=tag + "ok")
        check("Owner retry returns same Unit", retry.get("idempotent") and retry["unit"] == saved["unit"])
        docs = next(row for row in saved["context"]["units"] if row["name"] == saved["unit"])["current_action"]
        proof = [{"document_type": kind, "received_on": nowdate(), "document_status": "Verified", "file": private()}
                 for kind in ("Ownership Contract", "Owner National ID / Passport")]
        post("owner_workflow.submit_owner_action", lead=owner.name, payload={
            "action_name": docs["name"], "owner_documents": proof, "listing_agreement_type": "Exclusive",
            "listing_agreement_signed_on": nowdate(), "listing_agreement_expires_on": add_days(nowdate(), 365),
            "listing_agreement_file": private(), "mark_listed": True, "verify_evidence": True,
        })
        owned = frappe.get_doc(UNIT, saved["unit"])
        owned.list_on_website = 1
        owned.save()
        owned.reload()
        check("verified Owner may opt in with unchanged evidence", batch(owned.name)[owned.name]["listed"])
        owned.owner_documents[0].document_status = "Rejected"
        reject("direct changes to Owner evidence still blocked", owned.save, "Owner Documents", frappe.PermissionError)
        owned.reload()
        legal_urls = [row.file for row in owned.owner_documents] + [owned.listing_agreement_file]
        for index, url in enumerate(legal_urls):
            file = frappe.get_doc("File", {"file_url": url})
            path = Path(file.get_full_path()).resolve()
            check("legal fixture path is tracked", path in files)
            content = path.read_bytes()
            try:
                path.unlink()
                check("missing legal object fails preview and batch " + str(index),
                      not preview(name=owned.name)["ready"] and not batch(owned.name)[owned.name]["listed"])
                check("missing legal object recheck pauses once " + str(index),
                      website_listing.recheck_listed(names=[owned.name]) == 1
                      and website_listing.recheck_listed(names=[owned.name]) == 0)
                owned.reload()
                owned.save()
                check("missing legal bytes permit internal save " + str(index), not owned.list_on_website)
                reject("missing legal bytes reject relist " + str(index), lambda: post("frappe.client.set_value",
                       doctype=UNIT, name=owned.name, fieldname="list_on_website", value=1), "Cannot list")
            finally:
                path.write_bytes(content)
            owned.reload()
            owned.list_on_website = 1
            owned.save()
            check("restored legal object permits explicit relist " + str(index), batch(owned.name)[owned.name]["listed"])
        email = f"{tag}-website@example.test"
        agent = frappe.get_doc(dict(doctype="User", email=email, first_name=tag, enabled=1,
                                    send_welcome_email=0, user_type="System User")).insert()
        agent.add_roles("Sales User")
        unbound = private()
        frappe.set_user(email)
        check("Sales User reads policy, not another actor's staged file", preview(**inputs, building_design=unbound)["missing"] == ["Building Design"])
        check("Sales User gets authorized readiness rows", draft.name in batch(draft.name))
        reject("Sales User may not publish rules", lambda: publish(restored, policy), error=frappe.PermissionError)
        frappe.set_user("Guest")
        reject("Guest may not obtain private checklist", lambda: website_listing.list_readiness([draft.name]), error=frappe.PermissionError)
    finally:
        frappe.db.rollback()
        frappe.clear_document_cache(form_policy.SETTINGS, form_policy.SETTINGS)
        frappe.destroy()
        for file in files:
            file.unlink(missing_ok=True)


if __name__ == "__main__":
    run(sys.argv[1])
