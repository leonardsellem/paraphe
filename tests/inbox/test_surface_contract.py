"""The published contracts: the tool surface, the served text, the destination."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from importlib.metadata import PackageNotFoundError
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from paraphe.adapters import console as console_module
from paraphe import inbox as inbox_module
from paraphe.inbox import http as http_module

Inbox = inbox_module.Inbox
TOOL_NAMES = inbox_module.TOOL_NAMES

CREATE = "test-mcp-bearer"


def _documented_tools() -> list[str]:
    text = (ROOT / "docs" / "tools.md").read_text(encoding="utf-8")
    section = text.split("## Tools", 1)[1].split("\n## ", 1)[0]
    return re.findall(r"^\| `([a-z_]+)` \|", section, flags=re.MULTILINE)


class TestPublishedContracts(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.tmpdir = Path(self._tmpdir.name)

    def _inbox(self, **kwargs: object) -> Inbox:
        inbox = Inbox(
            owner_telegram_id=999001,
            default_ttl_seconds=14400,
            floor_ttl_seconds=900,
            store_path=self.tmpdir / "inbox.sqlite",
            mcp_create_bearer=CREATE,
            **kwargs,
        )
        self.addCleanup(inbox.close)
        return inbox

    def test_a_card_stores_the_source_thread_it_was_given(self) -> None:
        # The origin is descriptive: nothing is woken from it, so the value
        # the caller sent is the value the card keeps.
        inbox = self._inbox()
        created = inbox.call_tool(
            "ask_question",
            {
                "question": "Ready?",
                "external_id": "origin",
                "source_thread": "desktop:abc",
                "decision_class": "irreversible",
            },
            bearer=CREATE,
        )
        stored = inbox._cards[created["request_id"]]
        self.assertEqual(stored.source_thread, "desktop:abc")

    def test_the_served_tools_are_exactly_the_documented_ones(self) -> None:
        documented = _documented_tools()
        self.assertEqual(sorted(TOOL_NAMES), sorted(documented))
        self.assertEqual(self._inbox().list_tools(), list(TOOL_NAMES))

    def test_every_served_tool_carries_a_description_not_just_its_name(self) -> None:
        descriptors = self._inbox().list_tool_descriptors()
        self.assertEqual([item["name"] for item in descriptors], list(TOOL_NAMES))
        for item in descriptors:
            description = item["description"]
            self.assertIsInstance(description, str)
            self.assertTrue(description.strip())
            self.assertNotEqual(description, item["name"])

    def test_the_served_text_carries_the_async_protocol(self) -> None:
        inbox = self._inbox()
        how = inbox.call_tool("how_to_use", {}, bearer=CREATE)
        self.assertIn("Record the request_id", how)
        self.assertIn("wait_seconds", how)
        self.assertIn("get_response", how)
        self.assertIn("list_unprocessed", how)
        self.assertIn("paraphe wait", how)
        descriptors = {item["name"]: item["description"] for item in inbox.list_tool_descriptors()}
        self.assertIn("request_id", descriptors["ask_question"])
        self.assertIn("get_response", descriptors["ask_question"])
        self.assertIn("drain", descriptors["get_response"].lower())
        self.assertIn("drain", descriptors["list_unprocessed"].lower())

    def test_created_at_read_contract_is_documented(self) -> None:
        for relative in (
            "docs/tools.md",
            "docs/specs/paraphe-v1.md",
            "docs/research/mcp-surface-keep-or-drop.md",
        ):
            text = (ROOT / relative).read_text(encoding="utf-8")
            for literal in (
                '"created_at":',
                "Unix epoch seconds",
                "0.0",
                "estimate",
                "never recomputed",
            ):
                with self.subTest(document=relative, literal=literal):
                    self.assertIn(literal, text)

    def test_the_served_text_says_reading_never_consumes(self) -> None:
        # A read never consumes: the agent closes with mark_processed in the same
        # run, and a listing never consumes either.
        how = self._inbox().call_tool("how_to_use", {}, bearer=CREATE)
        self.assertEqual(how.count("Reading an answer never consumes it: close it with "
                                   "mark_processed in the same run; listing answers never "
                                   "consumes them."), 1)
        # Split so the retired sentence is not itself a tree-wide grep hit.
        self.assertNotIn("An answer you have read " "is consumed", how)
        self.assertNotIn("is not consumed", how)
        self.assertNotIn("Reads do not consume answers", how)

    def test_the_served_text_teaches_provenance(self) -> None:
        inbox = self._inbox()
        how = inbox.call_tool("how_to_use", {}, bearer=CREATE)
        for token in ("runtime", "repo", "worktree", "ticket"):
            self.assertIn(token, how)
        descriptors = {item["name"]: item["description"] for item in inbox.list_tool_descriptors()}
        for tool in ("ask_question", "request_approval", "request_feedback", "update_request"):
            self.assertIn("runtime/repo/worktree/ticket", descriptors[tool])

    def test_asking_tools_declare_decision_class(self) -> None:
        schemas = {
            item["name"]: item["inputSchema"]
            for item in self._inbox().list_tool_descriptors()
        }
        asking = {"ask_question", "request_approval", "request_feedback"}
        for tool in TOOL_NAMES:
            properties = schemas[tool].get("properties", {})
            required = schemas[tool].get("required", [])
            if tool in asking:
                self.assertEqual(
                    properties.get("decision_class"),
                    {
                        "type": "string",
                        "enum": ["authority", "irreversible"],
                    },
                    tool,
                )
                self.assertIn("decision_class", required, tool)
            else:
                self.assertNotIn("decision_class", properties, tool)

    def test_the_served_text_teaches_decision_class(self) -> None:
        inbox = self._inbox()
        how = inbox.call_tool("how_to_use", {}, bearer=CREATE)
        self.assertIn("decision_class", how)
        for value in ("reversible", "irreversible", "authority"):
            self.assertIn(value, how)
        descriptors = {
            item["name"]: item["description"]
            for item in inbox.list_tool_descriptors()
        }
        for tool in ("ask_question", "request_approval", "request_feedback"):
            text = descriptors[tool]
            self.assertIn("decision_class", text)
            for value in ("reversible", "irreversible", "authority"):
                self.assertIn(value, text)
        text = (ROOT / "docs" / "tools.md").read_text(encoding="utf-8")
        declared = text.split("## Declared class", 1)[1].split("\n## ", 1)[0]
        self.assertIn("decision_class", declared)
        for value in ("reversible", "irreversible", "authority"):
            self.assertIn(value, declared)
        self.assertEqual(sorted(_documented_tools()), sorted(TOOL_NAMES))

    def test_create_and_read_tools_name_the_background_waiter(self) -> None:
        # A session that asks and ends its turn must be told the
        # tracked waiter exists; wait_seconds is a bounded read on this call,
        # never the return path after the turn.
        descriptors = {
            item["name"]: item["description"]
            for item in self._inbox().list_tool_descriptors()
        }
        for tool in ("ask_question", "request_approval", "get_response"):
            text = descriptors[tool]
            for fragment in (
                "paraphe wait <request_id>",
                "terminal(background=true, notify=true)",
                "covers only this call",
                "a 60 s read is not a return path",
            ):
                self.assertIn(fragment, text, f"{tool} must name {fragment!r}")
        for tool in ("ask_question", "request_approval"):
            self.assertNotIn(
                "to let the call park until the answer arrives", descriptors[tool]
            )

    def test_the_served_text_teaches_the_card_writing_contract(self) -> None:
        # Owner correction 2026-09-24: every card carries its origin and its
        # purpose first, and plain tap semantics. Owner correction 2026-10-02:
        # context first, in plain words, before the ask.
        inbox = self._inbox()
        how = inbox.call_tool("how_to_use", {}, bearer=CREATE).lower()
        self.assertIn("origin", how)
        self.assertIn("purpose", how)
        self.assertIn("authorise", how)
        self.assertIn("prohibitions", how)
        self.assertIn("context first", how)
        self.assertIn("plain words", how)
        self.assertIn("copy_notes", how)
        descriptors = {
            item["name"]: item["description"].lower()
            for item in inbox.list_tool_descriptors()
        }
        for tool in ("ask_question", "request_approval", "request_feedback", "update_request"):
            self.assertIn("context first", descriptors[tool])
            self.assertIn("plain words", descriptors[tool])
        for tool in ("ask_question", "request_approval", "request_feedback"):
            self.assertIn("purpose", descriptors[tool])
        for tool in ("ask_question", "request_approval"):
            self.assertIn("authorise", descriptors[tool])

    def test_update_request_teaches_the_card_writing_contract(self) -> None:
        # The revision tool served no writing rule at all before this change.
        descriptors = {
            item["name"]: item["description"]
            for item in self._inbox().list_tool_descriptors()
        }
        self.assertIn("context first", descriptors["update_request"])
        self.assertIn("plain words", descriptors["update_request"])

    def test_a_created_card_renders_its_identity_line_from_the_payload(self) -> None:
        from paraphe.adapters.telegram import render_card

        class Recorder:
            def __init__(self) -> None:
                self.sent: list[dict] = []

            def notify(self, payload: dict) -> None:
                self.sent.append(payload)

        inbox = self._inbox()
        recorder = Recorder()
        inbox._notifier = recorder
        inbox.call_tool(
            "ask_question",
            {
                "question": "Ready to deploy?",
                "external_id": "render-identity-1",
                "decision_class": "irreversible",
                "agent_name": "Hermes",
                "runtime": "Claude Code",
                "repo": "paraphe",
                "worktree": "feature-better-tg-cards",
                "ticket": "card-3119",
                "expires_in_seconds": 900,
            },
            bearer=CREATE,
        )
        text = render_card(recorder.sent[-1])
        self.assertEqual(
            text.split("\n", 1)[0],
            "Hermes · Claude Code · paraphe · feature-better-tg-cards · card-3119",
        )

    def test_the_served_text_teaches_the_reply_rule(self) -> None:
        inbox = self._inbox()
        how = inbox.call_tool("how_to_use", {}, bearer=CREATE)
        self.assertIn("reply", how)
        self.assertIn("telegram-reply", how)
        self.assertIn("re-ask", how)
        descriptors = {item["name"]: item["description"] for item in inbox.list_tool_descriptors()}
        self.assertIn("telegram-reply", descriptors["get_response"])

    def test_no_tool_answers_or_claims_a_card(self) -> None:
        for name in TOOL_NAMES:
            self.assertNotIn("answer", name.split("_"))
            self.assertNotIn("claim", name.split("_"))

    def test_the_mcp_initialize_reply_reports_the_installed_version(self) -> None:
        # The reply pinned the literal "0.1.0" while the package moved on; it
        # follows the installed distribution now, with a source-checkout fallback.
        request = {"jsonrpc": "2.0", "id": 1, "method": "initialize"}
        with mock.patch.object(http_module, "version", return_value="9.9.9") as patched:
            result = http_module._dispatch(None, request, bearer=None)
            patched.assert_called_once_with("paraphe")
        assert result is not None
        self.assertEqual(result["result"]["serverInfo"]["version"], "9.9.9")
        with mock.patch.object(http_module, "version", side_effect=PackageNotFoundError):
            result = http_module._dispatch(None, request, bearer=None)
        assert result is not None
        self.assertEqual(result["result"]["serverInfo"]["version"], "0+unknown")

    def test_the_console_destination_implements_the_two_method_contract(self) -> None:
        printed: list[str] = []
        destination = console_module.ConsoleDestination(port=8792, write=printed.append)
        destination.notify(
            {"request_id": "rid", "version": 1, "kind": "question", "question": "Ready?"}
        )
        destination.edit_and_strip("rid", 1)
        self.assertIn("rid", printed[0])
        self.assertIn("rid", printed[1])


if __name__ == "__main__":
    unittest.main()
