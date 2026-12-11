# Подключение прямой отправки заявок в Telegram

Базовый DetailPro работает без сервера: форма копирует текст и открывает Telegram. Для платного пакета «Заявки» можно добавить маленький Cloudflare Worker, который принимает заявку с сайта и отправляет её в Telegram без ручного копирования.

Файлы интеграции лежат в `integrations/telegram-worker/`:

- `worker.js` — готовый Worker;
- `wrangler.example.jsonc` — пример конфигурации для CLI.

## Как это работает

1. Сайт отправляет JSON-заявку на `integrations.lead_endpoint`.
2. Worker проверяет метод, размер тела, обязательные поля, honeypot и `Origin`.
3. Worker отправляет сообщение в Telegram Bot API.
4. Если endpoint недоступен или вернул ошибку, сайт автоматически возвращается к резервному сценарию: копирование текста и открытие Telegram.

Токен бота хранится только в Cloudflare Worker и не попадает в исходный код сайта.

## Подготовка Telegram-бота

1. В Telegram открыть `@BotFather` и создать бота командой `/newbot`.
2. Сохранить токен у себя. Не вставлять его в HTML, git или сообщения клиенту.
3. Написать боту от нужного аккаунта или добавить бота в рабочую группу и отправить там сообщение.
4. Получить список чатов без вставки токена в браузер или историю команд:

```bash
python3 - <<'PY'
import json
import urllib.request
from getpass import getpass

token = getpass('Bot token: ')
url = f'https://api.telegram.org/bot{token}/getUpdates'
with urllib.request.urlopen(url, timeout=15) as response:
    data = json.load(response)
for update in data.get('result', []):
    message = update.get('message') or update.get('channel_post') or {}
    chat = message.get('chat') or {}
    print(chat.get('id'), chat.get('title') or chat.get('username') or chat.get('first_name'))
PY
```

5. Найти `chat.id` в выводе. Для группы он обычно отрицательный. Токен вводится скрыто и не сохраняется в адресной строке браузера или самой команде.

## Публикация Worker

### Вариант через Cloudflare Dashboard

1. Создать Cloudflare Worker.
2. Вставить содержимое `integrations/telegram-worker/worker.js`.
3. В настройках Worker добавить секрет `TELEGRAM_BOT_TOKEN`.
4. Добавить переменные:
   - `TELEGRAM_CHAT_ID` — найденный `chat.id`;
   - `ALLOWED_ORIGIN` — origin опубликованного сайта без пути, например `https://client.github.io`;
   - `BUSINESS_NAME` — название студии.
5. Опубликовать Worker и скопировать его URL.

### Вариант через Wrangler

```bash
cp wrangler.example.jsonc wrangler.jsonc
# заменить name на уникальный lowercase slug клиента, затем TELEGRAM_CHAT_ID, ALLOWED_ORIGIN и BUSINESS_NAME
wrangler secret put TELEGRAM_BOT_TOKEN
wrangler deploy
```

Имя Worker в Cloudflare глобально в пределах аккаунта: например, `detailpro-lead-shinelab`. Нельзя использовать одно имя для двух студий, иначе второй deploy перезапишет первый. Placeholder `CHANGE_ME` в example намеренно недопустим, чтобы такой deploy не прошёл случайно.

Для Wrangler нужен Node.js и доступ к Cloudflare-аккаунту. На момент подготовки шаблона у Cloudflare есть бесплатный тариф Workers, но лимиты стоит проверить перед обещанием клиенту.

## Подключение сайта

В `client.config.json` добавить URL Worker:

```json
"integrations": {
  "lead_endpoint": "https://detailpro-lead-worker.example.workers.dev"
}
```

Затем заново сгенерировать сайт:

```bash
python3 adapt_template.py client.config.json --output ../client-site --force
python3 test_adapter.py
python3 test_worker.py
python3 test_endpoint_flow.py
```

Генератор добавит endpoint в форму и изменит текст кнопки на «Отправить заявку». Без `lead_endpoint` сайт сохраняет бесплатный fallback с копированием.

## Проверка после публикации

Подставить реальный Worker и origin сайта:

```bash
curl -i -X POST 'https://detailpro-lead-worker.example.workers.dev' \
  -H 'Content-Type: application/json' \
  -H 'Origin: https://client.github.io' \
  --data '{"name":"Тест","contact":"@test","car":"BMW X5","estimate":"тест","comment":"проверка интеграции"}'
```

Ожидаемый результат: HTTP 200, `{"ok":true}` и сообщение в Telegram.

Также проверить:

- запрос без обязательных полей возвращает 400;
- запрос с другим `Origin` возвращает 403;
- реальная форма на опубликованном сайте показывает «Заявка отправлена»;
- при выключенном Worker форма возвращается к Telegram fallback.

## Ограничения

- Worker не хранит заявки в базе: если Telegram API недоступен, заявка не сохраняется. Поэтому frontend обязательно сохраняет fallback.
- Honeypot защищает только от простых ботов. Встроенный лимит — максимум 5 заявок в минуту с одного IP в пределах одного isolate Cloudflare; для гарантированного глобального ограничения и защиты от распределённого спама добавить Cloudflare Turnstile или KV/D1.
- `ALLOWED_ORIGIN` ограничивает браузерные запросы, а POST без `Origin` отклоняется. Это отсекает часть простого спама, но серверный запрос всё равно может подделать `Origin`, поэтому полной защитой такая проверка не является.
- Не использовать `*` в `ALLOWED_ORIGIN`: Worker считает такое значение ошибочной конфигурацией и не разрешает браузерные запросы.
- Форма передаёт имя, контакт, автомобиль и комментарий через Cloudflare и Telegram. Перед запуском клиент должен проверить свою политику конфиденциальности и правила обработки персональных данных.
