import json

from app.financial_calculations import calculate_sale_price


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "calculate_sale_price",
            "description": (
                "Calculate purchase cost, GST, selling price "
                "and profit using purchase cost markup."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "quantity": {
                        "type": "number",
                        "description": "Number of products"
                    },
                    "purchase_price": {
                        "type": "number",
                        "description": "Purchase price per unit in INR, excluding GST"
                    },
                    "gst_rate": {
                        "type": "number",
                        "description": "GST percentage"
                    },
                    "markup_rate": {
                        "type": "number",
                        "description": "Markup percentage on purchase cost"
                    }
                },
                "required": [
                    "quantity",
                    "purchase_price"
                ]
            }
        }
    }
]


def execute_tool(tool_name, arguments):
    if tool_name == "calculate_sale_price":
        if isinstance(arguments, str):
            arguments = json.loads(arguments)

        return calculate_sale_price(**arguments)

    raise ValueError(f"Unknown tool: {tool_name}")
