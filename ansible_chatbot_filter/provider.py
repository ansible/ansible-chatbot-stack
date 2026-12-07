"""
Registration shim for inline::lightspeed_inline_agent as a responses provider.

The lightspeed_stack_providers package is bundled in the base image
(quay.io/lightspeed-core/lightspeed-stack) but its external-provider YAML is
registered under inline/agents/ — an API that ogx 1.2.5+ no longer supports.

This module bridges the gap: ogx's `module:` mechanism imports it and calls
get_provider_spec(), which re-registers the same provider under Api.responses.
"""

from ogx_api import Api, InlineProviderSpec


def get_provider_spec() -> InlineProviderSpec:
    return InlineProviderSpec(
        api=Api.responses,
        provider_type="inline::lightspeed_inline_agent",
        module="lightspeed_stack_providers.providers.inline.agents.lightspeed_inline_agent",
        config_class="lightspeed_stack_providers.providers.inline.agents.lightspeed_inline_agent.config.LightspeedAgentsImplConfig",
        api_dependencies=[
            Api.inference,
            Api.vector_io,
            Api.tool_runtime,
            Api.tool_groups,
            Api.conversations,
            Api.prompts,
            Api.files,
            Api.connectors,
        ],
        pip_packages=[],
    )
