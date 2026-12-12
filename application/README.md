# Школьная система инвентаризации — микросервисное приложение

Реализация продукта из [PROJECT.md](../PROJECT.md) с учётом модели угроз
[threat-model.md](../threat-model.md), требований [security-requirements.md](../security-requirements.md)
и проектных решений [design-decision.md](../design-decision.md).

Стек: **C# / .NET 10 LTS (ASP.NET Core Minimal API)**, **PostgreSQL 17**, **Apache Kafka 3.8 (KRaft)**,
**YARP** (шлюз), **Docker Compose**.

## Архитектура

```mermaid
flowchart LR
    Client[API-клиент / Postman / curl]

    subgraph frontend [сеть frontend]
        GW[gateway<br/>HTTPS :8443, HTTP :8080 → 308]
    end

    subgraph backend [сеть backend — internal, без доступа с хоста]
        AUTH[auth-service<br/>вход, JWT, пользователи]
        DEV[device-service<br/>устройства, выдача под блокировкой]
        REQ[request-service<br/>заявки, рецензия, возврат]
        AUD[audit-service<br/>централизованный журнал]
        PG[(PostgreSQL<br/>auth_db · device_db · request_db · audit_db)]
        K[[Kafka<br/>топик audit-events]]
    end

    Client -->|HTTPS + Bearer JWT| GW
    GW --> AUTH & DEV & REQ & AUD
    REQ -->|внутренний API + JWT инициатора| DEV
    AUTH -->|проверка выданных устройств| DEV
    AUTH & DEV & REQ -->|outbox → события аудита| K
    K --> AUD
    AUTH & DEV & REQ & AUD --> PG
```

| Контейнер | Назначение | База данных |
| --- | --- | --- |
| `gateway` | Единая точка входа. TLS, перенаправление HTTP → HTTPS, HSTS, ограничение частоты входа, маршрутизация. Внутренние маршруты `/internal/*` наружу не публикуются. | — |
| `auth-service` | `POST /auth/login`, выпуск JWT, блокировка после неудачных попыток, управление учениками и учителями. | `auth_db` |
| `device-service` | Каталог устройств и их статусы. Окончательная проверка лимита SR-08 при выдаче. | `device_db` |
| `request-service` | Заявки учеников, рецензирование, оркестрация выдачи и возврата. | `request_db` |
| `audit-service` | Читает события из Kafka и хранит централизованный журнал аудита. | `audit_db` |
| `postgres` | У каждого сервиса своя база и свой пользователь без доступа к чужим базам. | — |
| `kafka` | Транспорт событий аудита. | — |

## Запуск

**Требования:** Docker Desktop или Docker Engine с Compose v2 или новее. Для запуска через Docker локальный .NET SDK не нужен. Порты 8080 и 8443 на хосте должны быть свободны.

```bash
cd application
cp -n .env.example .env        # затем замените пароли и JWT_SIGNING_KEY
docker compose up -d --build --wait
docker compose ps           # все 7 контейнеров в состоянии running
```

В Docker Desktop запуск скрипта из смонтированного каталога завершался ошибкой
`Permission denied`. [Образ PostgreSQL](infra/postgres/Dockerfile) включает тот же
скрипт с правами 0644. При пустом томе штатный entrypoint читает его через Bash.
Существующий том повторно не инициализируется. Для чистой проверки выберите
новое имя проекта через `export COMPOSE_PROJECT_NAME=inventory-s08-check`
до запуска Compose и скриптов и убедитесь, что порты свободны.

Первый запуск создаёт базы данных, администратора из `ADMIN_LOGIN` / `ADMIN_PASSWORD` и,
при `SEED_DEMO_DATA=true`, демонстрационные данные: `teacher01`, `student01`, `student02`
с паролем `DEMO_PASSWORD` и 8 устройств.

**Проверка запуска:**

```bash
curl -k https://localhost:8443/auth/login \
  -H "Content-Type: application/json" \
  -d '{"login":"admin","password":"<ADMIN_PASSWORD>"}'
```

**Ожидаемый результат:** HTTP 200 и JSON с полями `accessToken`, `expiresAt` и `user`.
Запрос `curl -i http://localhost:8080/devices` возвращает `308` с переходом на `https://`.

Шлюз использует самоподписанный сертификат для `localhost`, поэтому в curl нужен ключ `-k`.
В Postman отключите *SSL certificate verification* или добавьте сертификат в доверенные:

```bash
docker compose cp gateway:/https/gateway.crt ./gateway.crt
```

Чтобы подключить свой сертификат, положите PFX в том `gateway-certs` по пути `/https/gateway.pfx`
и задайте `CERT_PASSWORD`.

**Остановка:** `docker compose down`. Полный сброс данных: `docker compose down -v`.

## Автоматические проверки

Для локальной сборки подходит стабильный SDK .NET 10.0 от 10.0.100.
В каталоге `application` файл `global.json` выбирает самый новый доступный
стабильный SDK 10.0 (`latestFeature`). В CI изолированно устанавливается
и проверяется SDK 10.0.405.

Для локального запуска приложения и тестов нужны **Microsoft.NETCore.App и
Microsoft.AspNetCore.App 10.0.16 или новее в ветке 10.0** из-за
[CVE-2026-128145](https://github.com/advisories/GHSA-jhxf-6qff-p2jg).
`global.json` не задаёт версию Runtime. Проверьте обе среды в той же установке
`dotnet`, где выбран SDK. Если там доступна только 10.0.15 или старше в ветке
10.0, сначала обновите Runtime или выберите установку с исправлением.

В образах закреплён ASP.NET Core 10.0.16. Для повторной загрузки метаданных
базовых образов выполните `docker compose build --pull` перед запуском.

Команды выполняются из `application`. Для сквозных проверок нужен отдельный
тестовый стенд с `SEED_DEMO_DATA=true` и `KAFKA_ENABLED=true`. Дождитесь
`healthy` у PostgreSQL и Kafka и ответа `Healthy` от `curl -kfsS https://localhost:8443/health`.
Скрипты изменяют демонстрационные данные, второй останавливает и запускает Kafka.

```bash
dotnet --version                         # стабильный SDK 10.0.xxx
dotnet --list-runtimes                   # проверьте обе среды до запуска тестов
dotnet restore InventorySystem.sln
dotnet build InventorySystem.sln -c Release --no-restore
dotnet test InventorySystem.sln -c Release --no-build
bash scripts/smoke-test.sh               # сквозная проверка 3 сценариев и угроз через шлюз
bash scripts/kafka-outage-test.sh        # SR-03: отказ и восстановление Kafka
```

Ожидается ненулевое число выполненных тестов, без ошибок и пропусков.
Оба скрипта используют Bash, curl и локальный `.env` и должны завершиться с кодом 0.
При другом `HTTPS_PORT` замените порт в командах curl.

[GitHub Actions](../.github/workflows/ci.yml) выполняет сборку и модульные тесты
при push и pull request. В разделе Actions → S08 Build and test → Artifacts
скачайте `s08-evidence-…` (срок хранения 30 дней). Сверьте `checked_commit`
в `run-info.txt` с проверяемой версией и откройте TRX. Для PR это может быть
временный коммит слияния. Сквозные проверки выполняются локально. [Результаты S08](../evidence/S08.md).

> [!NOTE]
> В Git Bash на Windows кириллица в аргументах curl искажается. Передавайте JSON с русским текстом
> из файла: `--data-binary @body.json`. В Postman этой проблемы нет.

## API

Все операции, кроме `POST /auth/login`, требуют заголовок `Authorization: Bearer <accessToken>`.
Перечисления передаются строками в нижнем регистре: `available`, `vr_headset`, `approved`.

| Операция | Роль | Пример тела |
| --- | --- | --- |
| `POST /auth/login` | любая | `{"login":"student01","password":"..."}` |
| `POST /auth/logout`, `GET /auth/me` | любая | — |
| `GET /users?role=student` | администратор, учитель | — |
| `POST /users` | администратор | `{"name":"Иван Иванов","login":"ivanov","role":"student","confirmation":"Подтверждаю"}` |
| `DELETE /users/{userId}?confirmation=Подтверждаю` | администратор | — |
| `GET /device-types` | любая | — |
| `GET /devices?status=available&type=laptop` | любая | — |
| `GET /devices/{deviceId}` | любая | — |
| `POST /devices` | администратор | `{"name":"MacBook Air","type":"laptop","status":"available"}` |
| `PATCH /devices/{deviceId}` | администратор | `{"status":"maintenance"}` |
| `POST /requests` | ученик | `{"deviceId":"<guid>","comment":"Для проекта"}` |
| `GET /requests/my` | ученик | — |
| `GET /requests/{requestId}` | учитель, ученик-владелец | — |
| `GET /requests?status=pending&studentId=<guid>` | учитель | — |
| `PATCH /requests/{requestId}/review` | учитель | `{"decision":"approved"}` или `{"decision":"rejected","comment":"..."}` |
| `PATCH /devices/{deviceId}/return` | учитель | — |
| `GET /audit?severity=warning&action=...&from=...&limit=100` | администратор | — |
| `GET /audit/warnings` | администратор | — |

Типы устройств: `laptop`, `tablet`, `smartphone`, `monitor`, `camera`, `vr_headset`,
`microcontroller`, `router`. Статусы: `available`, `issued`, `maintenance`, `decommissioned`.
Статус `issued` устанавливается только при одобрении заявки.
Статусы заявок: `pending`, `approved`, `rejected`, `returned`.

Ошибки возвращаются в формате Problem Details с машиночитаемым полем `code`, например
`device_limit_reached`, `duplicate_device_type`, `foreign_request`, `confirmation_required`.

## Как реализованы требования безопасности

| Требование | Угроза / решение | Реализация |
| --- | --- | --- |
| SR-01 | T-01, D-01 | JWT (HS256, срок 30 мин) проверяется в каждом сервисе. Fallback-политика требует аутентификации, если у операции забыта своя политика. Без токена ответ `403` с текстом «Требуется авторизация». |
| SR-02 | T-02 | Вход и выход, изменения пользователей, устройств и заявок пишутся в журнал: кто, что, над чем, когда, результат, IP. Предупреждения ставятся на 3 и более неудачных входа подряд, блокировку учётной записи, превышение полномочий, попытку открыть чужую заявку и действия вне учебного времени. |
| SR-03 | T-03 | Transactional Outbox: событие пишется в таблицу `audit_outbox` базы сервиса в одной транзакции с изменением. Фоновая задача отправляет события в Kafka и повторяет попытки при отказе. Записи остаются в базе как локальный журнал. `audit-service` сохраняет события идемпотентно. |
| SR-04 | T-04 | Наружу открыт только шлюз. API работает по HTTPS, HTTP отвечает `308` на HTTPS, включён HSTS. Сервисы, PostgreSQL и Kafka находятся во внутренней сети Docker без публикации портов. |
| SR-05 | T-05 | Создание и удаление пользователей доступно только роли `admin` и требует фразы «Подтверждаю». Через API можно создать только `student` и `teacher`. Нельзя удалить ученика с невозвращёнными устройствами. |
| SR-06 | T-06, D-01 | `POST/PATCH /devices` доступны только администратору. Изменение статуса и типа выданного устройства запрещено до возврата. |
| SR-07 | T-07, D-01 | Рецензирование и возврат доступны только учителю. Внутренний API выдачи в `device-service` сам ещё раз проверяет роль учителя по пересланному JWT. |
| SR-08 | T-08, D-02 | Предварительная проверка при создании заявки учитывает выданные и ожидающие устройства. Окончательная проверка идёт при одобрении в `device-service` в одной транзакции с advisory-блокировкой на ученика и `SELECT … FOR UPDATE` на устройство. Уникальный индекс `(holder_id, type)` в БД — последний рубеж. |
| SR-09 | T-09, D-03 | `GET /requests/my` выбирает заявки только по `sub` из токена. `GET /requests/{id}` для чужой заявки отвечает `403` и пишет предупреждение в аудит. |

Дополнительно: пароли хешируются PBKDF2 через `PasswordHasher` из ASP.NET Core Identity.
Учётная запись блокируется на 15 минут после 5 неудачных попыток. Шлюз ограничивает вход
10 попытками в минуту с одного адреса. Контейнеры .NET работают от непривилегированного пользователя.

## Допущения и ограничения

- **403 вместо 401.** SR-01 требует отвечать неавторизованному пользователю `403 Forbidden`. Приложение следует требованию, хотя по соглашениям HTTP здесь обычно возвращают `401`.
- **Нет GUI.** Пункты требований про уведомления в GUI выполнены через тексты ошибок API, а подтверждение SR-05 передаётся полем `confirmation`.
- **Выход без отзыва токена.** `POST /auth/logout` фиксирует выход в аудите. Сам JWT остаётся действительным до истечения срока, поэтому срок жизни короткий.
- **Внутренний трафик по HTTP.** Граница доверия проходит по шлюзу. Сервисы общаются по HTTP во внутренней изолированной сети Docker. Для продуктивной среды стоит добавить mTLS.
- **Схема БД.** Схема создаётся при старте через `EnsureCreated`. Для развития схемы стоит перейти на миграции EF Core.

## Структура

```
application/
├── docker-compose.yml          # 7 контейнеров, сети frontend/backend, тома
├── .env.example                # шаблон секретов и настроек
├── infra/postgres/init/        # создание баз и пользователей сервисов
├── src/
│   ├── Inventory.Shared/       # JWT и роли, аудит + outbox + Kafka, правило SR-08
│   ├── Inventory.Gateway/      # YARP, TLS, rate limiting
│   ├── Inventory.AuthService/
│   ├── Inventory.DeviceService/
│   ├── Inventory.RequestService/
│   └── Inventory.AuditService/
├── tests/Inventory.Tests/      # xUnit
└── scripts/                    # сквозные проверки на bash + curl
```

## Статический анализ и поиск секретов

Из корня полной копии Git с Docker и Python 3 выполните:

```bash
python3 security/scan.py "$(mktemp -d)/s09" --private
```

[Скрипт](../security/scan.py) печатает результаты проверок. Используйте новый каталог
вне репозитория. С ключом `--private` рядом создаётся каталог с суффиксом
`-private` для исходных JSON. Не публикуйте его, в отчётах возможны данные авторов.
CI загружает только сокращённые отчёты и run.json в артефакт s09 на 30 дней.

- Semgrep CE 1.175.0 применяет [четыре правила](../security/semgrep.yml) к C# в
  application/src. Список сверяется с файлами на диске. Каталоги bin и obj содержат
  результаты сборки, тесты находятся вне кода поставки. Анализ шаблонов SQL,
  анонимного доступа, криптографии и JWT не отслеживает все потоки данных.
- Gitleaks 8.30.1 со встроенными правилами и маскированием проверяет текущий каталог
  и доступную историю всех ссылок, включая разницу с первым родителем слияний.
  Проверяются также конфигурации, скрипты, тесты и workflow. Недоступные ссылки,
  бинарные данные и нераспознаваемые форматы секретов остаются ограничениями.
- Semgrep без --error возвращает 0 при успешном анализе с сигналами. Gitleaks
  возвращает 10 при совпадениях, 0 при их отсутствии. Сигналы требуют разбора
  в [реестре](../findings-register.md). Техническая ошибка или несоответствие
  охвата прерывает задание. Для сверки истории нужен Git с --diff-merges.

## S11. Зависимости и образы

Из корня репозитория в Bash с Git, tar, Python 3.9+, SDK .NET 10.0.405,
Docker с Linux-контейнерами, Trivy 0.76.2 и Syft 1.57.1 в PATH выполните:

```bash
out="$(mktemp -d)/s11"
python3 security/s11.py "$out" && cat "$out/run.json"
```

[Скрипт](../security/s11.py) берёт `application/` из текущего коммита Git.
Локальные правки в приложение не попадут. Нужен доступ к NuGet, реестрам
образов и базе Trivy. Запуск сервисов, файл .env и пароли не нужны.

- `nuget/` содержит полученные при restore файлы packages.lock.json всех семи
  проектов, включая тесты. Trivy проверяет разрешённые версии прямых
  и транзитивных зависимостей и пишет результат в `sca.json`.
- Для каждого Dockerfile из `application/src` собирается конечный образ
  с локальным тегом `inventory-s11/<проект в нижнем регистре>:<12 символов SHA>`.
  Один и тот же архив docker save читают Syft (`image.cdx.json`, состав
  в формате CycloneDX) и Trivy (`image-scan.json`, пакеты ОС и приложения).
  PostgreSQL и Kafka в эту область не входят.
- Признаки завершения — код 0, `complete: true` в `run.json`, семь графов
  NuGet и пять пар отчётов. Сверяйте `config_id` с `Metadata.ImageID` Trivy
  и `metadata.component.version` SBOM. Идентификатор Docker может отличаться
  от хеша конфигурации. Платформа, обновления базового образа и базы Trivy
  могут изменить результаты повторного запуска.
- Код 0 допускает находки. Значимые сигналы разбираются в [реестре](../findings-register.md).
  При технической ошибке задание завершается с ошибкой. [CI](../.github/workflows/ci.yml)
  сохраняет доступные отчёты в артефакте `s11-<SHA>-<попытка>` на 30 дней.
