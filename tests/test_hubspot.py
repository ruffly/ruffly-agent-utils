"""Tests for the HubSpot CLI wrapper."""

import json
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from ruffly_utils.hubspot.hs_utils import (
    cli,
    format_object,
    format_objects,
    output,
)


class TestHelpers:
    """Tests for helper functions."""

    def test_format_object_with_dict(self):
        """Should return dict as-is."""
        obj = {"id": "123", "properties": {"name": "Test"}}
        assert format_object(obj) == obj

    def test_format_object_with_to_dict(self):
        """Should call to_dict() if available."""
        mock_obj = MagicMock()
        mock_obj.to_dict.return_value = {"id": "123", "name": "Test"}

        result = format_object(mock_obj)

        assert result == {"id": "123", "name": "Test"}
        mock_obj.to_dict.assert_called_once()

    def test_format_objects(self):
        """Should format list of objects."""
        mock_obj1 = MagicMock()
        mock_obj1.to_dict.return_value = {"id": "1"}
        mock_obj2 = MagicMock()
        mock_obj2.to_dict.return_value = {"id": "2"}

        result = format_objects([mock_obj1, mock_obj2])

        assert result == [{"id": "1"}, {"id": "2"}]


class TestAuth:
    """Tests for authentication."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.subprocess.run")
    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_get_api_token_from_ruffly_credentials(self, mock_client, mock_run):
        """Should get token from ruffly-credentials."""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout='{"value": "pat-test-token", "store": "keychain"}',
        )

        # Import and test
        from ruffly_utils.hubspot.hs_utils import get_api_token

        # Reset the global client
        import ruffly_utils.hubspot.hs_utils as hs_module
        hs_module._hubspot_client = None

        token = get_api_token()
        assert token == "pat-test-token"


class TestContactsCommands:
    """Tests for contacts subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_contacts_list(self, mock_get_client):
        """Should list contacts."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_contact = MagicMock()
        mock_contact.to_dict.return_value = {
            "id": "123",
            "properties": {"firstname": "John", "lastname": "Doe", "email": "john@example.com"},
        }
        mock_client.crm.contacts.basic_api.get_page.return_value = MagicMock(
            results=[mock_contact]
        )

        result = self.runner.invoke(cli, ["contacts", "list", "--limit", "10"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["id"] == "123"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_contacts_list_with_filter(self, mock_get_client):
        """Should use search API when filters provided."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_contact = MagicMock()
        mock_contact.to_dict.return_value = {"id": "456"}
        mock_client.crm.contacts.search_api.do_search.return_value = MagicMock(
            results=[mock_contact]
        )

        result = self.runner.invoke(cli, ["contacts", "list", "--email", "test@example.com"])

        assert result.exit_code == 0
        mock_client.crm.contacts.search_api.do_search.assert_called_once()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_contacts_get(self, mock_get_client):
        """Should get a contact by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_contact = MagicMock()
        mock_contact.to_dict.return_value = {"id": "789", "properties": {"email": "test@example.com"}}
        mock_client.crm.contacts.basic_api.get_by_id.return_value = mock_contact

        result = self.runner.invoke(cli, ["contacts", "get", "789"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "789"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_contacts_search(self, mock_get_client):
        """Should search contacts."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_contact = MagicMock()
        mock_contact.to_dict.return_value = {"id": "101"}
        mock_client.crm.contacts.search_api.do_search.return_value = MagicMock(
            results=[mock_contact]
        )

        result = self.runner.invoke(cli, ["contacts", "search", "john@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1


class TestCompaniesCommands:
    """Tests for companies subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_companies_list(self, mock_get_client):
        """Should list companies."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_company = MagicMock()
        mock_company.to_dict.return_value = {"id": "c1", "properties": {"name": "Acme Inc"}}
        mock_client.crm.companies.basic_api.get_page.return_value = MagicMock(
            results=[mock_company]
        )

        result = self.runner.invoke(cli, ["companies", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["id"] == "c1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_companies_get(self, mock_get_client):
        """Should get a company by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_company = MagicMock()
        mock_company.to_dict.return_value = {"id": "c2", "properties": {"name": "Test Corp"}}
        mock_client.crm.companies.basic_api.get_by_id.return_value = mock_company

        result = self.runner.invoke(cli, ["companies", "get", "c2"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "c2"


class TestDealsCommands:
    """Tests for deals subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_deals_list(self, mock_get_client):
        """Should list deals."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_deal = MagicMock()
        mock_deal.to_dict.return_value = {
            "id": "d1",
            "properties": {"dealname": "Big Deal", "amount": "50000"},
        }
        mock_client.crm.deals.basic_api.get_page.return_value = MagicMock(
            results=[mock_deal]
        )

        result = self.runner.invoke(cli, ["deals", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["id"] == "d1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_deals_get(self, mock_get_client):
        """Should get a deal by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_deal = MagicMock()
        mock_deal.to_dict.return_value = {"id": "d2", "properties": {"dealname": "Another Deal"}}
        mock_client.crm.deals.basic_api.get_by_id.return_value = mock_deal

        result = self.runner.invoke(cli, ["deals", "get", "d2"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "d2"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_deals_pipelines(self, mock_get_client):
        """Should list deal pipelines."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_stage = MagicMock()
        mock_stage.id = "stage1"
        mock_stage.label = "Discovery"
        mock_stage.display_order = 0
        mock_stage.metadata = {}

        mock_pipeline = MagicMock()
        mock_pipeline.id = "pipeline1"
        mock_pipeline.label = "Sales Pipeline"
        mock_pipeline.display_order = 0
        mock_pipeline.stages = [mock_stage]

        mock_client.crm.pipelines.pipelines_api.get_all.return_value = MagicMock(
            results=[mock_pipeline]
        )

        result = self.runner.invoke(cli, ["deals", "pipelines"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["id"] == "pipeline1"
        assert len(data[0]["stages"]) == 1


class TestProductsCommands:
    """Tests for products subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_products_list(self, mock_get_client):
        """Should list products."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_product = MagicMock()
        mock_product.to_dict.return_value = {"id": "p1", "properties": {"name": "Widget"}}
        mock_client.crm.products.basic_api.get_page.return_value = MagicMock(
            results=[mock_product]
        )

        result = self.runner.invoke(cli, ["products", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["id"] == "p1"


class TestLineItemsCommands:
    """Tests for line items subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_lineitems_list(self, mock_get_client):
        """Should list line items."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_item = MagicMock()
        mock_item.to_dict.return_value = {"id": "li1", "properties": {"name": "Line Item 1"}}
        mock_client.crm.line_items.basic_api.get_page.return_value = MagicMock(
            results=[mock_item]
        )

        result = self.runner.invoke(cli, ["lineitems", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["id"] == "li1"


class TestOwnersCommands:
    """Tests for owners subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_owners_list(self, mock_get_client):
        """Should list owners."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_owner = MagicMock()
        mock_owner.to_dict.return_value = {"id": "o1", "email": "owner@example.com"}
        mock_client.crm.owners.owners_api.get_page.return_value = MagicMock(
            results=[mock_owner]
        )

        result = self.runner.invoke(cli, ["owners", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["id"] == "o1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_owners_get(self, mock_get_client):
        """Should get an owner by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_owner = MagicMock()
        mock_owner.to_dict.return_value = {"id": "o2", "email": "another@example.com"}
        mock_client.crm.owners.owners_api.get_by_id.return_value = mock_owner

        result = self.runner.invoke(cli, ["owners", "get", "o2"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "o2"


class TestContactsCountCommand:
    """Tests for contacts count command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_contacts_count(self, mock_get_client):
        """Should count contacts."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_contact = MagicMock()
        mock_contact.to_dict.return_value = {"id": "1"}
        mock_response = MagicMock()
        mock_response.results = [mock_contact] * 50
        mock_response.paging = None
        mock_client.crm.contacts.search_api.do_search.return_value = mock_response

        result = self.runner.invoke(cli, ["contacts", "count"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 50

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_contacts_count_with_lifecycle(self, mock_get_client):
        """Should count contacts filtered by lifecycle."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_response = MagicMock()
        mock_response.results = [MagicMock() for _ in range(10)]
        mock_response.paging = None
        mock_client.crm.contacts.search_api.do_search.return_value = mock_response

        result = self.runner.invoke(cli, ["contacts", "count", "--lifecycle", "customer"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 10
        assert data["lifecycle"] == "customer"


class TestListsCommands:
    """Tests for lists subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_lists_list(self, mock_get_client):
        """Should list HubSpot lists."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_list = MagicMock()
        mock_list.to_dict.return_value = {"listId": "l1", "name": "My List"}
        mock_client.crm.lists.lists_api.get_all.return_value = MagicMock(
            lists=[mock_list]
        )

        result = self.runner.invoke(cli, ["lists", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["listId"] == "l1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_lists_get(self, mock_get_client):
        """Should get a list by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_list = MagicMock()
        mock_list.to_dict.return_value = {"listId": "l2", "name": "Test List"}
        mock_client.crm.lists.lists_api.get_by_id.return_value = mock_list

        result = self.runner.invoke(cli, ["lists", "get", "l2"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["listId"] == "l2"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_lists_members(self, mock_get_client):
        """Should get list members."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_member = MagicMock()
        mock_member.to_dict.return_value = {"recordId": "m1"}
        mock_client.crm.lists.memberships_api.get_page.return_value = MagicMock(
            results=[mock_member]
        )

        result = self.runner.invoke(cli, ["lists", "members", "l1"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1


class TestTicketsCommands:
    """Tests for tickets subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tickets_list(self, mock_get_client):
        """Should list tickets."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_ticket = MagicMock()
        mock_ticket.to_dict.return_value = {"id": "t1", "properties": {"subject": "Issue 1"}}
        mock_client.crm.tickets.basic_api.get_page.return_value = MagicMock(
            results=[mock_ticket]
        )

        result = self.runner.invoke(cli, ["tickets", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["id"] == "t1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tickets_list_with_filter(self, mock_get_client):
        """Should use search API when filters provided."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_ticket = MagicMock()
        mock_ticket.to_dict.return_value = {"id": "t2"}
        mock_client.crm.tickets.search_api.do_search.return_value = MagicMock(
            results=[mock_ticket]
        )

        result = self.runner.invoke(cli, ["tickets", "list", "--priority", "HIGH"])

        assert result.exit_code == 0
        mock_client.crm.tickets.search_api.do_search.assert_called_once()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tickets_get(self, mock_get_client):
        """Should get a ticket by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_ticket = MagicMock()
        mock_ticket.to_dict.return_value = {"id": "t3", "properties": {"subject": "Test"}}
        mock_client.crm.tickets.basic_api.get_by_id.return_value = mock_ticket

        result = self.runner.invoke(cli, ["tickets", "get", "t3"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "t3"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tickets_search(self, mock_get_client):
        """Should search tickets."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_ticket = MagicMock()
        mock_ticket.to_dict.return_value = {"id": "t4"}
        mock_client.crm.tickets.search_api.do_search.return_value = MagicMock(
            results=[mock_ticket]
        )

        result = self.runner.invoke(cli, ["tickets", "search", "login issue"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tickets_pipelines(self, mock_get_client):
        """Should list ticket pipelines."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_stage = MagicMock()
        mock_stage.id = "stage1"
        mock_stage.label = "New"
        mock_stage.display_order = 0
        mock_stage.metadata = {}

        mock_pipeline = MagicMock()
        mock_pipeline.id = "support"
        mock_pipeline.label = "Support Pipeline"
        mock_pipeline.display_order = 0
        mock_pipeline.stages = [mock_stage]

        mock_client.crm.pipelines.pipelines_api.get_all.return_value = MagicMock(
            results=[mock_pipeline]
        )

        result = self.runner.invoke(cli, ["tickets", "pipelines"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["id"] == "support"


class TestNotesCommands:
    """Tests for notes subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_notes_list(self, mock_get_client):
        """Should list notes."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_note = MagicMock()
        mock_note.to_dict.return_value = {"id": "n1", "properties": {"hs_note_body": "Test note"}}
        mock_client.crm.objects.basic_api.get_page.return_value = MagicMock(
            results=[mock_note]
        )

        result = self.runner.invoke(cli, ["notes", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["id"] == "n1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_notes_get(self, mock_get_client):
        """Should get a note by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_note = MagicMock()
        mock_note.to_dict.return_value = {"id": "n2", "properties": {"hs_note_body": "Another"}}
        mock_client.crm.objects.basic_api.get_by_id.return_value = mock_note

        result = self.runner.invoke(cli, ["notes", "get", "n2"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "n2"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_notes_search(self, mock_get_client):
        """Should search notes."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_note = MagicMock()
        mock_note.to_dict.return_value = {"id": "n3"}
        mock_client.crm.objects.search_api.do_search.return_value = MagicMock(
            results=[mock_note]
        )

        result = self.runner.invoke(cli, ["notes", "search", "meeting"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1


class TestTasksCommands:
    """Tests for tasks subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tasks_list(self, mock_get_client):
        """Should list tasks."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_task = MagicMock()
        mock_task.to_dict.return_value = {
            "id": "task1",
            "properties": {"hs_task_subject": "Follow up"},
        }
        mock_client.crm.objects.basic_api.get_page.return_value = MagicMock(
            results=[mock_task]
        )

        result = self.runner.invoke(cli, ["tasks", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["id"] == "task1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tasks_list_with_status(self, mock_get_client):
        """Should filter tasks by status."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_task = MagicMock()
        mock_task.to_dict.return_value = {"id": "task2"}
        mock_client.crm.objects.search_api.do_search.return_value = MagicMock(
            results=[mock_task]
        )

        result = self.runner.invoke(cli, ["tasks", "list", "--status", "COMPLETED"])

        assert result.exit_code == 0
        mock_client.crm.objects.search_api.do_search.assert_called_once()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tasks_get(self, mock_get_client):
        """Should get a task by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_task = MagicMock()
        mock_task.to_dict.return_value = {"id": "task3"}
        mock_client.crm.objects.basic_api.get_by_id.return_value = mock_task

        result = self.runner.invoke(cli, ["tasks", "get", "task3"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "task3"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tasks_search(self, mock_get_client):
        """Should search tasks."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_task = MagicMock()
        mock_task.to_dict.return_value = {"id": "task4"}
        mock_client.crm.objects.search_api.do_search.return_value = MagicMock(
            results=[mock_task]
        )

        result = self.runner.invoke(cli, ["tasks", "search", "call"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1


class TestCallsCommands:
    """Tests for calls subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_calls_list(self, mock_get_client):
        """Should list calls."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_call = MagicMock()
        mock_call.to_dict.return_value = {"id": "call1", "properties": {"hs_call_title": "Demo"}}
        mock_client.crm.objects.basic_api.get_page.return_value = MagicMock(
            results=[mock_call]
        )

        result = self.runner.invoke(cli, ["calls", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["id"] == "call1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_calls_get(self, mock_get_client):
        """Should get a call by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_call = MagicMock()
        mock_call.to_dict.return_value = {"id": "call2"}
        mock_client.crm.objects.basic_api.get_by_id.return_value = mock_call

        result = self.runner.invoke(cli, ["calls", "get", "call2"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "call2"


class TestEmailsCommands:
    """Tests for emails subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_emails_list(self, mock_get_client):
        """Should list emails."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_email = MagicMock()
        mock_email.to_dict.return_value = {
            "id": "email1",
            "properties": {"hs_email_subject": "Hello"},
        }
        mock_client.crm.objects.basic_api.get_page.return_value = MagicMock(
            results=[mock_email]
        )

        result = self.runner.invoke(cli, ["emails", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["id"] == "email1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_emails_get(self, mock_get_client):
        """Should get an email by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_email = MagicMock()
        mock_email.to_dict.return_value = {"id": "email2"}
        mock_client.crm.objects.basic_api.get_by_id.return_value = mock_email

        result = self.runner.invoke(cli, ["emails", "get", "email2"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "email2"


class TestMeetingsCommands:
    """Tests for meetings subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_meetings_list(self, mock_get_client):
        """Should list meetings."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_meeting = MagicMock()
        mock_meeting.to_dict.return_value = {
            "id": "meet1",
            "properties": {"hs_meeting_title": "Sync"},
        }
        mock_client.crm.objects.basic_api.get_page.return_value = MagicMock(
            results=[mock_meeting]
        )

        result = self.runner.invoke(cli, ["meetings", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["id"] == "meet1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_meetings_get(self, mock_get_client):
        """Should get a meeting by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_meeting = MagicMock()
        mock_meeting.to_dict.return_value = {"id": "meet2"}
        mock_client.crm.objects.basic_api.get_by_id.return_value = mock_meeting

        result = self.runner.invoke(cli, ["meetings", "get", "meet2"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "meet2"


class TestWriteOperations:
    """Tests for create/update/delete operations."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_contacts_create(self, mock_get_client):
        """Should create a contact."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_contact = MagicMock()
        mock_contact.to_dict.return_value = {"id": "new1", "properties": {"email": "new@test.com"}}
        mock_client.crm.contacts.basic_api.create.return_value = mock_contact

        result = self.runner.invoke(cli, [
            "contacts", "create", "--email", "new@test.com", "--firstname", "New"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "new1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_contacts_update(self, mock_get_client):
        """Should update a contact."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_contact = MagicMock()
        mock_contact.to_dict.return_value = {"id": "123", "properties": {"firstname": "Updated"}}
        mock_client.crm.contacts.basic_api.update.return_value = mock_contact

        result = self.runner.invoke(cli, [
            "contacts", "update", "123", "--props", "firstname=Updated"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["properties"]["firstname"] == "Updated"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_contacts_delete(self, mock_get_client):
        """Should delete a contact."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["contacts", "delete", "123", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "contact"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_companies_create(self, mock_get_client):
        """Should create a company."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_company = MagicMock()
        mock_company.to_dict.return_value = {"id": "new2", "properties": {"name": "New Corp"}}
        mock_client.crm.companies.basic_api.create.return_value = mock_company

        result = self.runner.invoke(cli, [
            "companies", "create", "--name", "New Corp", "--domain", "newcorp.com"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "new2"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_deals_create(self, mock_get_client):
        """Should create a deal."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_deal = MagicMock()
        mock_deal.to_dict.return_value = {"id": "new3", "properties": {"dealname": "New Deal"}}
        mock_client.crm.deals.basic_api.create.return_value = mock_deal

        result = self.runner.invoke(cli, [
            "deals", "create", "--dealname", "New Deal", "--amount", "50000"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "new3"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tickets_create(self, mock_get_client):
        """Should create a ticket."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_ticket = MagicMock()
        mock_ticket.to_dict.return_value = {"id": "new4", "properties": {"subject": "New Issue"}}
        mock_client.crm.tickets.basic_api.create.return_value = mock_ticket

        result = self.runner.invoke(cli, [
            "tickets", "create", "--subject", "New Issue", "--priority", "HIGH"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "new4"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_notes_create(self, mock_get_client):
        """Should create a note."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_note = MagicMock()
        mock_note.to_dict.return_value = {"id": "new5", "properties": {"hs_note_body": "Test note"}}
        mock_client.crm.objects.basic_api.create.return_value = mock_note

        result = self.runner.invoke(cli, [
            "notes", "create", "--body", "Test note"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "new5"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tasks_create(self, mock_get_client):
        """Should create a task."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_task = MagicMock()
        mock_task.to_dict.return_value = {"id": "new6", "properties": {"hs_task_subject": "Follow up"}}
        mock_client.crm.objects.basic_api.create.return_value = mock_task

        result = self.runner.invoke(cli, [
            "tasks", "create", "--subject", "Follow up", "--status", "NOT_STARTED"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "new6"

    # --- Update/Delete tests for core objects ---

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_companies_update(self, mock_get_client):
        """Should update a company."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_company = MagicMock()
        mock_company.to_dict.return_value = {"id": "456", "properties": {"name": "Updated Corp"}}
        mock_client.crm.companies.basic_api.update.return_value = mock_company

        result = self.runner.invoke(cli, [
            "companies", "update", "456", "--props", "name=Updated Corp"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["properties"]["name"] == "Updated Corp"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_companies_delete(self, mock_get_client):
        """Should delete a company."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["companies", "delete", "456", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "company"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_deals_update(self, mock_get_client):
        """Should update a deal."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_deal = MagicMock()
        mock_deal.to_dict.return_value = {"id": "789", "properties": {"amount": "100000"}}
        mock_client.crm.deals.basic_api.update.return_value = mock_deal

        result = self.runner.invoke(cli, [
            "deals", "update", "789", "--props", "amount=100000"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["properties"]["amount"] == "100000"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_deals_delete(self, mock_get_client):
        """Should delete a deal."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["deals", "delete", "789", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "deal"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tickets_update(self, mock_get_client):
        """Should update a ticket."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_ticket = MagicMock()
        mock_ticket.to_dict.return_value = {"id": "t1", "properties": {"hs_ticket_priority": "LOW"}}
        mock_client.crm.tickets.basic_api.update.return_value = mock_ticket

        result = self.runner.invoke(cli, [
            "tickets", "update", "t1", "--props", "hs_ticket_priority=LOW"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["properties"]["hs_ticket_priority"] == "LOW"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tickets_delete(self, mock_get_client):
        """Should delete a ticket."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["tickets", "delete", "t1", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "ticket"

    # --- Calls write operations ---

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_calls_create(self, mock_get_client):
        """Should create a call."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_call = MagicMock()
        mock_call.to_dict.return_value = {"id": "call1", "properties": {"hs_call_title": "Sales Call"}}
        mock_client.crm.objects.basic_api.create.return_value = mock_call

        result = self.runner.invoke(cli, [
            "calls", "create", "--title", "Sales Call", "--status", "COMPLETED"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "call1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_calls_update(self, mock_get_client):
        """Should update a call."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_call = MagicMock()
        mock_call.to_dict.return_value = {"id": "call1", "properties": {"hs_call_body": "Updated notes"}}
        mock_client.crm.objects.basic_api.update.return_value = mock_call

        result = self.runner.invoke(cli, [
            "calls", "update", "call1", "--props", "hs_call_body=Updated notes"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["properties"]["hs_call_body"] == "Updated notes"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_calls_delete(self, mock_get_client):
        """Should delete a call."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["calls", "delete", "call1"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["deleted"] is True
        assert data["object_type"] == "calls"

    # --- Emails write operations ---

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_emails_create(self, mock_get_client):
        """Should create an email."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_email = MagicMock()
        mock_email.to_dict.return_value = {"id": "email1", "properties": {"hs_email_subject": "Follow up"}}
        mock_client.crm.objects.basic_api.create.return_value = mock_email

        result = self.runner.invoke(cli, [
            "emails", "create", "--subject", "Follow up", "--direction", "EMAIL"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "email1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_emails_update(self, mock_get_client):
        """Should update an email."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_email = MagicMock()
        mock_email.to_dict.return_value = {"id": "email1", "properties": {"hs_email_text": "Updated body"}}
        mock_client.crm.objects.basic_api.update.return_value = mock_email

        result = self.runner.invoke(cli, [
            "emails", "update", "email1", "--props", "hs_email_text=Updated body"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["properties"]["hs_email_text"] == "Updated body"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_emails_delete(self, mock_get_client):
        """Should delete an email."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["emails", "delete", "email1"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["deleted"] is True

    # --- Meetings write operations ---

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_meetings_create(self, mock_get_client):
        """Should create a meeting."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_meeting = MagicMock()
        mock_meeting.to_dict.return_value = {"id": "meet1", "properties": {"hs_meeting_title": "Team Sync"}}
        mock_client.crm.objects.basic_api.create.return_value = mock_meeting

        result = self.runner.invoke(cli, [
            "meetings", "create", "--title", "Team Sync", "--body", "Weekly check-in"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "meet1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_meetings_update(self, mock_get_client):
        """Should update a meeting."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_meeting = MagicMock()
        mock_meeting.to_dict.return_value = {"id": "meet1", "properties": {"hs_meeting_body": "Updated agenda"}}
        mock_client.crm.objects.basic_api.update.return_value = mock_meeting

        result = self.runner.invoke(cli, [
            "meetings", "update", "meet1", "--props", "hs_meeting_body=Updated agenda"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["properties"]["hs_meeting_body"] == "Updated agenda"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_meetings_delete(self, mock_get_client):
        """Should delete a meeting."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["meetings", "delete", "meet1"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["deleted"] is True

    # --- Notes update/delete ---

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_notes_update(self, mock_get_client):
        """Should update a note."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_note = MagicMock()
        mock_note.to_dict.return_value = {"id": "n1", "properties": {"hs_note_body": "Updated content"}}
        mock_client.crm.objects.basic_api.update.return_value = mock_note

        result = self.runner.invoke(cli, [
            "notes", "update", "n1", "--props", "hs_note_body=Updated content"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["properties"]["hs_note_body"] == "Updated content"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_notes_delete(self, mock_get_client):
        """Should delete a note."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["notes", "delete", "n1"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["deleted"] is True

    # --- Tasks update/delete ---

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tasks_update(self, mock_get_client):
        """Should update a task."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_task = MagicMock()
        mock_task.to_dict.return_value = {"id": "task1", "properties": {"hs_task_status": "COMPLETED"}}
        mock_client.crm.objects.basic_api.update.return_value = mock_task

        result = self.runner.invoke(cli, [
            "tasks", "update", "task1", "--props", "hs_task_status=COMPLETED"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["properties"]["hs_task_status"] == "COMPLETED"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_tasks_delete(self, mock_get_client):
        """Should delete a task."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["tasks", "delete", "task1"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["deleted"] is True


class TestAssociationsCommands:
    """Tests for associations subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_associations_list(self, mock_get_client):
        """Should list associations between objects."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_assoc = MagicMock()
        mock_assoc.to_object_id = "456"
        mock_assoc.association_types = [MagicMock(type_id=1, label="Primary")]

        mock_client.crm.associations.v4.basic_api.get_page.return_value = MagicMock(
            results=[mock_assoc]
        )

        result = self.runner.invoke(cli, ["associations", "list", "contacts", "123", "companies"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["to_object_id"] == "456"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_associations_create(self, mock_get_client):
        """Should create an association between objects."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_response = MagicMock()
        mock_response.to_dict.return_value = {"status": "ok"}
        mock_client.crm.associations.v4.basic_api.create.return_value = mock_response

        result = self.runner.invoke(cli, [
            "associations", "create", "contacts", "123", "companies", "456"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert data["from_object"]["type"] == "contacts"
        assert data["to_object"]["id"] == "456"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_associations_create_with_type(self, mock_get_client):
        """Should create an association with a specific type ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_client.crm.associations.v4.basic_api.create.return_value = None

        result = self.runner.invoke(cli, [
            "associations", "create", "contacts", "123", "companies", "456",
            "--type-id", "1"
        ])

        assert result.exit_code == 0
        # Verify the type_id was passed
        call_kwargs = mock_client.crm.associations.v4.basic_api.create.call_args[1]
        assert call_kwargs["association_spec"] is not None

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_associations_delete(self, mock_get_client):
        """Should delete an association between objects."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, [
            "associations", "delete", "contacts", "123", "companies", "456", "--confirm"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "association"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_associations_types(self, mock_get_client):
        """Should list association types between object types."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_type = MagicMock()
        mock_type.type_id = 1
        mock_type.label = "Primary"
        mock_type.category = "HUBSPOT_DEFINED"

        mock_client.crm.associations.v4.schema.definitions_api.get_all.return_value = MagicMock(
            results=[mock_type]
        )

        result = self.runner.invoke(cli, ["associations", "types", "contacts", "companies"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["type_id"] == 1
        assert data[0]["label"] == "Primary"


class TestPropertiesCommands:
    """Tests for properties subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_properties_list(self, mock_get_client):
        """Should list properties for an object type."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_prop = MagicMock()
        mock_prop.name = "email"
        mock_prop.label = "Email"
        mock_prop.type = "string"
        mock_prop.field_type = "text"
        mock_prop.group_name = "contactinformation"
        mock_prop.description = "Contact email"

        mock_client.crm.properties.core_api.get_all.return_value = MagicMock(
            results=[mock_prop]
        )

        result = self.runner.invoke(cli, ["properties", "list", "contacts"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["name"] == "email"
        assert data[0]["type"] == "string"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_properties_get(self, mock_get_client):
        """Should get details of a specific property."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_prop = MagicMock()
        mock_prop.to_dict.return_value = {
            "name": "email",
            "label": "Email",
            "type": "string",
        }
        mock_client.crm.properties.core_api.get_by_name.return_value = mock_prop

        result = self.runner.invoke(cli, ["properties", "get", "contacts", "email"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["name"] == "email"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_properties_groups(self, mock_get_client):
        """Should list property groups."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_group = MagicMock()
        mock_group.name = "contactinformation"
        mock_group.label = "Contact Information"
        mock_group.display_order = 0

        mock_client.crm.properties.groups_api.get_all.return_value = MagicMock(
            results=[mock_group]
        )

        result = self.runner.invoke(cli, ["properties", "groups", "contacts"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["name"] == "contactinformation"


class TestBatchCommands:
    """Tests for batch subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_batch_read(self, mock_get_client):
        """Should read multiple objects by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_obj1 = MagicMock()
        mock_obj1.to_dict.return_value = {"id": "123", "properties": {"email": "a@test.com"}}
        mock_obj2 = MagicMock()
        mock_obj2.to_dict.return_value = {"id": "456", "properties": {"email": "b@test.com"}}

        mock_client.crm.contacts.batch_api.read.return_value = MagicMock(
            results=[mock_obj1, mock_obj2]
        )

        result = self.runner.invoke(cli, ["batch", "read", "contacts", "123,456"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 2
        assert data[0]["id"] == "123"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_batch_archive(self, mock_get_client):
        """Should archive multiple objects by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["batch", "archive", "contacts", "123,456,789", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "archive"
        assert data["affected_count"] == 3


class TestSearchCommand:
    """Tests for generic search command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_search_contacts(self, mock_get_client):
        """Should search contacts by email."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_contact = MagicMock()
        mock_contact.to_dict.return_value = {"id": "123", "properties": {"email": "john@test.com"}}

        mock_client.crm.contacts.search_api.do_search.return_value = MagicMock(
            results=[mock_contact]
        )

        result = self.runner.invoke(cli, ["search", "contacts", "john@"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_search_with_custom_property(self, mock_get_client):
        """Should search with a custom property."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_client.crm.contacts.search_api.do_search.return_value = MagicMock(results=[])

        result = self.runner.invoke(cli, [
            "search", "contacts", "john", "--property", "firstname"
        ])

        assert result.exit_code == 0
        # Verify the custom property was used
        call_args = mock_client.crm.contacts.search_api.do_search.call_args[0][0]
        assert call_args["filter_groups"][0]["filters"][0]["propertyName"] == "firstname"


class TestConnectionCommands:
    """Tests for connection/auth commands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_test_connection_success(self, mock_get_client):
        """Should report successful connection."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_client.crm.contacts.basic_api.get_page.return_value = MagicMock(results=[])

        result = self.runner.invoke(cli, ["test"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["connected"] is True


class TestWhoamiCommand:
    """Tests for whoami command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_whoami(self, mock_get_client):
        """Should return authentication info."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_user = MagicMock()
        mock_user.to_dict.return_value = {"id": "u1", "email": "test@example.com"}
        mock_client.settings.users.users_api.get_page.return_value = MagicMock(
            results=[mock_user]
        )

        result = self.runner.invoke(cli, ["whoami"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["authenticated"] is True
        assert len(data["users"]) == 1


class TestDealsSummaryCommand:
    """Tests for deals summary command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_deals_summary(self, mock_get_client):
        """Should summarize deals by stage."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_deal = MagicMock()
        mock_deal.properties = {"dealstage": "closedwon", "amount": "50000"}
        mock_response = MagicMock()
        mock_response.results = [mock_deal]
        mock_response.paging = None
        mock_client.crm.deals.basic_api.get_page.return_value = mock_response

        result = self.runner.invoke(cli, ["deals", "summary"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "total_deals" in data
        assert "by_stage" in data


class TestDealsVelocityCommand:
    """Tests for deals velocity command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_deals_velocity(self, mock_get_client):
        """Should analyze deal velocity."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        # Mock pipeline response
        mock_stage = MagicMock()
        mock_stage.id = "stage1"
        mock_stage.label = "Closed Won"
        mock_stage.display_order = 0
        mock_stage.metadata = {}

        mock_pipeline = MagicMock()
        mock_pipeline.id = "pipeline1"
        mock_pipeline.label = "Sales Pipeline"
        mock_pipeline.display_order = 0
        mock_pipeline.stages = [mock_stage]

        mock_client.crm.pipelines.pipelines_api.get_all.return_value = MagicMock(
            results=[mock_pipeline]
        )

        # Mock deals search
        mock_deal = MagicMock()
        mock_deal.properties = {"dealstage": "closedwon", "amount": "50000", "dealname": "Test"}
        mock_response = MagicMock()
        mock_response.results = [mock_deal]
        mock_response.paging = None
        mock_client.crm.deals.search_api.do_search.return_value = mock_response

        result = self.runner.invoke(cli, ["deals", "velocity", "--days", "30"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "period_days" in data
        assert "total_deals" in data
        assert "by_stage" in data


class TestContactsEngagementsCommand:
    """Tests for contacts engagements command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_contacts_engagements(self, mock_get_client):
        """Should get engagement summary for a contact."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        # Mock associations response (empty for simplicity)
        mock_client.crm.associations.v4.basic_api.get_page.return_value = MagicMock(
            results=[]
        )

        # Mock contact response
        mock_contact = MagicMock()
        mock_contact.properties = {"firstname": "John", "lastname": "Doe", "email": "john@test.com", "createdate": "2024-01-01"}
        mock_client.crm.contacts.basic_api.get_by_id.return_value = mock_contact

        result = self.runner.invoke(cli, ["contacts", "engagements", "12345"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["contact_id"] == "12345"
        assert "engagements" in data


class TestTimelineCommand:
    """Tests for timeline command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_timeline_get(self, mock_get_client):
        """Should get activity timeline for an object."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        # Mock associations response (empty for simplicity)
        mock_client.crm.associations.v4.basic_api.get_page.return_value = MagicMock(
            results=[]
        )

        result = self.runner.invoke(cli, ["timeline", "get", "contacts", "12345"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["object_type"] == "contacts"
        assert data["object_id"] == "12345"
        assert "activities" in data


class TestLookupCommands:
    """Tests for lookup commands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_lookup_email(self, mock_get_client):
        """Should look up contact by email."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_contact = MagicMock()
        mock_contact.to_dict.return_value = {"id": "123", "properties": {"email": "john@test.com"}}
        mock_client.crm.contacts.search_api.do_search.return_value = MagicMock(
            results=[mock_contact]
        )

        result = self.runner.invoke(cli, ["lookup", "email", "john@test.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "123"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_lookup_email_not_found(self, mock_get_client):
        """Should return not found for missing email."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_client.crm.contacts.search_api.do_search.return_value = MagicMock(results=[])

        result = self.runner.invoke(cli, ["lookup", "email", "missing@test.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["found"] is False

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_lookup_domain(self, mock_get_client):
        """Should look up company by domain."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_company = MagicMock()
        mock_company.to_dict.return_value = {"id": "456", "properties": {"domain": "acme.com"}}
        mock_client.crm.companies.search_api.do_search.return_value = MagicMock(
            results=[mock_company]
        )

        result = self.runner.invoke(cli, ["lookup", "domain", "acme.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "456"


class TestMergeCommands:
    """Tests for merge commands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_merge_contacts(self, mock_get_client):
        """Should merge two contacts."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_response = MagicMock()
        mock_response.to_dict.return_value = {"id": "123", "properties": {"email": "merged@test.com"}}
        mock_client.crm.contacts.public_object_api.merge.return_value = mock_response

        result = self.runner.invoke(cli, ["merge", "contacts", "123", "456"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["merged"] is True
        assert data["primary_id"] == "123"
        assert data["merged_id"] == "456"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_merge_companies(self, mock_get_client):
        """Should merge two companies."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_response = MagicMock()
        mock_response.to_dict.return_value = {"id": "789", "properties": {"name": "Merged Corp"}}
        mock_client.crm.companies.public_object_api.merge.return_value = mock_response

        result = self.runner.invoke(cli, ["merge", "companies", "789", "012"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["merged"] is True
        assert data["primary_id"] == "789"
        assert data["merged_id"] == "012"


class TestRecentCommand:
    """Tests for recent changes command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_recent_contacts(self, mock_get_client):
        """Should get recently modified contacts."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_contact = MagicMock()
        mock_contact.to_dict.return_value = {"id": "123", "properties": {"email": "test@test.com"}}
        mock_client.crm.contacts.search_api.do_search.return_value = MagicMock(
            results=[mock_contact]
        )

        result = self.runner.invoke(cli, ["recent", "contacts", "--days", "7"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["object_type"] == "contacts"
        assert data["days"] == 7
        assert "results" in data


class TestPageCommand:
    """Tests for pagination command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_page_contacts(self, mock_get_client):
        """Should get a page of contacts with cursor."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_contact = MagicMock()
        mock_contact.to_dict.return_value = {"id": "123", "properties": {"email": "test@test.com"}}

        mock_paging = MagicMock()
        mock_paging.next = MagicMock(after="nextcursor123")

        mock_response = MagicMock()
        mock_response.results = [mock_contact]
        mock_response.paging = mock_paging
        mock_client.crm.contacts.basic_api.get_page.return_value = mock_response

        result = self.runner.invoke(cli, ["page", "contacts", "--limit", "50"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "results" in data
        assert data["next_cursor"] == "nextcursor123"
        assert data["has_more"] is True


class TestProductsWriteCommands:
    """Tests for products write commands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_products_get(self, mock_get_client):
        """Should get a product by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_product = MagicMock()
        mock_product.to_dict.return_value = {"id": "p1", "properties": {"name": "Widget"}}
        mock_client.crm.products.basic_api.get_by_id.return_value = mock_product

        result = self.runner.invoke(cli, ["products", "get", "p1"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "p1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_products_create(self, mock_get_client):
        """Should create a product."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_product = MagicMock()
        mock_product.to_dict.return_value = {"id": "newp", "properties": {"name": "New Product"}}
        mock_client.crm.products.basic_api.create.return_value = mock_product

        result = self.runner.invoke(cli, ["products", "create", "--name", "New Product", "--price", "99"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "newp"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_products_update(self, mock_get_client):
        """Should update a product."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_product = MagicMock()
        mock_product.to_dict.return_value = {"id": "p1", "properties": {"price": "199"}}
        mock_client.crm.products.basic_api.update.return_value = mock_product

        result = self.runner.invoke(cli, ["products", "update", "p1", "--props", "price=199"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["properties"]["price"] == "199"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_products_delete(self, mock_get_client):
        """Should delete a product."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["products", "delete", "p1", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "product"


class TestLineItemsWriteCommands:
    """Tests for line items write commands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_lineitems_get(self, mock_get_client):
        """Should get a line item by ID."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_item = MagicMock()
        mock_item.to_dict.return_value = {"id": "li1", "properties": {"name": "License"}}
        mock_client.crm.line_items.basic_api.get_by_id.return_value = mock_item

        result = self.runner.invoke(cli, ["lineitems", "get", "li1"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "li1"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_lineitems_create(self, mock_get_client):
        """Should create a line item."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_item = MagicMock()
        mock_item.to_dict.return_value = {"id": "newli", "properties": {"name": "New Line"}}
        mock_item.id = "newli"
        mock_client.crm.line_items.basic_api.create.return_value = mock_item

        result = self.runner.invoke(cli, ["lineitems", "create", "--name", "New Line", "--price", "50"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "newli"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_lineitems_update(self, mock_get_client):
        """Should update a line item."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_item = MagicMock()
        mock_item.to_dict.return_value = {"id": "li1", "properties": {"quantity": "5"}}
        mock_client.crm.line_items.basic_api.update.return_value = mock_item

        result = self.runner.invoke(cli, ["lineitems", "update", "li1", "--props", "quantity=5"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["properties"]["quantity"] == "5"

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_lineitems_delete(self, mock_get_client):
        """Should delete a line item."""
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["lineitems", "delete", "li1", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "lineitem"


class TestBatchCreateCommand:
    """Tests for batch create command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_batch_create_contacts(self, mock_get_client):
        """Should create multiple contacts from JSON file."""
        import tempfile

        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_contact = MagicMock()
        mock_contact.to_dict.return_value = {"id": "123", "properties": {"email": "a@test.com"}}
        mock_client.crm.contacts.batch_api.create.return_value = MagicMock(
            results=[mock_contact]
        )

        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            f.write('[{"email": "a@test.com"}]')
            temp_path = f.name

        try:
            result = self.runner.invoke(cli, ["batch", "create", "contacts", temp_path])

            assert result.exit_code == 0
            data = json.loads(result.output)
            assert data["created"] == 1
            assert "results" in data
        finally:
            import os
            os.unlink(temp_path)


class TestExportCsvCommand:
    """Tests for CSV export command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_export_csv_contacts(self, mock_get_client):
        """Should export contacts to CSV."""
        import tempfile
        import os

        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_contact = MagicMock()
        mock_contact.id = "123"
        mock_contact.properties = {"email": "test@test.com", "firstname": "Test"}
        mock_response = MagicMock()
        mock_response.results = [mock_contact]
        mock_response.paging = None
        mock_client.crm.contacts.basic_api.get_page.return_value = mock_response

        with tempfile.TemporaryDirectory() as tmpdir:
            output_file = os.path.join(tmpdir, "contacts.csv")
            result = self.runner.invoke(cli, ["export", "csv", "contacts", output_file])

            assert result.exit_code == 0
            data = json.loads(result.output)
            assert data["exported"] is True
            assert data["records"] == 1
            assert os.path.exists(output_file)


class TestImportCsvCommand:
    """Tests for CSV import command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_import_csv_dry_run(self, mock_get_client):
        """Should preview CSV import with dry-run."""
        import tempfile

        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False) as f:
            f.write("email,firstname\n")
            f.write("test@test.com,Test\n")
            temp_path = f.name

        try:
            result = self.runner.invoke(cli, ["import", "csv", "contacts", temp_path, "--dry-run"])

            assert result.exit_code == 0
            data = json.loads(result.output)
            assert data["dry_run"] is True
            assert data["records_to_import"] == 1
        finally:
            import os
            os.unlink(temp_path)

    @patch("ruffly_utils.hubspot.hs_utils.get_client")
    def test_import_csv_contacts(self, mock_get_client):
        """Should import contacts from CSV."""
        import tempfile

        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        mock_contact = MagicMock()
        mock_contact.to_dict.return_value = {"id": "123"}
        mock_client.crm.contacts.basic_api.create.return_value = mock_contact

        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False) as f:
            f.write("email,firstname\n")
            f.write("test@test.com,Test\n")
            temp_path = f.name

        try:
            result = self.runner.invoke(cli, ["import", "csv", "contacts", temp_path])

            assert result.exit_code == 0
            data = json.loads(result.output)
            assert data["imported"] is True
            assert data["created"] == 1
        finally:
            import os
            os.unlink(temp_path)
