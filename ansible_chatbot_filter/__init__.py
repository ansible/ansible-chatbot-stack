"""
ansible_chatbot_filter — ogx responses provider with LLM-based tool filtering.

ogx calls get_provider_impl() from this module (the `module:` field in the
InlineProviderSpec returned by provider.get_provider_spec()) to instantiate the
provider at startup.
"""

from typing import Any

from ogx.core.datatypes import AccessRule, Api

from .config import ToolsFilterImplConfig
from .impl import ToolsFilterResponsesImpl


async def get_provider_impl(
    config: ToolsFilterImplConfig,
    deps: dict[Api, Any],
    policy: list[AccessRule],
) -> ToolsFilterResponsesImpl:
    impl = ToolsFilterResponsesImpl(
        config=config,
        inference_api=deps[Api.inference],
        vector_io_api=deps[Api.vector_io],
        tool_runtime_api=deps[Api.tool_runtime],
        tool_groups_api=deps[Api.tool_groups],
        conversations_api=deps[Api.conversations],
        prompts_api=deps[Api.prompts],
        files_api=deps[Api.files],
        connectors_api=deps[Api.connectors],
        policy=policy,
        skills_api=deps.get(Api.skills),
    )
    await impl.initialize()
    return impl
