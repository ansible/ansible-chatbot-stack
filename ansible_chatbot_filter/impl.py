"""
ToolsFilterResponsesImpl — BuiltinResponsesImpl with pre-call MCP tool filtering.

Ported from lightspeed_stack_providers.providers.inline.agents.lightspeed_inline_agent.agents
using ogx_api equivalents (no llama_stack dependency).

When more tools are configured than the LLM can accept (vLLM cap: 128), the
filter makes one cheap LLM call to pick the most relevant tools before the main
response call. knowledge_search is always included.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ogx.core.datatypes import AccessRule
from ogx.providers.inline.responses.builtin.impl import BuiltinResponsesImpl
from ogx.providers.utils.tools.mcp import list_mcp_tools
from ogx_api import (
    Connectors,
    Conversations,
    CreateResponseRequest,
    Files,
    Inference,
    ListItemsRequest,
    OpenAIChatCompletionRequestWithExtraBody,
    OpenAIResponseObject,
    OpenAIResponseObjectStream,
    OpenAISystemMessageParam,
    OpenAIUserMessageParam,
    Prompts,
    Skills,
    ToolGroups,
    ToolRuntime,
    VectorIO,
)
from ogx_api.openai_responses import (
    OpenAIResponseInput,
    OpenAIResponseInputTool,
    OpenAIResponseInputToolMCP,
)

from .config import ToolsFilterImplConfig

logger = logging.getLogger(__name__)


class ToolsFilterResponsesImpl(BuiltinResponsesImpl):
    """
    Wraps BuiltinResponsesImpl with LLM-based tool count reduction.

    Intercepts create_openai_response to pre-filter MCP tools when their total
    count would exceed the min_tools threshold. All other Responses API methods
    delegate unchanged to the parent.
    """

    def __init__(
        self,
        config: ToolsFilterImplConfig,
        inference_api: Inference,
        vector_io_api: VectorIO,
        tool_runtime_api: ToolRuntime,
        tool_groups_api: ToolGroups,
        conversations_api: Conversations,
        prompts_api: Prompts,
        files_api: Files,
        connectors_api: Connectors,
        policy: list[AccessRule],
        skills_api: Skills | None = None,
    ) -> None:
        self._tools_filter_config = config.tools_filter
        self._inference_api = inference_api
        self._conversations_api = conversations_api
        super().__init__(
            config=config,
            inference_api=inference_api,
            vector_io_api=vector_io_api,
            tool_runtime_api=tool_runtime_api,
            tool_groups_api=tool_groups_api,
            conversations_api=conversations_api,
            prompts_api=prompts_api,
            files_api=files_api,
            connectors_api=connectors_api,
            policy=policy,
            skills_api=skills_api,
        )

    async def create_openai_response(
        self,
        request: CreateResponseRequest,
    ) -> OpenAIResponseObject | OpenAIResponseObjectStream:
        if (
            self._tools_filter_config
            and self._tools_filter_config.enabled
            and request.tools
        ):
            filtered_tools = await self._filter_tools_for_response(
                request.input,
                request.tools,
                request.model,
                getattr(request, "conversation", None),
            )
            request = request.model_copy(update={"tools": filtered_tools})
        return await super().create_openai_response(request)

    # ------------------------------------------------------------------
    # Tool filtering helpers (ported from lightspeed_stack_providers)
    # ------------------------------------------------------------------

    def _extract_user_prompt(self, input: str | list[OpenAIResponseInput]) -> str:
        if isinstance(input, str):
            return input
        if isinstance(input, list):
            return "\n".join(
                msg.get("content", "") if isinstance(msg, dict) else str(msg)
                for msg in input
            )
        return str(input)

    def _parse_llm_tool_names(self, content: str) -> list[str]:
        if "[" not in content or "]" not in content:
            return []
        list_str = content[content.rfind("[") : content.rfind("]") + 1]
        try:
            names = json.loads(list_str)
            logger.info("Filtered tool names from LLM: %s", names)
            return names
        except Exception:
            logger.exception("Failed to parse LLM response as JSON")
            return []

    def _build_filtered_tool_list(
        self,
        tools: list[OpenAIResponseInputTool],
        filtered_tool_names: list[str],
        tool_to_endpoint: dict[str, str],
    ) -> list[OpenAIResponseInputTool]:
        """Set allowed_tools on MCP entries; pass non-MCP tools through unchanged."""
        result: list[OpenAIResponseInputTool] = []
        for tool in tools:
            tool_dict = tool if isinstance(tool, dict) else tool.model_dump()
            if tool_dict.get("type") == "mcp":
                mcp_endpoint = tool_dict.get("server_url", "")
                server_label = tool_dict.get("server_label", "unknown")
                endpoint_tools = [
                    name
                    for name in filtered_tool_names
                    if tool_to_endpoint.get(name) == mcp_endpoint
                ]
                logger.debug(
                    "MCP server %s (%s): Setting allowed_tools=%s",
                    server_label,
                    mcp_endpoint,
                    endpoint_tools,
                )
                if endpoint_tools:
                    if isinstance(tool, dict):
                        tool["allowed_tools"] = endpoint_tools
                    else:
                        tool = tool.model_copy(update={"allowed_tools": endpoint_tools})
                    result.append(tool)
                else:
                    logger.warning(
                        "MCP server %s has no matching filtered tools — skipping",
                        server_label,
                    )
            else:
                result.append(tool)
        return result

    async def _get_mcp_tool_definitions(
        self, mcp_tool_config: dict[str, Any]
    ) -> list[dict[str, Any]]:
        server_url = mcp_tool_config.get("server_url")
        if not server_url:
            logger.warning("MCP tool config missing server_url")
            return []
        try:
            response = await list_mcp_tools(
                endpoint=server_url,
                authorization=mcp_tool_config.get("authorization"),
                headers=mcp_tool_config.get("headers"),
            )
            return [
                {
                    "tool_name": t.name,
                    "description": getattr(t, "description", "") or "",
                    "parameters": getattr(t, "parameters", {}) or {},
                    "endpoint": server_url,
                }
                for t in response.data
            ]
        except Exception as exc:
            logger.warning("Failed to list tools from MCP server %s: %s", server_url, exc)
            return [
                {
                    "tool_name": mcp_tool_config.get("server_label", "unknown"),
                    "description": "MCP server (tool listing failed)",
                    "endpoint": server_url,
                }
            ]

    async def _collect_mcp_defs(
        self,
        tool_dict: dict[str, Any],
        seen: set[str],
        tool_defs: list[dict[str, Any]],
        tool_to_endpoint: dict[str, str],
    ) -> None:
        for mcp_tool in await self._get_mcp_tool_definitions(tool_dict):
            name = mcp_tool["tool_name"]
            if name not in seen:
                seen.add(name)
                tool_defs.append(mcp_tool)
                if mcp_tool.get("endpoint"):
                    tool_to_endpoint[name] = mcp_tool["endpoint"]

    def _collect_file_search_def(
        self, seen: set[str], tool_defs: list[dict[str, Any]]
    ) -> None:
        if "file_search" not in seen:
            seen.add("file_search")
            tool_defs.append({"tool_name": "file_search", "description": "Search the knowledge base"})

    def _collect_function_def(
        self, tool_dict: dict[str, Any], seen: set[str], tool_defs: list[dict[str, Any]]
    ) -> None:
        name = tool_dict.get("name", "unknown_function")
        if name not in seen:
            seen.add(name)
            tool_defs.append({"tool_name": name, "description": tool_dict.get("description", "")})

    async def _extract_tool_definitions(
        self, tools: list[OpenAIResponseInputTool]
    ) -> tuple[list[dict[str, Any]], dict[str, str]]:
        tool_defs: list[dict[str, Any]] = []
        seen: set[str] = set()
        tool_to_endpoint: dict[str, str] = {}

        for tool in tools:
            tool_dict = tool if isinstance(tool, dict) else tool.model_dump()
            tool_type = tool_dict.get("type")
            if tool_type == "mcp":
                await self._collect_mcp_defs(tool_dict, seen, tool_defs, tool_to_endpoint)
            elif tool_type == "file_search":
                self._collect_file_search_def(seen, tool_defs)
            elif tool_type == "function":
                self._collect_function_def(tool_dict, seen, tool_defs)

        logger.info("Extracted %d unique tool definitions", len(tool_defs))
        return tool_defs, tool_to_endpoint

    def _extract_names_from_item(self, item: Any) -> list[str]:
        item_type = getattr(item, "type", None)
        if item_type in ("function_call", "mcp_call", "mcp_approval_request"):
            name = getattr(item, "name", None)
            return [name] if name else []
        return [tc.name for tc in (getattr(item, "tool_calls", None) or []) if getattr(tc, "name", None)]

    async def _get_previously_called_tools(self, conversation_id: str) -> set[str]:
        tool_names: set[str] = set()
        try:
            items_response = await self._conversations_api.list_items(
                ListItemsRequest(conversation_id=conversation_id)
            )
            items = getattr(items_response, "data", items_response) or []
            for item in items:
                tool_names.update(self._extract_names_from_item(item))
        except Exception as exc:
            logger.warning("Failed to retrieve conversation history: %s", exc)
        return tool_names

    async def _filter_tools_for_response(
        self,
        input: str | list[OpenAIResponseInput],
        tools: list[OpenAIResponseInputTool],
        model: str,
        conversation: str | None,
    ) -> list[OpenAIResponseInputTool]:
        if not self._tools_filter_config:
            return tools

        always_included: set[str] = set(
            self._tools_filter_config.always_include_tools or []
        )

        if conversation:
            try:
                prev = await self._get_previously_called_tools(conversation)
                always_included.update(prev)
                logger.info(
                    "Always included tools (config + previously called): %s",
                    always_included,
                )
            except Exception as exc:
                logger.warning("Failed to retrieve conversation history: %s", exc)

        tool_defs, tool_to_endpoint = await self._extract_tool_definitions(tools)

        if not tool_defs:
            logger.warning("No tool definitions found for filtering")
            return tools

        min_tools = self._tools_filter_config.min_tools or 10

        if len(tool_defs) <= min_tools:
            logger.info(
                "Skipping tool filtering - %d tools (threshold: %d)",
                len(tool_defs),
                min_tools,
            )
            return tools

        logger.info(
            "Tool filtering enabled - filtering %d tools (threshold: %d)",
            len(tool_defs),
            min_tools,
        )

        user_prompt = self._extract_user_prompt(input)
        filter_model = self._tools_filter_config.model_id or model

        filter_prompt = (
            "Filter the following tools list, the list is a list of dictionaries "
            "that contain the tool name and it's corresponding description \n"
            f"Tools List:\n {tool_defs} \n"
            f'User Prompt: "{user_prompt}" \n'
            "return a JSON list of strings that correspond to the Relevant Tools, \n"
            "a strict top 10 items list is needed,\n"
            "use the tool_name and description for the correct filtering.\n"
            "return an empty list when no relevant tools found."
        )

        try:
            llm_request = OpenAIChatCompletionRequestWithExtraBody(
                model=filter_model,
                messages=[
                    OpenAISystemMessageParam(
                        role="system",
                        content=self._tools_filter_config.system_prompt,
                    ),
                    OpenAIUserMessageParam(role="user", content=filter_prompt),
                ],
                stream=False,
                temperature=0.1,
            )
            llm_response = await self._inference_api.openai_chat_completion(llm_request)
            content: str = llm_response.choices[0].message.content or ""
        except Exception:
            logger.exception("LLM tool filter call failed — falling back to always_include_tools only")
            return self._build_filtered_tool_list(tools, list(always_included), tool_to_endpoint)

        filtered_names = list(
            set(self._parse_llm_tool_names(content)) | always_included
        )

        if not filtered_names:
            logger.warning("No tools matched filtering criteria — falling back to always_include_tools only")
            return self._build_filtered_tool_list(tools, list(always_included), tool_to_endpoint)

        result = self._build_filtered_tool_list(tools, filtered_names, tool_to_endpoint)
        logger.info(
            "Filtered tools: %d removed, %d remaining",
            len(tool_defs) - len(filtered_names),
            len(filtered_names),
        )
        return result
