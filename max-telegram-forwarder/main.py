import asyncio
import logging

from aiogram import Bot as TgBot
from maxapi import Bot as MaxBot, Dispatcher

from config import Config
from forwarder import setup_dispatcher

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger(__name__)


async def main() -> None:
    cfg = Config()

    max_bot = MaxBot(cfg.max_bot_token)
    tg_bot = TgBot(token=cfg.telegram_bot_token)
    dp = Dispatcher()

    setup_dispatcher(dp, tg_bot, cfg)

    log.info("MAX → Telegram forwarder started")
    if cfg.max_chat_id:
        log.info("Listening to MAX chat: %s", cfg.max_chat_id)
    else:
        log.info("Listening to ALL MAX chats (MAX_CHAT_ID not set)")
    log.info("Forwarding to Telegram chat: %s", cfg.telegram_chat_id)

    try:
        # Remove any previously registered webhook so polling works
        await max_bot.delete_webhook()
        await dp.start_polling(max_bot)
    finally:
        await tg_bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
