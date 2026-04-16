"""
PipelineManager — три формальных Haystack Pipeline.

1. Indexing Pipeline:  сообщение → эмбеддинг → запись в Pinecone
2. Query Pipeline:     вопрос → эмбеддинг → поиск в Pinecone → документы
3. Summarization Pipeline: текст → эмбеддинг → поиск → PromptBuilder → LLM → резюме
"""

import logging
import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from haystack import Document, Pipeline
from haystack.components.builders import ChatPromptBuilder
from haystack.components.embedders import OpenAIDocumentEmbedder, OpenAITextEmbedder
from haystack.components.generators.chat import OpenAIChatGenerator
from haystack.dataclasses import ChatMessage
from haystack.utils import Secret

from pinecone_manager import PineconeManager

load_dotenv()
logger = logging.getLogger(__name__)

# Общие параметры OpenAI
OPENAI_API_KEY = Secret.from_token(os.getenv("OPENAI_API_KEY"))
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL") or None
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")

# Шаблон промпта для суммаризации
SUMMARIZATION_TEMPLATE = [
    ChatMessage.from_system(
        "Ты — AI-помощник команды. Анализируешь переписку и даёшь полезные выводы.\n"
        "Если это был спор — выдели позиции сторон и дай своё мнение.\n"
        "Если это было обсуждение решения — подведи итог и укажи, что было решено.\n"
        "Отвечай на русском языке, структурированно и по делу."
    ),
    ChatMessage.from_user(
        "Вот контекст из переписки:\n"
        "{% for doc in documents %}\n{{ doc.content }}\n{% endfor %}\n\n"
        "{{ query }}"
    ),
]

# Шаблон промпта для ответа на mention
MENTION_TEMPLATE = [
    ChatMessage.from_system(
        "Ты — AI-помощник команды в групповом чате. "
        "Тебя позвали и задали вопрос. Найди ответ в контексте переписки.\n"
        "Если в контексте есть информация — ответь на её основе, указывая кто что говорил.\n"
        "Если информации недостаточно — скажи об этом честно.\n"
        "Отвечай на русском языке, кратко и по делу."
    ),
    ChatMessage.from_user(
        "Контекст из переписки:\n"
        "{% for doc in documents %}\n{{ doc.content }}\n{% endfor %}\n\n"
        "Вопрос: {{ query }}"
    ),
]


class PipelineManager:
    """Управляет тремя Haystack Pipeline."""

    def __init__(self, memory: PineconeManager):
        self.memory = memory
        self._query_pipeline = self._create_query_pipeline()
        self._summarization_pipeline = self._create_summarization_pipeline()
        self._mention_pipeline = self._create_mention_pipeline()
        logger.info("[PIPELINES] Все пайплайны инициализированы")

    # ── Indexing (без формального Pipeline — используем PineconeManager напрямую) ──

    def index_message(self, text: str, user_id: str, author: str, chat_id: int) -> None:
        """Индексируем сообщение: эмбеддинг → Pinecone с метаданными автора."""
        metadata = {
            "user_id": user_id,
            "author": author,
            "chat_id": str(chat_id),
            "source": "chat_message",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        vector_id = f"chat-{chat_id}-{user_id}-{int(datetime.now(timezone.utc).timestamp() * 1000)}"
        try:
            result = self.memory.upsert_document(
                doc_id=vector_id,
                text=f"[{author}]: {text}",
                metadata=metadata,
                check_similarity=False,
            )
            logger.info("[INDEXING] Сообщение от %s сохранено (action=%s)", author, result.get("action"))
        except Exception as e:
            logger.error("[INDEXING] Ошибка сохранения: %s", e)

    # ── Query Pipeline ────────────────────────────────────────────────

    def _create_query_pipeline(self) -> Pipeline:
        """Поиск релевантных сообщений в Pinecone."""
        pipe = Pipeline()
        pipe.add_component("text_embedder", OpenAITextEmbedder(
            model=EMBEDDING_MODEL,
            api_key=OPENAI_API_KEY,
            api_base_url=OPENAI_BASE_URL,
        ))
        # Retriever напрямую через PineconeManager — возвращаем результаты вручную
        logger.info("[PIPELINES] Query pipeline создан")
        return pipe

    def query(self, text: str, chat_id: int = None, top_k: int = 10) -> list[str]:
        """Ищем релевантные сообщения по запросу."""
        logger.info("[QUERY] Запрос: '%s'", text[:80])
        try:
            filter_ = {"chat_id": str(chat_id)} if chat_id else None
            results = self.memory.query_by_text(text=text, top_k=top_k, filter=filter_)
            matches = results.get("matches", []) if isinstance(results, dict) else results.matches
            docs = []
            for m in matches:
                meta = (m.get("metadata") if isinstance(m, dict) else m.metadata) or {}
                doc_text = meta.get("text", "")
                score = m.get("score") if isinstance(m, dict) else m.score
                if doc_text and score is not None and score >= 0.2:
                    docs.append(doc_text)
                    logger.info("[QUERY] score=%.3f text='%s'", score, doc_text[:60])
            logger.info("[QUERY] Найдено %d релевантных сообщений", len(docs))
            return docs
        except Exception as e:
            logger.error("[QUERY] Ошибка: %s", e)
            return []

    # ── Summarization Pipeline ────────────────────────────────────────

    def _create_summarization_pipeline(self) -> Pipeline:
        """Суммаризация: контекст → PromptBuilder → LLM → резюме."""
        pipe = Pipeline()
        pipe.add_component("prompt_builder", ChatPromptBuilder(
            template=SUMMARIZATION_TEMPLATE,
        ))
        pipe.add_component("llm", OpenAIChatGenerator(
            model=LLM_MODEL,
            api_key=OPENAI_API_KEY,
            api_base_url=OPENAI_BASE_URL,
        ))
        pipe.connect("prompt_builder.prompt", "llm.messages")
        logger.info("[PIPELINES] Summarization pipeline создан")
        return pipe

    def summarize(self, conversation_text: str, chat_id: int = None) -> str:
        """Суммаризация диалога — через Haystack Pipeline."""
        logger.info("[SUMMARIZE] Текст для суммаризации: %d символов", len(conversation_text))

        # Ищем доп. контекст из Pinecone
        context_docs = self.query(conversation_text[:200], chat_id=chat_id, top_k=5)
        documents = [Document(content=text) for text in context_docs]

        # Добавляем сам текст разговора как главный документ
        documents.insert(0, Document(content=conversation_text))

        try:
            result = self._summarization_pipeline.run({
                "prompt_builder": {
                    "documents": documents,
                    "query": "Подведи итог этого обсуждения. Выдели ключевые тезисы и решения.",
                },
            })
            replies = result.get("llm", {}).get("replies", [])
            if replies:
                summary = replies[0].text
                logger.info("[SUMMARIZE] Резюме: %s", summary[:120])
                return summary
            return "Не удалось сформировать резюме."
        except Exception as e:
            logger.exception("[SUMMARIZE] Ошибка")
            return f"Ошибка суммаризации: {e}"

    # ── Mention Pipeline (ответ на вопрос) ────────────────────────────

    def _create_mention_pipeline(self) -> Pipeline:
        """Ответ на вопрос по контексту переписки."""
        pipe = Pipeline()
        pipe.add_component("prompt_builder", ChatPromptBuilder(
            template=MENTION_TEMPLATE,
        ))
        pipe.add_component("llm", OpenAIChatGenerator(
            model=LLM_MODEL,
            api_key=OPENAI_API_KEY,
            api_base_url=OPENAI_BASE_URL,
        ))
        pipe.connect("prompt_builder.prompt", "llm.messages")
        logger.info("[PIPELINES] Mention pipeline создан")
        return pipe

    def answer_question(self, question: str, chat_id: int = None) -> str:
        """Отвечаем на вопрос по контексту переписки."""
        logger.info("[MENTION] Вопрос: '%s'", question[:80])

        # Ищем контекст
        context_docs = self.query(question, chat_id=chat_id, top_k=10)
        if not context_docs:
            return "Пока в моей памяти нет сообщений из этого чата. Напишите что-нибудь, и я запомню!"

        documents = [Document(content=text) for text in context_docs]

        try:
            result = self._mention_pipeline.run({
                "prompt_builder": {
                    "documents": documents,
                    "query": question,
                },
            })
            replies = result.get("llm", {}).get("replies", [])
            if replies:
                answer = replies[0].text
                logger.info("[MENTION] Ответ: %s", answer[:120])
                return answer
            return "Не удалось сформировать ответ."
        except Exception as e:
            logger.exception("[MENTION] Ошибка")
            return f"Ошибка: {e}"
