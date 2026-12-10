"""Check Owner quote routing and private legal attachments without a bench."""
import importlib.util
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from test_owner_listing_workflow import APP, Row, owner_rules


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.f = MagicMock()
        self.f.session.user = 'agent@example.test'
        self.unit = Row(name='UNIT-77')
        self.url = '/private/files/owner-proof.pdf'
        self.file = SimpleNamespace(owner=self.f.session.user, file_url=self.url, is_private=1,
            attached_to_doctype=None, attached_to_name=None, attached_to_field='ownership_document_file')
        self.f.get_all.return_value = ['PRIVATE-1']
        self.f.db.get_value.return_value = self.file
        def assign(_dt, _name, updates, **_kwargs):
            for key, value in updates.items():
                setattr(self.file, key, value)
        self.f.db.set_value.side_effect = assign
        with patch.dict(sys.modules, {'frappe': self.f}):
            spec = importlib.util.spec_from_file_location('owner_evidence_test_module', APP / 'owner_evidence.py')
            self.module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.module)

    def test_only_claims_the_current_agents_unbound_file_then_rechecks_without_mutation(self):
        allowed = self.module.owner_file_allowed
        self.assertFalse(allowed(self.unit, self.url, 'owner_documents'))
        self.assertTrue(allowed(self.unit, self.url, 'owner_documents', claim=True))
        self.assertTrue(allowed(self.unit, self.url, 'owner_documents'))
        self.f.db.set_value.assert_called_once()
        self.assertFalse(allowed(Row(name='OTHER'), self.url, 'owner_documents', claim=True))
        self.assertFalse(allowed(self.unit, self.url, 'listing_agreement_file', claim=True))

    def test_other_agent_wrong_field_shared_url_or_public_file_never_counts(self):
        allowed = self.module.owner_file_allowed
        self.assertFalse(allowed(self.unit, self.url, 'listing_agreement_file', claim=True))
        self.file.owner = 'other@example.test'
        self.assertFalse(allowed(self.unit, self.url, 'owner_documents', claim=True))
        self.file.owner = self.f.session.user
        self.assertFalse(allowed(self.unit, '/files/proof.pdf', 'owner_documents', claim=True))
        self.f.get_all.return_value = ['F1', 'F2']
        self.assertFalse(allowed(self.unit, self.url, 'owner_documents', claim=True))
        self.f.db.set_value.assert_not_called()


class OwnerPriceTests(unittest.TestCase):
    def test_empty_price_routes_to_owner_collection_not_agent_proposal(self):
        rules, _ = owner_rules()
        owner = Row(name='OWNER')
        for method, purpose in [('Owner Price', 'Collect Owner Price'), ('Agent Pricing', 'Price Proposal')]:
            unit = Row(name='UNIT', pricing_method=method, listing_purpose='For Sale', total_selling_price=0)
            unit['listing_status'] = rules['_initial_listing_status'](unit)
            self.assertEqual(unit.listing_status, 'Pricing Requested')
            self.assertEqual(rules['_automatic_unit_successor'](owner, unit)['purpose'], purpose)

    def test_same_url_cannot_prove_ownership_identity_and_agreement(self):
        rules, _ = owner_rules()
        url = '/private/files/same.pdf'
        unit = Row(name='U', total_selling_price=100, owner_documents=[
            Row(document_type='Ownership Contract', document_status='Verified', file=url),
            Row(document_type='Owner National ID / Passport', document_status='Verified', file=url)],
            listing_agreement_type='Exclusive', listing_agreement_signed_on='2026-01-01', listing_agreement_file=url)
        self.assertTrue(any('separate file' in err for err in rules['_listing_gate_errors'](unit)))
