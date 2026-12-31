"""Owner popup result and reschedule regressions, without a bench."""
import ast
import datetime as dt
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from test_owner_listing_workflow import WORKFLOW, Row, FakeValidationError


class Document(Row):
    def save(self, **_kwargs):
        self.modified = "saved"
        return self

    def insert(self, **_kwargs):
        return self

    def append(self, field, row):
        self.setdefault(field, []).append(row)

    def as_dict(self):
        return dict(self)


def workflow_namespace():
    names = {
        "_complete_owner_action", "_complete_action_record", "submit_owner_action",
        "reschedule_owner_action", "_create_owner_action", "_create_event",
        "_assert_action_definition", "_is_owner_action", "_serialize_action",
        "_parse_object", "_apply_call_result", "_as_int", "_next_action_payload", "_create_successor",
    }
    constants = {"OWNER_ACTION_OPEN_STATUSES", "OWNER_ACTION_TERMINAL_STATUSES", "OWNER_CONTACT_RESULTS", "OWNER_QUALIFICATIONS"}
    nodes = []
    for node in ast.parse(WORKFLOW.read_text()).body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            node.decorator_list = []
            nodes.append(node)
        elif isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id in constants for target in node.targets):
            nodes.append(node)
    clock = dt.datetime(2026, 12, 31, 12)
    lead = Document(name="OWNER", interest_status="Interested", party_type="Owner")
    actions, events = {}, {}
    api = SimpleNamespace(_add_lead_comment=Mock(), _save_workflow_doc=Mock())

    def throw(message, exc=None):
        raise (exc or FakeValidationError)(message)

    def new_doc(data):
        records = events if data["doctype"] == "Event" else actions
        prefix = "EVENT" if records is events else "ACTION"
        doc = Document(data, name=f"{prefix}-{len(records) + 1}", modified="initial")
        records[doc.name] = doc
        return doc

    def previous(_doctype, filters, **_kwargs):
        return [row for row in actions.values() if row.get("lead") == filters["lead"] and row.get("client_request_id") == filters["client_request_id"]][:1]

    def open_action(scope, value):
        rows = [row for row in actions.values() if row.get("scope_type") == scope and row.get("unit" if scope == "Unit" else "lead") == value and row.get("workflow_status") in ("Planned", "Due", "In Progress") and row.get("is_required", 1)]
        if len(rows) > 1:
            throw("duplicate current actions")
        return rows[0] if rows else None

    def set_event(action, status):
        if action.get("event"):
            events[action.event].status = status

    frappe = SimpleNamespace(ValidationError=FakeValidationError, PermissionError=FakeValidationError,
        session=SimpleNamespace(user="agent@example.test"), throw=throw,
        get_all=previous, get_doc=new_doc)
    ns = {"frappe": frappe, "json": json, "_": lambda text: text,
        "get_datetime": lambda value: value if isinstance(value, dt.datetime) else dt.datetime.fromisoformat(value),
        "now_datetime": lambda: clock, "nowdate": lambda: clock.date().isoformat(),
        "add_to_date": lambda value, hours=0: value + dt.timedelta(hours=hours),
        "_api": lambda: api, "_owner_lead": lambda *_args: lead,
        "_lock_lead": Mock(), "_lock_unit": Mock(),
        "_action_doc": lambda name, _lead=None: actions[name],
        "_open_lead_action": lambda name: open_action("Lead", name),
        "_open_unit_action": lambda name: open_action("Unit", name),
        "_owner_unit": lambda *_args: Row(name="UNIT", status="Available"),
        "_action_current_for_unit": Mock(return_value=True),
        "_owner_action_definitions": lambda *_args: [{"action_type": "Meeting", "purpose": "Explore Meeting"}],
        "_set_event_state": Mock(side_effect=set_event),
        "get_owner_workflow_context": lambda *_args: {"lead_status": "New"},
        "reconcile_owner_lead_rollup": Mock(),
    }
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), str(WORKFLOW), "exec"), ns)
    return ns, lead, actions, events, clock


class OwnerPopupSubmissionTests(unittest.TestCase):
    def setUp(self):
        self.ns, self.lead, self.actions, self.events, self.clock = workflow_namespace()
        self.action = self.ns["_create_owner_action"](self.lead, "Meeting", "Explore Meeting", self.clock)
        self.original_event = self.events[self.action.event]
        self.ns["_set_event_state"].reset_mock()

    def submit(self, payload, request="result-request", expected="initial"):
        return self.ns["submit_owner_action"]("OWNER", {"action_name": self.action.name, **payload}, client_request_id=request, expected_modified=expected)

    def reschedule(self, start=None, request="reschedule-request", expected="initial"):
        return self.ns["reschedule_owner_action"]("OWNER", self.action.name,
            scheduled_start=start if start is not None else str(self.clock + dt.timedelta(days=1)),
            reason="Owner requested a later time", client_request_id=request, expected_modified=expected)

    def test_cancelled_meeting_has_cancelled_action_event_and_no_successor(self):
        result = self.submit({"outcome": "Cancelled", "next_action": {"arbitrary": "ignored"}})
        self.assertEqual(result["action"]["workflow_status"], "Cancelled")
        self.assertEqual(self.original_event.status, "Cancelled")
        self.assertIsNone(result["successor_action"])
        self.assertEqual((len(self.actions), len(self.events)), (1, 1))
        self.assertEqual(self.action.completed_by, "agent@example.test")
        self.assertEqual(json.loads(self.action.result_data)["outcome"], "Cancelled")

    def test_completed_meeting_closes_calendar_without_changing_other_action_semantics(self):
        result = self.submit({"outcome": "Completed"})
        self.assertEqual(result["action"]["workflow_status"], "Completed")
        self.assertEqual(self.original_event.status, "Closed")
        call = Document(action_type="Call")
        self.ns["_complete_action_record"](call, "No Answer", None, {})
        self.assertEqual(call.workflow_status, "Completed")

    def test_completed_meeting_plans_exactly_one_successor_and_replay_creates_none(self):
        result = self.submit({"outcome": "Completed", "next_action": {"action_type": "Call", "purpose": "General Follow-up"}})
        successor = result["successor_action"]
        self.assertEqual(successor["source_action"], self.action.name)
        replay = self.submit({"outcome": "Completed"})
        self.assertTrue(replay["idempotent"])
        self.assertEqual((len(self.actions), len(self.events)), (2, 2))

    def test_cancelled_result_replay_is_idempotent_even_with_old_expected_modified(self):
        self.submit({"outcome": "Cancelled"})
        self.assertTrue(self.submit({"outcome": "Cancelled"})["idempotent"])
        self.ns["_set_event_state"].assert_called_once()
        self.assertEqual((len(self.actions), len(self.events)), (1, 1))

    def test_missing_arbitrary_and_rescheduled_meeting_outcomes_are_rejected(self):
        for outcome in (None, "", "Approved", "Rescheduled"):
            with self.subTest(outcome=outcome):
                with self.assertRaises(FakeValidationError):
                    self.ns["_complete_owner_action"](self.lead, self.action, {"outcome": outcome})
                self.assertEqual(self.original_event.status, "Open")
                self.assertEqual(self.action.workflow_status, "Planned")
                self.assertEqual((len(self.actions), len(self.events)), (1, 1))

    def test_stale_result_is_rejected_before_action_or_event_mutation(self):
        with self.assertRaisesRegex(FakeValidationError, "changed by another user"):
            self.submit({"outcome": "Cancelled"}, expected="obsolete")
        self.assertEqual(self.action.workflow_status, "Planned")
        self.assertEqual(self.original_event.status, "Open")

    def test_reschedule_replaces_once_and_request_replay_ignores_old_version_and_elapsed_date(self):
        result = self.reschedule()
        self.assertEqual(result["action"]["workflow_status"], "Rescheduled")
        self.assertEqual(self.original_event.status, "Closed")
        successor = self.actions[result["successor_action"]["name"]]
        self.assertEqual(successor.source_action, self.action.name)
        self.assertEqual(successor.workflow_status, "Planned")
        self.assertEqual(self.events[successor.event].status, "Open")
        self.ns["now_datetime"] = lambda: self.clock + dt.timedelta(days=2)
        replay = self.reschedule()
        self.assertTrue(replay["idempotent"])
        self.assertEqual(replay["successor_action"]["name"], successor.name)
        self.assertEqual((len(self.actions), len(self.events)), (2, 2))
        self.ns["_set_event_state"].assert_called_once()
        with self.assertRaises(FakeValidationError):
            self.reschedule(request="different-request")

    def test_reschedule_rejects_missing_malformed_now_past_dates_and_old_version_without_mutation(self):
        for start in ("", "soon", str(self.clock), str(self.clock - dt.timedelta(seconds=1))):
            with self.subTest(start=start), self.assertRaises(FakeValidationError):
                self.reschedule(start=start)
        with self.assertRaisesRegex(FakeValidationError, "changed by another user"):
            self.reschedule(expected="obsolete")
        self.assertEqual(self.action.workflow_status, "Planned")
        self.assertEqual(self.original_event.status, "Open")
        self.assertEqual((len(self.actions), len(self.events)), (1, 1))

    def test_reschedule_rejects_noncurrent_lead_or_unit_action_and_reserved_unit(self):
        self.ns["_open_lead_action"] = lambda *_args: Row(name="different")
        with self.assertRaisesRegex(FakeValidationError, "not the current"):
            self.reschedule()
        self.action.scope_type = "Unit"
        self.action.unit = "UNIT"
        self.ns["_open_unit_action"] = lambda *_args: Row(name="different")
        with self.assertRaisesRegex(FakeValidationError, "not the current"):
            self.reschedule()
        self.ns["_action_current_for_unit"].return_value = False
        with self.assertRaisesRegex(FakeValidationError, "no longer applicable"):
            self.reschedule()
        self.assertEqual(self.original_event.status, "Open")
        self.assertEqual((len(self.actions), len(self.events)), (1, 1))

    def test_call_qualification_and_no_answer_counts_remain_unchanged(self):
        call = Row(action_type="Call", purpose="Initial Qualification", scope_type="Lead")
        self.ns["_apply_call_result"](self.lead, call, {"contact_result": "Answered", "qualification": "Not Interested"})
        self.assertEqual(self.lead.interest_status, "Not Interested")
        self.ns["_apply_call_result"](self.lead, call, {"contact_result": "No Answer"})
        self.assertEqual(self.lead.no_answer_total_count, 1)
        self.assertEqual(self.lead.interest_status, "Not Interested")


if __name__ == "__main__":
    unittest.main()
