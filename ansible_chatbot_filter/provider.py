"""
Registration shim for inline::lightspeed_inline_agent as a responses provider.

ogx 1.2.5+ removed Api.agents, so the external-provider YAML registered under
inline/agents/ can no longer be loaded. This module uses the `module:` mechanism
to re-register the provider under Api.responses, with ToolsFilter support
implemented directly using ogx_api (no llama_stack dependency).

ogx's distribution loader imports this module at startup and calls
get_provider_spec(). The returned InlineProviderSpec points back to THIS package
(ansible_chatbot_filter) so ogx calls get_provider_impl() from __init__.py when
it instantiates the provider.
"""

from ogx_api import Api, InlineProviderSpec


def get_provider_spec() -> InlineProviderSpec:
    return InlineProviderSpec(
        api=Api.responses,
        provider_type="inline::lightspeed_inline_agent",
        module="ansible_chatbot_filter",
        config_class="ansible_chatbot_filter.config.ToolsFilterImplConfig",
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
        optional_api_dependencies=[Api.skills],
        pip_packages=[],
    )
