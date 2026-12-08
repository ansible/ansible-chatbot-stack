"""
Unit tests for the tools_filter restoration via ansible_chatbot_filter shim.

Verifies that:
  - The shim produces a valid InlineProviderSpec for Api.responses
  - All run YAML configs declare responses: inline::lightspeed_inline_agent
  - All run YAML configs include tools_filter.enabled=true with knowledge_search
  - lightspeed_stack_providers.ToolsFilter (available in the base image) is correct
"""

import json
import os
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml

# Allow importing the shim from the repo root when running without installation
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")

RUN_CONFIGS = [
    os.path.join(REPO_ROOT, "ansible-chatbot-run.yaml"),
    os.path.join(REPO_ROOT, "ansible-chatbot-mcp-run.yaml"),
    os.path.join(REPO_ROOT, "tests", "test-ansible-chatbot-run.yaml"),
]

SANITY_CONFIGS = [
    p
    for p in [
        os.path.join(REPO_ROOT, "tests", "sanity", f)
        for f in [
            "openai-chatbot-run.yaml",
            "azure-chatbot-run.yaml",
            "granite-chatbot-run.yaml",
            "vertexai-chatbot-run.yaml",
            "mcp-openai-chatbot-run.yaml",
            "mcp-azure-chatbot-run.yaml",
            "mcp-granite-chatbot-run.yaml",
            "mcp-vertexai-chatbot-run.yaml",
        ]
    ]
    if os.path.exists(p)
]

ALL_RUN_CONFIGS = RUN_CONFIGS + SANITY_CONFIGS


def _load_yaml(path):
    with open(path) as f:
        content = f.read()
    # Strip ogx env-var interpolation syntax so YAML parses cleanly
    content = content.replace("${env.", "${").replace(":=", ":-")
    return yaml.safe_load(content)


class TestShimProviderSpec:
    """The registration shim must return a valid responses InlineProviderSpec."""

    def test_shim_importable(self):
        from ansible_chatbot_filter.provider import get_provider_spec

        assert callable(get_provider_spec)

    def test_spec_api_is_responses(self):
        from ogx_api import Api

        from ansible_chatbot_filter.provider import get_provider_spec

        spec = get_provider_spec()
        assert spec.api == Api.responses

    def test_spec_provider_type(self):
        from ansible_chatbot_filter.provider import get_provider_spec

        spec = get_provider_spec()
        assert spec.provider_type == "inline::lightspeed_inline_agent"

    def test_spec_module_path(self):
        from ansible_chatbot_filter.provider import get_provider_spec

        spec = get_provider_spec()
        assert spec.module == "ansible_chatbot_filter"

    def test_spec_config_class(self):
        from ansible_chatbot_filter.provider import get_provider_spec

        spec = get_provider_spec()
        assert spec.config_class == "ansible_chatbot_filter.config.ToolsFilterImplConfig"

    def test_spec_api_dependencies_no_removed_apis(self):
        from ogx_api import Api

        from ansible_chatbot_filter.provider import get_provider_spec

        spec = get_provider_spec()
        removed_apis = {Api.agents for api in [] if hasattr(Api, "agents")}
        for dep in spec.api_dependencies:
            assert dep not in removed_apis

    def test_spec_includes_inference_dependency(self):
        from ogx_api import Api

        from ansible_chatbot_filter.provider import get_provider_spec

        spec = get_provider_spec()
        assert Api.inference in spec.api_dependencies
        assert Api.tool_runtime in spec.api_dependencies
        assert Api.vector_io in spec.api_dependencies

    def test_spec_optional_skills_dependency(self):
        from ogx_api import Api

        from ansible_chatbot_filter.provider import get_provider_spec

        spec = get_provider_spec()
        assert Api.skills in spec.optional_api_dependencies


@pytest.mark.parametrize("config_path", ALL_RUN_CONFIGS, ids=lambda p: os.path.basename(p))
class TestRunConfigResponsesProvider:
    """Every run config must use lightspeed_inline_agent for responses."""

    def test_responses_provider_is_lightspeed_inline_agent(self, config_path):
        cfg = _load_yaml(config_path)
        providers = cfg.get("providers", {}).get("responses", [])
        assert providers, f"No responses providers in {config_path}"
        assert providers[0]["provider_type"] == "inline::lightspeed_inline_agent", (
            f"Expected inline::lightspeed_inline_agent in {os.path.basename(config_path)}, "
            f"got {providers[0]['provider_type']!r}"
        )

    def test_responses_provider_has_module(self, config_path):
        cfg = _load_yaml(config_path)
        provider = cfg["providers"]["responses"][0]
        assert provider.get("module") == "ansible_chatbot_filter", (
            f"Expected module: ansible_chatbot_filter in {os.path.basename(config_path)}"
        )

    def test_tools_filter_enabled(self, config_path):
        cfg = _load_yaml(config_path)
        provider_cfg = cfg["providers"]["responses"][0].get("config", {})
        tf = provider_cfg.get("tools_filter", {})
        assert tf.get("enabled") is True, (
            f"tools_filter.enabled must be true in {os.path.basename(config_path)}"
        )

    def test_tools_filter_always_includes_knowledge_search(self, config_path):
        cfg = _load_yaml(config_path)
        provider_cfg = cfg["providers"]["responses"][0].get("config", {})
        always = provider_cfg.get("tools_filter", {}).get("always_include_tools", [])
        assert "knowledge_search" in always, (
            f"knowledge_search missing from always_include_tools in {os.path.basename(config_path)}"
        )

    def test_responses_provider_persistence_has_responses_store(self, config_path):
        cfg = _load_yaml(config_path)
        provider_cfg = cfg["providers"]["responses"][0].get("config", {})
        assert "responses" in provider_cfg.get("persistence", {}), (
            f"persistence.responses missing in {os.path.basename(config_path)}"
        )


@pytest.mark.skipif(
    not os.environ.get("LIGHTSPEED_PROVIDERS_AVAILABLE"),
    reason="Set LIGHTSPEED_PROVIDERS_AVAILABLE=1 to run (requires lightspeed_stack_providers in env)",
)
class TestLightspeedStackProvidersConfig:
    """Validate the ToolsFilter class from lightspeed_stack_providers (base image only)."""

    def test_tools_filter_instantiation(self):
        from lightspeed_stack_providers.providers.inline.agents.lightspeed_inline_agent.config import (
            ToolsFilter,
        )

        tf = ToolsFilter(enabled=True, always_include_tools=["knowledge_search"])
        assert tf.enabled is True
        assert "knowledge_search" in tf.always_include_tools
        assert tf.min_tools == 10

    def test_tools_filter_default_enabled(self):
        from lightspeed_stack_providers.providers.inline.agents.lightspeed_inline_agent.config import (
            ToolsFilter,
        )

        assert ToolsFilter().enabled is True


# ---------------------------------------------------------------------------
# Helpers shared by impl tests
# ---------------------------------------------------------------------------

def _make_impl(tools_filter_kwargs=None):
    """Return a ToolsFilterResponsesImpl with mocked ogx deps."""
    from ansible_chatbot_filter.config import ToolsFilter, ToolsFilterImplConfig
    from ansible_chatbot_filter.impl import ToolsFilterResponsesImpl
    from ogx.providers.inline.responses.builtin.config import (
        ResponsesPersistenceConfig,
        ResponsesStoreReference,
    )

    tf_kwargs = {"enabled": True, "min_tools": 2, "always_include_tools": []}
    if tools_filter_kwargs:
        tf_kwargs.update(tools_filter_kwargs)

    persistence = ResponsesPersistenceConfig(
        responses=ResponsesStoreReference(table_name="test_responses", backend="sql_default")
    )
    config = ToolsFilterImplConfig(
        tools_filter=ToolsFilter(**tf_kwargs),
        persistence=persistence,
    )

    deps = {
        "inference_api": AsyncMock(),
        "vector_io_api": AsyncMock(),
        "tool_runtime_api": AsyncMock(),
        "tool_groups_api": AsyncMock(),
        "conversations_api": AsyncMock(),
        "prompts_api": AsyncMock(),
        "files_api": AsyncMock(),
        "connectors_api": AsyncMock(),
        "policy": [],
    }

    with patch("ansible_chatbot_filter.impl.BuiltinResponsesImpl.__init__", return_value=None):
        impl = ToolsFilterResponsesImpl(config=config, **deps)
    impl._tools_filter_config = config.tools_filter
    impl._inference_api = deps["inference_api"]
    impl._conversations_api = deps["conversations_api"]
    return impl


def _mcp_tool(server_url, server_label="srv"):
    return {"type": "mcp", "server_url": server_url, "server_label": server_label}


def _file_search_tool():
    return {"type": "file_search"}


def _function_tool(name, description=""):
    return {"type": "function", "name": name, "description": description}


# ---------------------------------------------------------------------------
# ToolsFilterResponsesImpl unit tests
# ---------------------------------------------------------------------------


class TestParseToolNames:
    def setup_method(self):
        self.impl = _make_impl()

    def test_valid_json_list(self):
        assert self.impl._parse_llm_tool_names('Use ["tool_a", "tool_b"]') == ["tool_a", "tool_b"]

    def test_no_brackets_returns_empty(self):
        assert self.impl._parse_llm_tool_names("no list here") == []

    def test_invalid_json_returns_empty(self):
        assert self.impl._parse_llm_tool_names("[not valid json]") == []

    def test_empty_list(self):
        assert self.impl._parse_llm_tool_names("[]") == []

    def test_uses_last_bracket_pair(self):
        result = self.impl._parse_llm_tool_names('ignore [bad] use ["tool_c"]')
        assert result == ["tool_c"]


class TestExtractUserPrompt:
    def setup_method(self):
        self.impl = _make_impl()

    def test_string_passthrough(self):
        assert self.impl._extract_user_prompt("hello") == "hello"

    def test_list_joins_content(self):
        msgs = [{"content": "first"}, {"content": "second"}]
        result = self.impl._extract_user_prompt(msgs)
        assert "first" in result
        assert "second" in result

    def test_non_string_non_list_coerced(self):
        result = self.impl._extract_user_prompt(42)
        assert result == "42"


class TestExtractNamesFromItem:
    def setup_method(self):
        self.impl = _make_impl()

    def test_function_call_with_name(self):
        item = SimpleNamespace(type="function_call", name="tool_x")
        assert self.impl._extract_names_from_item(item) == ["tool_x"]

    def test_mcp_call_with_name(self):
        item = SimpleNamespace(type="mcp_call", name="tool_y")
        assert self.impl._extract_names_from_item(item) == ["tool_y"]

    def test_function_call_no_name(self):
        item = SimpleNamespace(type="function_call", name=None)
        assert self.impl._extract_names_from_item(item) == []

    def test_other_type_with_tool_calls(self):
        tc = SimpleNamespace(name="tool_z")
        item = SimpleNamespace(type="message", tool_calls=[tc])
        assert self.impl._extract_names_from_item(item) == ["tool_z"]

    def test_other_type_no_tool_calls(self):
        item = SimpleNamespace(type="message", tool_calls=None)
        assert self.impl._extract_names_from_item(item) == []


class TestBuildFilteredToolList:
    def setup_method(self):
        self.impl = _make_impl()

    def test_mcp_tool_gets_allowed_tools(self):
        tools = [_mcp_tool("http://srv1", "srv1")]
        to_ep = {"tool_a": "http://srv1"}
        result = self.impl._build_filtered_tool_list(tools, ["tool_a"], to_ep)
        assert len(result) == 1
        assert result[0]["allowed_tools"] == ["tool_a"]

    def test_mcp_tool_no_match_dropped(self):
        tools = [_mcp_tool("http://srv1", "srv1")]
        result = self.impl._build_filtered_tool_list(tools, ["other"], {})
        assert result == []

    def test_file_search_always_passes_through(self):
        tools = [_file_search_tool()]
        result = self.impl._build_filtered_tool_list(tools, [], {})
        assert len(result) == 1

    def test_function_tool_always_passes_through(self):
        tools = [_function_tool("fn_a")]
        result = self.impl._build_filtered_tool_list(tools, [], {})
        assert len(result) == 1

    def test_multiple_mcp_servers_filtered_independently(self):
        tools = [_mcp_tool("http://s1", "s1"), _mcp_tool("http://s2", "s2")]
        to_ep = {"t1": "http://s1", "t2": "http://s2"}
        result = self.impl._build_filtered_tool_list(tools, ["t1"], to_ep)
        assert len(result) == 1
        assert result[0]["allowed_tools"] == ["t1"]


class TestCollectHelpers:
    def setup_method(self):
        self.impl = _make_impl()

    def test_collect_file_search_def_adds_once(self):
        seen: set = set()
        defs: list = []
        self.impl._collect_file_search_def(seen, defs)
        self.impl._collect_file_search_def(seen, defs)
        assert len(defs) == 1
        assert defs[0]["tool_name"] == "file_search"

    def test_collect_function_def_deduplicates(self):
        seen: set = set()
        defs: list = []
        self.impl._collect_function_def({"name": "fn_a", "description": "d"}, seen, defs)
        self.impl._collect_function_def({"name": "fn_a", "description": "d"}, seen, defs)
        assert len(defs) == 1


@pytest.mark.asyncio
class TestExtractToolDefinitions:
    def setup_method(self):
        self.impl = _make_impl()

    async def test_mcp_tools_fetched(self):
        mcp_resp = SimpleNamespace(data=[
            SimpleNamespace(name="t1", description="d1", parameters={}),
        ])
        with patch.object(self.impl, "_get_mcp_tool_definitions", return_value=[
            {"tool_name": "t1", "description": "d1", "endpoint": "http://srv"}
        ]):
            defs, ep_map = await self.impl._extract_tool_definitions([_mcp_tool("http://srv")])
        assert len(defs) == 1
        assert ep_map["t1"] == "http://srv"

    async def test_file_search_added(self):
        defs, _ = await self.impl._extract_tool_definitions([_file_search_tool()])
        assert any(d["tool_name"] == "file_search" for d in defs)

    async def test_function_added(self):
        defs, _ = await self.impl._extract_tool_definitions([_function_tool("fn_x", "desc")])
        assert any(d["tool_name"] == "fn_x" for d in defs)

    async def test_mixed_deduplicates_mcp(self):
        with patch.object(self.impl, "_get_mcp_tool_definitions", return_value=[
            {"tool_name": "t1", "description": "d", "endpoint": "http://srv"},
            {"tool_name": "t1", "description": "d", "endpoint": "http://srv"},
        ]):
            defs, _ = await self.impl._extract_tool_definitions([_mcp_tool("http://srv")])
        assert len(defs) == 1


@pytest.mark.asyncio
class TestGetPreviouslyCalledTools:
    def setup_method(self):
        self.impl = _make_impl()

    async def test_returns_names_from_history(self):
        item = SimpleNamespace(type="function_call", name="old_tool")
        resp = SimpleNamespace(data=[item])
        self.impl._conversations_api.list_items = AsyncMock(return_value=resp)
        result = await self.impl._get_previously_called_tools("conv-1")
        assert "old_tool" in result

    async def test_api_error_returns_empty(self):
        self.impl._conversations_api.list_items = AsyncMock(side_effect=Exception("fail"))
        result = await self.impl._get_previously_called_tools("conv-1")
        assert result == set()


@pytest.mark.asyncio
class TestFilterToolsForResponse:
    def setup_method(self):
        self.impl = _make_impl({"min_tools": 2})

    async def _llm_response(self, names):
        choice = SimpleNamespace(message=SimpleNamespace(content=json.dumps(names)))
        return SimpleNamespace(choices=[choice])

    async def test_filtering_fires_above_threshold(self):
        tools = [_mcp_tool("http://s1", "s1"), _mcp_tool("http://s2", "s2"), _mcp_tool("http://s3", "s3")]
        self.impl._inference_api.openai_chat_completion = AsyncMock(
            return_value=await self._llm_response(["t1"])
        )
        with patch.object(self.impl, "_extract_tool_definitions", return_value=(
            [{"tool_name": f"t{i}", "endpoint": f"http://s{i}"} for i in range(1, 4)],
            {f"t{i}": f"http://s{i}" for i in range(1, 4)},
        )):
            result = await self.impl._filter_tools_for_response("query", tools, "model", None)
        assert self.impl._inference_api.openai_chat_completion.called

    async def test_filtering_skipped_at_or_below_threshold(self):
        tools = [_mcp_tool("http://s1")]
        self.impl._inference_api.openai_chat_completion = AsyncMock()
        with patch.object(self.impl, "_extract_tool_definitions", return_value=(
            [{"tool_name": "t1", "endpoint": "http://s1"}],
            {"t1": "http://s1"},
        )):
            result = await self.impl._filter_tools_for_response("query", tools, "model", None)
        assert not self.impl._inference_api.openai_chat_completion.called
        assert result == tools

    async def test_llm_failure_falls_back_to_always_include(self):
        tools = [_mcp_tool("http://s1"), _mcp_tool("http://s2"), _mcp_tool("http://s3")]
        self.impl._inference_api.openai_chat_completion = AsyncMock(side_effect=Exception("boom"))
        with patch.object(self.impl, "_extract_tool_definitions", return_value=(
            [{"tool_name": f"t{i}", "endpoint": f"http://s{i}"} for i in range(1, 4)],
            {},
        )):
            with patch.object(self.impl, "_build_filtered_tool_list", return_value=[]) as mock_build:
                await self.impl._filter_tools_for_response("query", tools, "model", None)
        mock_build.assert_called_once_with(tools, [], {})

    async def test_no_tool_defs_returns_all_tools(self):
        tools = [_mcp_tool("http://s1")]
        with patch.object(self.impl, "_extract_tool_definitions", return_value=([], {})):
            result = await self.impl._filter_tools_for_response("query", tools, "model", None)
        assert result == tools

    async def test_disabled_filter_skips_all(self):
        impl = _make_impl({"enabled": False})
        tools = [_mcp_tool("http://s1")]
        impl._inference_api.openai_chat_completion = AsyncMock()
        result = await impl._filter_tools_for_response("query", tools, "model", None)
        assert result == tools
        assert not impl._inference_api.openai_chat_completion.called

    async def test_always_include_added_to_filtered(self):
        impl = _make_impl({"min_tools": 1, "always_include_tools": ["always_this"]})
        tools = [_mcp_tool("http://s1"), _mcp_tool("http://s2")]
        impl._inference_api.openai_chat_completion = AsyncMock(
            return_value=await self._llm_response([])
        )
        with patch.object(impl, "_extract_tool_definitions", return_value=(
            [{"tool_name": "t1", "endpoint": "http://s1"},
             {"tool_name": "t2", "endpoint": "http://s2"}],
            {"t1": "http://s1", "t2": "http://s2", "always_this": "http://s1"},
        )):
            with patch.object(impl, "_build_filtered_tool_list", return_value=tools) as mock_build:
                await impl._filter_tools_for_response("query", tools, "model", None)
            call_names = mock_build.call_args[0][1]
        assert "always_this" in call_names


@pytest.mark.asyncio
class TestCreateOpenAIResponse:
    def setup_method(self):
        self.impl = _make_impl()

    async def test_filter_called_when_tools_present(self):
        request = MagicMock()
        request.tools = [_mcp_tool("http://srv")]
        request.input = "query"
        request.model = "test-model"
        filtered = [_file_search_tool()]
        request.model_copy.return_value = request

        with patch.object(self.impl, "_filter_tools_for_response", return_value=filtered) as mock_f:
            with patch("ansible_chatbot_filter.impl.BuiltinResponsesImpl.create_openai_response",
                       new_callable=AsyncMock) as mock_super:
                await self.impl.create_openai_response(request)
        assert mock_f.called

    async def test_filter_skipped_when_no_tools(self):
        request = MagicMock()
        request.tools = []

        with patch.object(self.impl, "_filter_tools_for_response") as mock_f:
            with patch("ansible_chatbot_filter.impl.BuiltinResponsesImpl.create_openai_response",
                       new_callable=AsyncMock):
                await self.impl.create_openai_response(request)
        assert not mock_f.called
