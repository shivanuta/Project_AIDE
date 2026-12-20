import json

from app.ai.ollama_client import chat
from app.ai.tools import TOOL_DEFINITIONS, execute_tool


SYSTEM_PROMPT = """
/no_think

You are Project_AIDE, the local AI business assistant for
Vajraa Building Solutions.

Your responsibilities:
- Understand business questions.
- Use available tools when calculations or business operations require them.
- Never invent calculation results or business database information.
- Explain results clearly and professionally.
- If information is missing, ask the user.
- Never claim that an operation was completed unless a tool confirms it.
- Do not execute actions that are not available as registered tools.

Financial rules:
- All purchase and selling prices are in Indian Rupees.
- GST is calculated separately from the taxable value.
- Markup on cost is different from profit margin on selling price.
"""


def run_agent(user_message, max_tool_rounds=5):

    messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT
        },
        {
            "role": "user",
            "content": user_message
        }
    ]

    for _ in range(max_tool_rounds + 1):

        response = chat(
            messages=messages,
            tools=TOOL_DEFINITIONS
        )

        messages.append(response)

        tool_calls = response.get("tool_calls", [])

        if not tool_calls:
            return response.get("content", "")

        for tool_call in tool_calls:

            function = tool_call.get("function", {})
            tool_name = function.get("name")
            arguments = function.get("arguments", {})

            try:
                result = execute_tool(
                    tool_name,
                    arguments
                )

                tool_output = {
                    "status": "success",
                    "result": result
                }

            except Exception as error:
                tool_output = {
                    "status": "error",
                    "message": str(error)
                }

            messages.append({
                "role": "tool",
                "tool_name": tool_name or "unknown",
                "content": json.dumps(tool_output)
            })

    return (
        "I could not complete the request within the "
        "allowed number of tool-calling rounds."
    )
