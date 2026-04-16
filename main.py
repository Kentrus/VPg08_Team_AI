"""
Точка входа — MAX messenger бот: AI-помощник для команды.

Архитектура:
    pipelines/   — 3 Haystack Pipeline (indexing, query, summarization)
    bot/         — обработчики MAX + буфер прослушивания
"""

import asyncio
import logging

from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("aiohttp").setLevel(logging.WARNING)

logger = logging.getLogger("main")

from bot.handlers import bot, dp


async def main():
    logger.info("=" * 60)
    logger.info("Запуск MAX бота: AI-помощник для команды")
    logger.info("=" * 60)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
