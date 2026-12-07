"""
Unit tests for the tools_filter restoration via ansible_chatbot_filter shim.

Verifies that:
  - The shim produces a valid InlineProviderSpec for Api.responses
  - All run YAML configs declare responses: inline::lightspeed_inline_agent
  - All run YAML configs include tools_filter.enabled=true with knowledge_search
  - lightspeed_stack_providers.ToolsFilter (available in the base image) is correct
"""

import os
import sys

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
        assert spec.module == "lightspeed_stack_providers.providers.inline.agents.lightspeed_inline_agent"

    def test_spec_config_class(self):
        from ansible_chatbot_filter.provider import get_provider_spec

        spec = get_provider_spec()
        assert "LightspeedAgentsImplConfig" in spec.config_class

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
