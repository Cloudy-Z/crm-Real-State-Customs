"""Executable action-only regression coverage, using the existing Frappe doubles."""
import datetime as dt
import html
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from test_approved_api_behavior import API, AttrDict, FrappeError, api_namespace, extract_functions


class Doc(AttrDict):
    def save(self, **_kwargs):
        return self

    def insert(self, **_kwargs):
        self.name = self.get('name') or 'INSERTED'
        return self

    def reload(self):
        return self

    def append(self, field, values):
        row = Doc(values, name='ROW-' + str(len(self.get(field, []))))
        self.setdefault(field, []).append(row)
        return row

    def as_dict(self):
        return dict(self)


class BuyerActionRecoveryTests(unittest.TestCase):
    def bundle_namespace(self, kind='Add Interest', purpose='Requirements Discovery'):
        action = Doc(name='A', action_type=kind, purpose=purpose, workflow_status='Due', modified='M')
        completion = Mock(return_value={'cancelled': True})
        namespace = api_namespace(json=json, _get_lead_doc=lambda _: Doc(name='L'),
            _validate_buyer_lead=Mock(), _require_action_doctype=Mock(), _lock_lead_workflow=Mock(),
            _bundle_idempotent_result=lambda *_: None, _get_action_doc=lambda *_: action,
            _assert_action_is_current=Mock(), complete_lead_action=completion,
            _hydrate_bundle_action_scope=lambda _, value: value)
        extract_functions(API, {'submit_lead_action_bundle'}, namespace)
        return namespace, completion

    def test_cancel_add_interest_and_match_discards_even_stale_criteria_before_creation(self):
        for purpose in ['Requirements Discovery', 'Match Requested Unit']:
            namespace, completion = self.bundle_namespace(purpose=purpose)
            for interest in [None, {'units': ['STALE'], 'bad': 'criteria'}]:
                with self.subTest(purpose=purpose, interest=interest):
                    result = namespace['submit_lead_action_bundle']('L', {
                        'action_name': 'A', 'result': {'outcome': 'Cancelled'}, 'interest': interest})
                    self.assertTrue(result['cancelled'])
                    self.assertEqual(completion.call_args.args[2]['outcome'], 'Cancelled')

    def test_cancel_endpoint_uses_same_completion_path_for_showing_and_closing(self):
        completion = Mock(return_value={'ok': True})
        namespace = api_namespace(json=json, complete_lead_action=completion)
        extract_functions(API, {'cancel_lead_action'}, namespace)
        successor = {'action_type': 'Call', 'purpose': 'General Follow-up'}
        namespace['cancel_lead_action']('L', 'A', 'cancelled', json.dumps(successor))
        self.assertEqual(completion.call_args.args[2], {'outcome': 'Cancelled',
            'closed_reason': 'cancelled', 'result_note': 'cancelled', 'next_action': successor})

    def test_cancel_showing_restores_stage_before_successor_validation(self):
        interest = Doc(name='I', unit='U', workflow_status='Showing Scheduled', is_active=1)
        lead = Doc(name='L', status='Negotiating')
        action = Doc(name='A', action_type='Showing', unit='U', interest_scopes=[
            Doc(lead_interest='I', status_before='Shown - Interested')])
        transitions = []
        def transition(_name, state, **kwargs):
            interest.workflow_status = state
            transitions.append((state, kwargs))
        namespace = api_namespace(_standalone_interests_available=lambda: True,
            _result_interest_rows=lambda *_args, **_kwargs: ['I'],
            _transition_standalone_interest=transition,
            _reconcile_standalone_rollup=lambda *_: 'Negotiating')
        extract_functions(API, {'_apply_action_result_facts'}, namespace)
        namespace['_apply_action_result_facts'](lead, action, {'outcome': 'Cancelled'})
        self.assertEqual(interest.workflow_status, 'Shown - Interested')
        self.assertTrue(transitions[0][1]['force'])

    def test_invalid_contact_does_not_require_blind_call_successor(self):
        namespace = api_namespace(_standalone_interests_available=lambda: True)
        extract_functions(API, {'_next_action_is_required'}, namespace)
        for purpose in ['Initial Qualification', 'Offer Follow-up']:
            action = Doc(action_type='Call', purpose=purpose)
            for result in ['Wrong Number', 'Invalid / Disconnected']:
                self.assertFalse(namespace['_next_action_is_required'](
                    Doc(interest_status='Interested'), action, {'contact_result': result}))

    def test_both_linked_events_close_cancel_and_preserve_exact_timing(self):
        clock = dt.datetime(2028, 5, 2, 14, 35, 17)
        events = {name: Doc(name=name, status='Open', starts_on=clock) for name in ['BUYER', 'OWNER']}
        namespace = api_namespace()
        namespace['frappe'].get_doc = lambda _, name: events[name]
        extract_functions(API, {'_set_action_event_state'}, namespace)
        action = Doc(event='BUYER', owner_event='OWNER')
        for status in ['Closed', 'Cancelled']:
            namespace['_set_action_event_state'](action, status)
            self.assertEqual([row.status for row in events.values()], [status, status])
            self.assertTrue(all(row.starts_on == clock for row in events.values()))

    def test_showing_projection_uses_row_id_when_two_appointments_have_same_time(self):
        rows = [Doc(name=name, buyer_lead='L', showing_date='2028-05-02 14:35:17', status='Scheduled')
            for name in ['OTHER', 'EXACT']]
        unit = Doc(scheduled_showings=rows)
        namespace = api_namespace(get_datetime=dt.datetime.fromisoformat)
        namespace['frappe'].db.units['U'] = unit
        namespace['frappe'].get_doc = lambda *_: unit
        extract_functions(API, {'_sync_unit_showing_result'}, namespace)
        namespace['_sync_unit_showing_result'](Doc(name='L'),
            Doc(action_type='Showing', unit='U', unit_showing='EXACT'), 'Cancelled')
        self.assertEqual([row.status for row in rows], ['Scheduled', 'Cancelled'])

    def facts_namespace(self):
        prepared = {'status': 'Prepared', 'message': 'Unit offer', 'units': [{'interest_row': 'I'}]}
        update = Mock()
        namespace = api_namespace(json=json, html=html, now_datetime=lambda: 'NOW',
            _standalone_interests_available=lambda: False, _apply_pipeline_from_facts=lambda *_: False,
            _result_interest_rows=lambda *_args, **_kwargs: ['I'], _validate_action_interest_scope=Mock(),
            _prepare_offer_whatsapp_dispatch=Mock(return_value=prepared), _update_unit_outcomes=update,
            _validate_prepared_offer_readiness=Mock())
        extract_functions(API, {'_parse_json_object', '_apply_action_result_facts'}, namespace)
        namespace['frappe'].get_doc = lambda data: Doc(data)
        return namespace, prepared, update

    def test_prepare_does_not_mark_sent_or_create_communication(self):
        namespace, prepared, update = self.facts_namespace()
        namespace['frappe'].get_doc = Mock(side_effect=AssertionError('No Sent Communication for draft'))
        action = Doc(name='A', action_type='Send Offer', purpose='Offer Follow-up')
        result = namespace['_apply_action_result_facts'](Doc(name='L'), action, {'outcome': 'Prepared'})
        self.assertEqual(action.dispatch_status, 'Prepared')
        self.assertEqual(result[2]['dispatch']['status'], 'Prepared')
        update.assert_not_called()
        namespace['frappe'].get_doc.assert_not_called()

    def test_old_dispatch_client_requires_explicit_confirmation_and_prepared_action(self):
        namespace, prepared, update = self.facts_namespace()
        action = Doc(name='A', action_type='Send Offer', purpose='Offer Follow-up')
        with self.assertRaisesRegex(FrappeError, 'Explicit agent confirmation'):
            namespace['_apply_action_result_facts'](Doc(name='L'), action, {'outcome': 'Dispatched'})
        with self.assertRaisesRegex(FrappeError, 'Prepare this offer'):
            namespace['_apply_action_result_facts'](Doc(name='L'), action,
                {'outcome': 'Dispatched', 'sent_confirmation': 1})
        update.assert_not_called()
        action.dispatch_status = 'Prepared'
        action.result_data = json.dumps({'prepared_dispatch': prepared})
        result = namespace['_apply_action_result_facts'](Doc(name='L'), action,
            {'outcome': 'Dispatched', 'sent_confirmation': 1})
        self.assertEqual(action.dispatch_status, 'Sent')
        self.assertEqual(action.dispatch_evidence_source, 'Agent Confirmation')
        self.assertEqual(result[2]['dispatch']['status'], 'Sent')
        update.assert_called_once()

    def test_repeated_confirmation_is_idempotent_without_second_completion(self):
        action = Doc(action_type='Send Offer', dispatch_status='Sent')
        completion = Mock(side_effect=AssertionError('No duplicate completion'))
        namespace = api_namespace(_get_lead_doc=lambda _: Doc(name='L'), _validate_buyer_lead=Mock(),
            _lock_lead_workflow=Mock(), _get_action_doc=lambda *_: action,
            _serialize_action=lambda row: dict(row), get_lead_action_context=lambda _: {},
            complete_lead_action=completion)
        extract_functions(API, {'confirm_lead_offer_sent'}, namespace)
        self.assertTrue(namespace['confirm_lead_offer_sent']('L', 'A', sent_confirmation=1)['idempotent'])
        completion.assert_not_called()
        with self.assertRaises(FrappeError):
            namespace['confirm_lead_offer_sent']('L', 'A', sent_confirmation=0)

    def test_prepared_bundle_retry_returns_same_link(self):
        action = Doc(name='A', dispatch_status='Prepared', result_data=json.dumps({
            'prepared_dispatch': {'whatsapp_url': 'https://wa.me/201234?text=draft'}}))
        namespace = api_namespace(json=json, _get_action_doc=lambda *_: action,
            _serialize_action=lambda row: dict(row) if row else None, get_lead_action_context=lambda _: {})
        namespace['frappe'].get_all = lambda *_args, **_kwargs: [Doc(name='A')]
        extract_functions(API, {'_parse_json_object', '_bundle_idempotent_result'}, namespace)
        result = namespace['_bundle_idempotent_result']('L', 'REQUEST')
        self.assertTrue(result['prepared'])
        self.assertIsNone(result['successor_action'])
        self.assertEqual(result['dispatch']['whatsapp_url'], 'https://wa.me/201234?text=draft')

    def test_bundle_replay_restores_the_saved_follow_up_from_the_same_lead(self):
        rows = {'A': Doc(name='A', successor_action='B'), 'B': Doc(name='B', event='EV-1')}
        def fetch(name, lead):
            self.assertEqual(lead, 'L')
            return rows[name]
        namespace = api_namespace(json=json, _get_action_doc=fetch,
            _serialize_action=lambda row: dict(row) if row else None, get_lead_action_context=lambda _: {})
        namespace['frappe'].get_all = lambda *_args, **_kwargs: [Doc(name='A')]
        extract_functions(API, {'_parse_json_object', '_bundle_idempotent_result'}, namespace)
        result = namespace['_bundle_idempotent_result']('L', 'RETRY')
        self.assertTrue(result['idempotent'])
        self.assertEqual(result['successor_action'], {'name': 'B', 'event': 'EV-1'})

    def completion_namespace(self, action, **overrides):
        lead = Doc(name='L', status='Negotiating')
        namespace = api_namespace(json=json, _get_lead_doc=lambda _: lead,
            _validate_buyer_lead=Mock(), _lock_lead_workflow=Mock(),
            _get_action_doc=lambda *_: action, _assert_action_is_current=Mock(),
            _ensure_action_not_completed=lambda *_: True,
            _validate_next_action_payload=Mock(), _serialize_action=lambda row: dict(row) if row else None,
            get_lead_action_context=lambda _: {}, now_datetime=lambda: dt.datetime(2026, 12, 29, 12),
            _set_action_event_state=Mock(), _standalone_interests_available=lambda: False,
            _sync_unit_showing_result=Mock(), _add_lead_comment=Mock(), _save_workflow_doc=Mock())
        namespace.update(overrides)
        extract_functions(API, {'complete_lead_action'}, namespace)
        return namespace

    def test_prepared_completion_keeps_scope_lock_open_and_has_no_terminal_evidence(self):
        action = Doc(name='A', action_type='Send Offer', workflow_status='In Progress', modified='M')
        dispatch = {'status': 'Prepared', 'message': 'draft'}
        namespace = self.completion_namespace(action,
            _apply_action_result_facts=lambda *_: (None, False, {'dispatch': dispatch}))
        result = namespace['complete_lead_action']('L', 'A', {'outcome': 'Prepared'}, client_request_id='REQ')
        self.assertTrue(result['prepared'])
        self.assertEqual(action.workflow_status, 'In Progress')
        self.assertFalse(action.get('completed_at'))
        namespace['_set_action_event_state'].assert_not_called()
        namespace['_sync_unit_showing_result'].assert_not_called()

    def test_rescheduled_completion_returns_successor_and_closes_old_projections(self):
        action = Doc(name='A', action_type='Showing', purpose='Showing Confirmation',
            unit='U', workflow_status='In Progress', modified='M')
        successor = Doc(name='NEXT', action_type='Showing')
        creator = Mock(return_value=successor)
        future = dt.datetime(2028, 5, 2, 14, 35, 17)
        namespace = self.completion_namespace(action,
            _apply_action_result_facts=lambda *_: (None, False, {}),
            _future_scheduled_time=lambda value, _: dt.datetime.fromisoformat(value),
            _create_action_execution=creator, _action_interest_rows=lambda _: ['I'])
        result = namespace['complete_lead_action']('L', 'A', {
            'outcome': 'Rescheduled', 'reschedule_to': str(future)})
        self.assertEqual(result['successor_action']['name'], 'NEXT')
        self.assertEqual(action.successor_action, 'NEXT')
        self.assertEqual(creator.call_args.kwargs['scheduled_start'], future)
        namespace['_set_action_event_state'].assert_called_once_with(action, 'Closed')
        namespace['_sync_unit_showing_result'].assert_called_once()

    def test_cancel_prepared_offer_keeps_interests_matched_and_drops_draft_evidence(self):
        action = Doc(name='A', action_type='Send Offer', workflow_status='In Progress',
            dispatch_status='Prepared', modified='M')
        namespace = self.completion_namespace(action,
            _apply_action_result_facts=lambda *_: (None, False, {}))
        namespace['complete_lead_action']('L', 'A', {'outcome': 'Cancelled'})
        self.assertEqual(action.workflow_status, 'Cancelled')
        self.assertEqual(action.dispatch_status, 'Cancelled')
        self.assertFalse(action.get('dispatch_confirmed_by'))

    def test_rescheduling_showing_creates_linked_calendars_and_carries_original_stage(self):
        old = Doc(name='OLD', action_type='Showing', unit='U', interest_scopes=[
            Doc(lead_interest='I', status_before='Shown - Interested')])
        interest = Doc(name='I', unit='U', workflow_status='Showing Scheduled')
        unit = Doc(name='U', scheduled_showings=[])
        namespace = api_namespace(json=json,
            _require_action_doctype=Mock(), _validate_action_type=Mock(),
            _standalone_interests_available=lambda: True,
            _resolve_standalone_interest_names=lambda *_: ['I'],
            _get_action_doc=lambda *_: old, _get_standalone_interest=lambda *_: interest,
            _action_interest_rows=lambda _: ['I'], _validate_interest_unit_commitment=Mock(),
            _validate_action_interest_scope=Mock(), _assert_standalone_interests_available=Mock(),
            _add_lead_comment=Mock())
        namespace['frappe'].db.units['U'] = unit
        namespace['frappe'].db.get_value = lambda *_: 'OWNER'
        namespace['frappe'].get_doc = lambda *args: Doc(args[0]) if isinstance(args[0], dict) else unit
        events = []
        def create_event(lead, subject, starts_on, event_type='Private', meeting_type=None, notes=None):
            events.append((lead, starts_on, meeting_type, notes))
            return 'EVENT-' + lead
        namespace['_create_lead_event'] = create_event
        def append_scopes(action, *_args, **_kwargs):
            action.interest_scopes = [Doc(lead_interest='I', status_before='Showing Scheduled')]
        namespace['_append_action_scopes'] = append_scopes
        extract_functions(API, {'_create_action_execution'}, namespace)
        exact = dt.datetime(2028, 5, 2, 14, 35, 17)
        action = namespace['_create_action_execution'](Doc(name='L', lead_name='Buyer',
            status='Negotiating'), 'Showing', 'Showing Confirmation', exact,
            unit='U', interest_rows=['I'], source_action='OLD', allow_existing_required_action=True)
        self.assertEqual(action.event, 'EVENT-L')
        self.assertEqual(action.owner_event, 'EVENT-OWNER')
        self.assertEqual(action.unit_showing, unit.scheduled_showings[0].name)
        self.assertEqual(action.interest_scopes[0].status_before, 'Shown - Interested')
        self.assertTrue(all(row[1] == exact for row in events))
        self.assertEqual(unit.scheduled_showings[0].showing_date, exact)
        namespace['_validate_action_interest_scope'].assert_not_called()

    def test_offer_price_label_uses_actual_rental_period_and_never_total_sale_as_rent(self):
        import urllib.parse
        unit = Doc(name='U', unit_number='101', sku='SKU', project='', destination='D',
            physical_unit_type='Apartment', unit_type='Apartment', floor=1, bedrooms=2,
            finishing_type='Finished', rental_monthly_rate=None, rental_daily_rate=500,
            total_selling_price=9000000, price=9000000, status='Available')
        interest = Doc(name='I', record_type='Inventory Unit', unit='U', deal_type='Rent')
        namespace = api_namespace(urllib=SimpleNamespace(parse=urllib.parse),
            _lead_contact_number=lambda _: '+20-123', _standalone_interests_available=lambda: True,
            _resolve_standalone_interest_names=lambda *_: ['I'], _get_standalone_interest=lambda *_: interest,
            _effective_unit_price=lambda *_: (15000, 'estimated_monthly'))
        namespace['frappe'].get_all = lambda doctype, **_: [unit] if doctype == 'Real Estate Unit' else []
        namespace['frappe'].get_doc = lambda *_: unit
        ready = SimpleNamespace(unit_is_inventory_ready=lambda *_args, **_kwargs: True)
        extract_functions(API, {'_format_offer_price', '_prepare_offer_whatsapp_dispatch'}, namespace)
        with patch.dict(sys.modules, {'real_estate_crm_customs.inventory_readiness': ready}):
            dispatch = namespace['_prepare_offer_whatsapp_dispatch'](Doc(name='L'), ['I'], 'Offer')
        self.assertIn('Daily Rent: 500', dispatch['message'])
        self.assertNotIn('9,000,000', dispatch['message'])
        self.assertEqual(dispatch['units'][0]['price'], 500)
        self.assertEqual(dispatch['units'][0]['price_label'], 'Daily Rent')
        self.assertIsNone(dispatch['communication'])


if __name__ == '__main__':
    unittest.main()
