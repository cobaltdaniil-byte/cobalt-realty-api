# Изолированный запуск миграции Next.js + Go + MySQL

Эта инструкция относится только к ветке `migration/next-go-mysql-static-2026-12-21`. Она поднимает изолированную копию на отдельном hostname и порту. Она не заменяет живое приложение Python/PostgreSQL, не переносит его данные, не меняет DNS и не переключает production-трафик.

## Перед запуском

Выберите отдельный staging-домен и направьте его DNS на тестовый VDS. Для первого запуска не используйте существующий production-домен. Настройте TLS на reverse proxy VDS и проксируйте staging-hostname на `127.0.0.1:8088`, сохраняя заголовок Host и передавая `X-Forwarded-Proto: https`. Приложение использует Secure cookies, поэтому тестировать вход нужно через HTTPS.

Клонируйте ветку в отдельную папку, не поверх текущего приложения:

```bash
git clone --branch migration/next-go-mysql-static-2026-12-21 https://github.com/cobaltdaniil-byte/cobalt-realty-api.git /opt/cobalt-realty-next
cd /opt/cobalt-realty-next
cp .env.example .env
chmod 600 .env
```

Сгенерируйте каждый секрет отдельно на VDS. Не отправляйте их в чат и не добавляйте в Git:

```bash
openssl rand -hex 32   # MYSQL_PASSWORD
openssl rand -hex 32   # MYSQL_ROOT_PASSWORD
openssl rand -hex 32   # INTEGRATION_ENCRYPTION_KEY (ровно 32 байта после hex-декодирования)
openssl rand -hex 32   # ADMIN_BOOTSTRAP_TOKEN
```

Отредактируйте `.env` и замените все примеры:
- `MYSQL_PASSWORD` и `MYSQL_ROOT_PASSWORD`: разные сгенерированные значения.
- `INTEGRATION_ENCRYPTION_KEY`: 64-символьное hex-значение. Сохраните резервную копию отдельно; без него нельзя расшифровать сохранённые SMTP, Metrapi и Telegram credentials.
- `PUBLIC_BASE_URL`: точный HTTPS staging-origin, например `https://staging.example.com`.
- `ALLOWED_ORIGINS`: точный origin браузера без завершающего слеша. Добавляйте localhost только для отдельной среды разработки.
- `ADMIN_BOOTSTRAP_TOKEN`: отдельный одноразовый токен.
- `METRAPI_DAILY_REQUEST_BUDGET`: общий бюджет всех worker-контейнеров. Значение по умолчанию — 500 запросов в любые скользящие 24 часа. Интервал рассчитывается как 24 часа / бюджет (для 500 — примерно один запрос раз в 2 мин 53 сек), при этом минимум Metrapi в 2,2 секунды сохраняется. Поставьте значение ниже, если квота вашего тарифа меньше 500.

Оставьте `SESSION_DOMAIN` пустым, если нет проверенной необходимости делить cookie между поддоменами. Не указывайте в `PUBLIC_BASE_URL` текущий production-hostname при тестировании.

## Запуск отдельного стека

Проверьте Compose, соберите образы и запустите сервисы:

```bash
docker compose config -q
docker compose up -d --build
docker compose ps
curl -fsS http://127.0.0.1:8088/health
```

Первый запуск API создаёт новую MySQL-схему. Три отдельных worker-сервиса используют ту же БД и тот же ключ шифрования: они выполняют опрос ленты, отправку/привязку Telegram и сверку объявлений. Общий ограничитель Metrapi хранится в MySQL и применяется одновременно к feed и reconciliation; несколько контейнеров не обходят бюджет.

Логи без запуска дублирующих процессов:

```bash
docker compose logs --tail=100 api web feed-worker telegram-worker reconcile-worker
```

## Первый администратор

1. Откройте `https://staging.example.com/admin/setup/` и укажите одноразовый bootstrap-токен, email, имя и надёжный пароль.
2. Войдите через `/admin/login/`.
3. Настройте SMTP в защищённом разделе интеграций и выполните **Проверить почту**.
4. Настройте ключ Metrapi и Telegram Bot Token/proxy, затем запустите диагностику соединений.
5. Удалите `ADMIN_BOOTSTRAP_TOKEN` из `.env` и пересоздайте только API-контейнер:

```bash
docker compose up -d --force-recreate api
```

Все последующие администраторы и обычные пользователи должны подтверждать email. Вход нового пользователя не будет работать, пока SMTP не настроен и ссылка из письма не подтверждена.

## Данные и безопасная остановка

- Стек стартует с пустым MySQL volume. Он не копирует учётные записи, балансы, сохранённые поиски, Telegram-привязки или объявления из PostgreSQL.
- Подключайте только разрешённый API Metrapi или партнёрский feed с подтверждёнными правами на обработку и показ данных. Не добавляйте синтетические/демо-объявления.
- Платёжный провайдер и онлайн-оплата пока не настроены; подписками управляет администратор.
- Храните резервную копию ключа шифрования отдельно от резервной копии БД.
- Чтобы остановить контейнеры с сохранением базы, используйте `docker compose down`. **Не добавляйте `-v`** — это удалит новый MySQL volume.
- Не меняйте live Nginx, DNS, production-БД или существующие Python systemd-сервисы в рамках этого staging-запуска.
- Production cutover требует отдельной миграции PostgreSQL → MySQL, проверки восстановления и отката, юридического согласования, тестов на реальных разрешённых данных и отдельного разрешения.
