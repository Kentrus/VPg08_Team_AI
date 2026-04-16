"""
Обработчики MAX messenger для группового чата.

Логика:
  - Молча слушает все сообщения, сохраняет в Pinecone с метаданными автора
  - /start_listening — начать накопление буфера
  - /stop_listening — остановить, выдать резюме
  - @mention бота — ответить на вопрос по контексту
  - /help — описание возможностей
"""

import asyncio
import logging
import os

from maxapi import Bot, Dispatcher, F
from maxapi.types import BotStarted, Command, MessageCreated

from bot.listener import ListenerManager
from pipelines.pipeline_manager import PipelineManager
from pinecone_manager import PineconeManager

logger = logging.getLogger(__name__)

# ── Конфигурация ─────────────────────────────────────────────────────

BOT_USERNAME = os.getenv("BOT_USERNAME", "@id782571192082_1_bot")
BOT_NAME = os.getenv("BOT_NAME", "Learning")

# ── Инициализация ────────────────────────────────────────────────────

bot = Bot(token=os.getenv("MAX_BOT_TOKEN"))
dp = Dispatcher()

memory = PineconeManager()
pipelines = PipelineManager(memory)
listener = ListenerManager()


# ── Вспомогательные ──────────────────────────────────────────────────

def get_author_name(sender) -> str:
    if sender is None:
        return "Неизвестный"
    first = getattr(sender, "first_name", "") or ""
    last = getattr(sender, "last_name", "") or ""
    name = f"{first} {last}".strip()
    return name or getattr(sender, "username", "Неизвестный") or "Неизвестный"


def get_user_id(sender) -> str:
    if sender is None:
        return "unknown"
    return str(getattr(sender, "user_id", "unknown"))


def is_bot_mentioned(text: str) -> bool:
    """Проверяем, упомянут ли бот в сообщении."""
    text_lower = text.lower()
    return (
        BOT_USERNAME.lower() in text_lower
        or BOT_NAME.lower() in text_lower
    )


def extract_question(text: str) -> str:
    """Убираем упоминание бота из текста, оставляем вопрос."""
    result = text
    for mention in [BOT_USERNAME, BOT_NAME]:
        result = result.replace(mention, "").replace(mention.lower(), "")
    return result.strip()


# ── Команды ──────────────────────────────────────────────────────────

@dp.bot_started()
async def on_bot_started(event: BotStarted):
    await event.bot.send_message(
        chat_id=event.chat_id,
        text=(
            f"Привет! Я {BOT_NAME} — AI-помощник для команды.\n\n"
            "Что я умею:\n"
            "- Слушаю и запоминаю все сообщения в чате\n"
            "- Отвечаю на вопросы по контексту переписки\n"
            "- Подвожу итоги обсуждений\n\n"
            "Команды:\n"
            "/start_listening — начать запись обсуждения\n"
            "/stop_listening — завершить и получить резюме\n"
            "/help — справка\n\n"
            f"Чтобы задать вопрос — упомяните меня: {BOT_USERNAME}"
        ),
    )


@dp.message_created(Command("help"))
async def on_help(event: MessageCreated):
    await event.message.answer(
        f"AI-помощник команды «{BOT_NAME}»\n\n"
        "Я автоматически запоминаю все сообщения в чате.\n\n"
        "Команды:\n"
        "/start_listening — начать запись обсуждения\n"
        "/stop_listening — завершить запись и получить резюме\n"
        "/help — эта справка\n\n"
        f"Упомяните {BOT_USERNAME} + ваш вопрос — отвечу по контексту чата."
    )


@dp.message_created(Command("start_listening"))
async def on_start_listening(event: MessageCreated):
    sender = event.message.sender
    author = get_author_name(sender)
    chat_id = event.chat_id

    if listener.is_listening(chat_id):
        await event.message.answer("Запись уже идёт! Для завершения — /stop_listening")
        return

    listener.start(chat_id, author)
    await event.message.answer(
        f"Запись начата по запросу {author}.\n"
        "Пишите — я запоминаю. Для завершения — /stop_listening"
    )


@dp.message_created(Command("stop_listening"))
async def on_stop_listening(event: MessageCreated):
    chat_id = event.chat_id

    messages = listener.stop(chat_id)
    if not messages:
        await event.message.answer("Запись не была начата. Используйте /start_listening")
        return

    if len(messages) == 0:
        await event.message.answer("За время записи не было сообщений.")
        return

    await event.message.answer(
        f"Запись завершена. Собрано {len(messages)} сообщений. Анализирую..."
    )

    # Формируем текст разговора и отправляем в суммаризацию
    conversation_text = listener.format_for_summary(messages)
    summary = await asyncio.to_thread(pipelines.summarize, conversation_text, chat_id)

    await event.message.answer(f"Резюме обсуждения:\n\n{summary}")


# ── Обработка всех сообщений ─────────────────────────────────────────

@dp.message_created(F.message.body.text)
async def on_message(event: MessageCreated):
    """Основной обработчик: слушает, индексирует, отвечает на mention."""
    sender = event.message.sender
    user_text = (event.message.body.text or "").strip() if event.message.body else ""
    if not user_text:
        return

    # Игнорируем сообщения от самого бота
    is_bot = getattr(sender, "is_bot", False) if sender else False
    if is_bot:
        return

    user_id = get_user_id(sender)
    author = get_author_name(sender)
    chat_id = event.chat_id

    logger.info("[СООБЩЕНИЕ] Чат=%s, автор=%s: '%s'", chat_id, author, user_text[:80])

    # 1. Всегда индексируем сообщение в Pinecone
    await asyncio.to_thread(pipelines.index_message, user_text, user_id, author, chat_id)

    # 2. Если активна сессия прослушивания — добавляем в буфер
    if listener.is_listening(chat_id):
        listener.add_message(chat_id, author, user_id, user_text)

    # 3. Если бот упомянут — отвечаем на вопрос
    if is_bot_mentioned(user_text):
        question = extract_question(user_text)
        if not question:
            question = "Что думаешь?"

        logger.info("[MENTION] Бот вызван! Вопрос: '%s'", question[:80])
        answer = await asyncio.to_thread(pipelines.answer_question, question, chat_id)
        await event.message.answer(answer)
