# Вклад участников

## M1

| Результат | Вклад | Проверяемый след |
| --- | --- | --- |
| Компоненты и внешние взаимодействия | Заполнен раздел 6 PROJECT.md: описаны сервер приложения, база данных, API-клиент, внешние сервисы и основные взаимодействия между ними | [PROJECT.md - раздел 6](./PROJECT.md#6-компоненты-и-внешние-взаимодействия); [commit](https://github.com/vravrarka/1January1970/commit/e03b5f61a9f8406d54f2dc43a20ce26fe47e2925)|
| Минимальное функциональное ядро | Заполнен раздел 8 PROJECT.md: определены основные функции, которые должны быть реализованы в проекте | [PROJECT.md - раздел 8](./PROJECT.md#8-минимальное-функциональное-ядро); [commit](https://github.com/vravrarka/1January1970/commit/e03b5f61a9f8406d54f2dc43a20ce26fe47e2925) |
| Стек и путь к первой работающей версии | Заполнен раздел 9 PROJECT.md: указан стек проекта и определён состав первой запускаемой версии | [PROJECT.md - раздел 9](./PROJECT.md#9-стек-и-путь-к-первой-работающей-версии); [commit](https://github.com/vravrarka/1January1970/commit/e03b5f61a9f8406d54f2dc43a20ce26fe47e2925) |
| Модель угроз | Подготовлен threat-model.md: описаны угрозы T-*, их приоритеты, граница доверия и связанные требования безопасности | [threat-model.md](./threat-model.md); [PR](https://github.com/vravrarka/1January1970/commit/854695efe46e7c828baedf09d8d4b2c0cf2e82d3) |
| S08. Сборка и тесты | Подготовлена сборка на .NET 10 LTS, закреплена исправленная версия Microsoft.Bcl.Cryptography 10.0.16. Локально выполнены 31 из 31 тестов. Подготовлен workflow с SHA и отчётом TRX. | [SDK](application/global.json), [зависимости](application/src/Inventory.Shared/Inventory.Shared.csproj), [CI](.github/workflows/ci.yml), [команды](application/README.md#автоматические-проверки) |
| S08. Стенд и проверки SR-09, SR-03 | Исправлен первый запуск PostgreSQL, проверены четыре подключения. Для чужой заявки проверены причина отказа и отсутствие идентификаторов в ответе. Подтверждена доставка события после восстановления Kafka. | [PostgreSQL](application/infra/postgres/Dockerfile), [сценарий](application/scripts/smoke-test.sh#L206), [цепочка SR-09](evidence/S08.md#подтверждение-sr-09-участником-m1) |
| S09. Автоматизированные проверки | Адаптированы правила Semgrep к EF Core и маршрутам API. Проверены текущие файлы и история Gitleaks, сопоставлен охват с Git, разобраны F-01–F-04. | [Запуск](security/scan.py), [цепочка F-01](findings-register.md#f-01-блокировки-при-выдаче-устройств), [отчёты](evidence/S09/) |

## M2

| Результат | Вклад | Проверяемый след |
| --- | --- | --- |
| Пользователи и доступные действия | Заполнен раздел 3 PROJECT.md: описаны системный администратор, учитель и ученик, а также доступные и запрещённые для них действия | [PROJECT.md - раздел 3](PROJECT.md#3-пользователи-и-доступные-действия); [commit](https://github.com/vravrarka/1January1970/commit/dec1b6d0eb4da08b04c6b5c5bf93188804ec1a9d) |
| Сквозные сценарии | Заполнен раздел 4 PROJECT.md: описаны сценарии получения оборудования, возврата устройства и добавления нового устройства | [PROJECT.md - раздел 4](PROJECT.md#4-сквозные-сценарии); [commit](https://github.com/vravrarka/1January1970/commit/dec1b6d0eb4da08b04c6b5c5bf93188804ec1a9d) |
| Откуда продукт получает данные | Заполнен раздел 7 PROJECT.md: описаны источники данных и способы их использования системой | [PROJECT.md - раздел 7](PROJECT.md#7-откуда-продукт-получает-данные); [commit](https://github.com/vravrarka/1January1970/commit/dec1b6d0eb4da08b04c6b5c5bf93188804ec1a9d) |
| Проектные решения безопасности | Подготовлены решения D-*, их обоснование, связи с угрозами и требованиями, будущие проверки и ограничения | [design-decision.md](./design-decision.md); [commit](https://github.com/vravrarka/1January1970/commit/443fa3883e4eff81a97a4e57e75b68b958467870) |
| S11. Зависимости и образы | Задача M2 — SCA семи проектов, ведомости CycloneDX и проверка пяти образов в CI. С помощью ИИ подготовлены автоматизация и разбор общих сигналов Ubuntu. Личная проверка M2 пока не зафиксирована. | [Скрипт](security/s11.py), [CI](.github/workflows/ci.yml), [локальный прогон](evidence/S11/run.json), [F-05 и F-06](findings-register.md#s11-зависимости-и-образы), [использование ИИ](AI_USAGE.md#s11-зависимости-и-образы) |

## M3

| Результат | Вклад | Проверяемый след |
| --- | --- | --- |
| Назначение | Заполнен раздел 1 PROJECT.md: описано назначение школьной системы инвентаризации | [PROJECT.md - раздел 1](PROJECT.md#1-назначение); [commit](https://github.com/vravrarka/1January1970/commit/8574265e05f810b6268053801d923ea262642b71) |
| Граница продукта | Заполнен раздел 2 PROJECT.md: определено, что входит в продукт и что команда не реализует | [PROJECT.md - раздел 2](PROJECT.md#2-граница-продукта); [commit](https://github.com/vravrarka/1January1970/commit/8574265e05f810b6268053801d923ea262642b71) |
| Значимые данные и другие объекты | Заполнен раздел 5 PROJECT.md: описаны значимые данные системы и возможные последствия их нарушения | [PROJECT.md - раздел 5](PROJECT.md#5-значимые-данные-и-другие-объекты); [commit](https://github.com/vravrarka/1January1970/commit/8574265e05f810b6268053801d923ea262642b71) |
| Требования безопасности | Подготовлен security-requirements.md: сформулированы требования SR-* и критерии их приёмки | [security-requirements.md](./security-requirements.md); [PR](https://github.com/vravrarka/1January1970/commit/098d8f427ca2a7e51552ba40e3f758bfc3e7c374) |