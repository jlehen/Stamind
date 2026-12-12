"""The Telegram front-end that `stamind_bot.py` runs (ARCHITECTURE.md §2). `app` holds
`ChatBot`, the process and its shared state; `runner` runs a CLI subprocess for a chat;
`replies` sends its output back; `messages` answers what the athlete typed, `callbacks` what
they tapped; `scheduler` fires unasked. `routing` (what a message means) and `keyboards`
(what the bot draws, how a tap reads back) are data and pure functions.

This file stays a docstring: `sm bot route` imports `routing`, which runs this file, so
`ChatBot` assembled here would load the whole front-end. `telegram_api` alone names
python-telegram-bot, inside each function, so importing this package loads no telegram code
(`tests/test_layering.py`).
"""
