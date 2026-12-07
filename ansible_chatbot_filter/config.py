"""Config classes for the ToolsFilter responses provider."""

from typing import Optional

from ogx.core.storage.datatypes import KVStoreReference
from ogx.providers.inline.responses.builtin.config import BuiltinResponsesImplConfig
from pydantic import BaseModel, Field, model_validator

DEFAULT_SYSTEM_PROMPT = """
You are an intelligent assistant that helps filter a list of available tools based on a user's prompt.
The tools will be used at later stage for tool calling with the same User Prompt.
Each tool is provided with its "tool_name" and a "description".
Your task is to identify which tools are relevant to the user's prompt by considering both the tool_name and description.
Return only the 'tool_name' of the relevant tools as a JSON list of strings.
If no tools are relevant, return an empty JSON list.

Example 1:
Tools List:
    [
        {"tool_name": "create_user", "description": "create a user and return the new user information"},
        {"tool_name": "delete_user", "description": "delete the supplied user"},
        {"tool_name": "read_user_data", "description": "read a user data"}
    ]
User Prompt: "get user information"
Relevant Tools (JSON list):
    [
        "read_user_data"
    ]

Example 2:
Tools List:
    [
        {"tool_name": "jobs_list", "description": "List Jobs"},
        {"tool_name": "workflow_jobs_list", "description": "List workflow Jobs"},
        {"tool_name": "read_user_data", "description": "read a user data"}
    ]
User Prompt: "get jobs list"
Relevant Tools (JSON list):
    [
        "jobs_list",
        "workflow_jobs_list"
    ]
"""


class AgentStatePersistenceConfig(BaseModel):
    namespace: str = "agents_state"
    backend: str = "kv_default"


class ToolsFilter(BaseModel):
    model_id: Optional[str] = None
    enabled: Optional[bool] = True
    min_tools: Optional[int] = 10
    always_include_tools: Optional[list[str]] = Field(default_factory=list)
    system_prompt: str = DEFAULT_SYSTEM_PROMPT

    @model_validator(mode="after")
    def _set_default_system_prompt(self) -> "ToolsFilter":
        if not self.system_prompt:
            self.system_prompt = DEFAULT_SYSTEM_PROMPT
        return self


class ToolsFilterImplConfig(BuiltinResponsesImplConfig):
    """Extends BuiltinResponsesImplConfig with tool filtering support."""

    tools_filter: Optional[ToolsFilter] = Field(default_factory=ToolsFilter)
    # agent_state is accepted but ignored — BuiltinResponsesImpl does not need it
    agent_state: Optional[AgentStatePersistenceConfig] = None

    model_config = {"extra": "ignore"}
