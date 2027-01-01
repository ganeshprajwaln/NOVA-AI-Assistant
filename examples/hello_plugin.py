"""Example drop-in plugin for N.O.V.A.

Copy this file into %LOCALAPPDATA%\\Jarvis\\plugins\\ and say "reload plugins".
"""

import random

TOOLS = [
    {
        "name": "coin_flip",
        "description": "Flip a fair coin and return heads or tails.",
        "parameters": {"type": "object", "properties": {}},
        "handler": lambda: random.choice(["Heads, sir.", "Tails, sir."]),
    },
    {
        "name": "roll_dice",
        "description": "Roll a dice with N sides (default 6).",
        "parameters": {
            "type": "object",
            "properties": {
                "sides": {"type": "integer", "description": "Number of sides (default 6)."}
            },
        },
        "handler": lambda sides=6: f"You rolled a {random.randint(1, max(2, int(sides)))}, sir.",
    },
]
