# VPg08. AI для команды (Haystack Pipelines + MAX messenger)

Домашнее задание к уроку VPg08 курса "Профессия вайб-кодер" (Zerocoder), модуль 7 "Работа с памятью LLM".

## Описание

AI-помощник для группового чата в MAX messenger. Бот молча слушает переписку команды, сохраняет всё в Pinecone и по запросу анализирует контекст: подводит итоги, резюмирует споры, отвечает на вопросы.

## Возможности

- **Слушает все сообщения** — сохраняет с метаданными автора (кто, когда)
- **Отвечает на @mention** — ищет по контексту переписки и даёт ответ
- **Режим прослушивания** — `/start_listening` ... `/stop_listening` — записывает конкретное обсуждение и выдаёт резюме
- **Суммаризация** — если был спор, выделяет позиции; если решение — подводит итог

## Три Haystack Pipeline

| Пайплайн | Тип | Компоненты | Что делает |
|---|---|---|---|
| **Indexing** | В базу | PineconeManager (эмбеддинг + запись) | Сохраняет каждое сообщение с метаданными автора |
| **Query** | Из базы | OpenAI Embeddings → поиск в Pinecone | Находит релевантные сообщения по запросу |
| **Summarization** | Из базы | Query → ChatPromptBuilder → OpenAIChatGenerator | Формирует резюме обсуждения через LLM |

### Summarization Pipeline (цепочка)

```
Текст запроса
    ↓
Query (поиск релевантных сообщений в Pinecone)
    ↓
ChatPromptBuilder (собирает промпт из найденных документов)
    ↓
OpenAIChatGenerator (LLM генерирует резюме)
    ↓
Ответ пользователю
```

## Стек

- **Python 3.12+**
- **haystack-ai 2.27** — формальные Pipeline с add_component / connect
- **maxapi** — MAX messenger SDK (вместо Telegram)
- **OpenAI API** — через прокси api.proxyapi.ru (эмбеддинги + LLM)
- **Pinecone** — векторная база для хранения сообщений чата

## Структура проекта

```
VPg08_Team_AI/
├── pipelines/
│   ├── __init__.py
│   └── pipeline_manager.py  — 3 Haystack Pipeline (indexing, query, summarization)
├── bot/
│   ├── __init__.py
│   ├── handlers.py           — обработчики MAX (группа + @mention)
│   └── listener.py           — буфер /start_listening - /stop_listening
├── pinecone_manager.py       — работа с Pinecone (эмбеддинги, CRUD)
├── main.py                   — точка входа
├── requirements.txt
├── .env.example
└── README.md
```

## Установка и запуск

1. Клонировать репозиторий:
```bash
git clone https://github.com/Kentrus/VPg08_Team_AI.git
cd VPg08_Team_AI
```

2. Создать виртуальное окружение и установить зависимости:
```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

3. Скопировать `.env.example` в `.env` и заполнить ключи:
```bash
cp .env.example .env
```

4. Разрешить бота в групповых чатах на dev.max.ru

5. Запустить бота:
```bash
python main.py
```

## Переменные окружения

| Переменная | Описание |
|---|---|
| `PINECONE_API_KEY` | API-ключ Pinecone |
| `PINECONE_INDEX_NAME` | Имя индекса |
| `OPENAI_API_KEY` | API-ключ OpenAI |
| `OPENAI_BASE_URL` | URL прокси (api.proxyapi.ru) |
| `MAX_BOT_TOKEN` | Токен бота MAX messenger |
| `BOT_USERNAME` | Username бота для детекции @mention |
| `BOT_NAME` | Имя бота для детекции упоминания по имени |
| `LLM_MODEL` | Модель OpenAI (по умолчанию `gpt-4o-mini`) |
| `EMBEDDING_MODEL` | Модель эмбеддингов (по умолчанию `text-embedding-3-small`) |

## Команды бота

| Команда | Описание |
|---|---|
| `/help` | Справка |
| `/start_listening` | Начать запись обсуждения |
| `/stop_listening` | Завершить запись и получить резюме |
| `@mention + вопрос` | Ответить на вопрос по контексту чата |

## Выполнение требований ДЗ

| Требование | Реализация |
|---|---|
| Три пайплайна (индексация, поиск, суммаризация) | `pipeline_manager.py` — формальные Haystack Pipeline |
| Бот слушает сообщения | Каждое сообщение → Pinecone с метаданными автора |
| Ответ по контексту | @mention → Query Pipeline → ответ по переписке |
| Резюме обсуждения | /start_listening → /stop_listening → Summarization Pipeline |
| Осмысленный ответ | LLM анализирует контекст и формирует структурированный ответ |
