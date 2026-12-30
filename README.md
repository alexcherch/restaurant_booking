# Restaurant Booking — «Тёплый вечер»

Веб-приложение для онлайн-бронирования столиков в ресторане. Учебный проект по теме DF2: публичный сайт ресторана, пошаговое бронирование с проверкой доступности столиков, личный кабинет клиента и административная панель для управления контентом и бронями.

**Стек:** Python 3.14, Django 6.1, PostgreSQL 17, Bootstrap 5.3, Docker / Docker Compose, pytest, ruff.

## Возможности

- **Публичная часть**
  - главная страница с информацией о ресторане, услугами, контактами и формой обратной связи;
  - страница «О ресторане»: история, миссия, ценности, команда и галерея;
  - страница контактов с сохранением сообщений в БД и honeypot-защитой от спама;
  - адаптивная вёрстка на локально подключённом Bootstrap 5.3.
- **Бронирование**
  - выбор даты, времени, количества гостей и зоны;
  - список свободных столиков с учётом вместимости и занятости на выбранный интервал;
  - подтверждение брони с комментарием и переходом на страницу деталей;
  - статусы: «Ожидает подтверждения», «Подтверждено», «Отменено», «Завершено»;
  - защита от двойного бронирования на уровне приложения (`transaction.atomic`, `select_for_update`) и базы данных (PostgreSQL `ExclusionConstraint` через `btree_gist`).
- **Личный кабинет**
  - регистрация и вход по email, смена пароля;
  - редактирование профиля;
  - история броней, просмотр деталей, изменение и отмена активных броней с учётом дедлайна.
- **Административная панель**
  - пользователи (`accounts.User`);
  - зоны, столики и брони с действиями «Подтвердить», «Завершить», «Отменить»;
  - услуги, команда, галерея;
  - настройки сайта `SiteSettings` (singleton: контакты, часы работы, правила бронирования, тексты);
  - сообщения обратной связи с действием «Отметить как обработанные».
- **Демо-данные** — команда `seed_demo` наполняет сайт зонами, столиками, услугами, командой, галереей и настройками.

## Быстрый старт с Docker Compose

Требуется установленный Docker Desktop (или Docker Engine + Compose).

```bash
git clone git@github.com:alexcherch/restaurant_booking.git
cd restaurant_booking

cp .env.template .env
# Укажите в .env свой SECRET_KEY и DB_PASSWORD
python3 -c "import secrets; print(secrets.token_urlsafe(50))"

docker compose up -d --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py seed_demo
docker compose exec web python manage.py createsuperuser
```

Сайт будет доступен по адресу <http://127.0.0.1:8000/>, админка — <http://127.0.0.1:8000/admin/>.

Полезные команды:

```bash
docker compose ps                 # статус контейнеров
docker compose logs -f web        # логи Django
docker compose restart web        # перезапуск после добавления шаблонов
docker compose down               # остановить (данные БД сохранятся в volume)
docker compose down -v            # остановить и удалить БД (сброс данных)
```

> `docker compose` читает `DB_NAME`, `DB_USER`, `DB_PASSWORD` из `.env` для контейнера PostgreSQL.
> Если изменить эти значения после первого запуска, нужно пересоздать volume: `docker compose down -v`.
> Внутри Compose для `web` автоматически задаётся `DB_HOST=db`.

## Локальный запуск без Docker

1. Установите Python 3.14 и PostgreSQL 17, создайте базу и пользователя.
2. Создайте `.env` на основе `.env.template` и укажите `DB_HOST=localhost`.
3. Выполните:

```bash
python3.14 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

python manage.py migrate
python manage.py seed_demo
python manage.py createsuperuser
python manage.py runserver
```

## Production-запуск (Gunicorn + Nginx)

Для запуска, близкого к production, подготовлен `docker-compose.prod.yml`:

- `web` собирается из `Dockerfile`, выполняет `migrate`, `collectstatic` и запускает `gunicorn` (воркеры задаются `GUNICORN_WORKERS`);
- `nginx` отдаёт статику из `/static/` и медиа из `/media/`, проксирует остальные запросы на `web:8000`;
- порт приложения наружу публикует только `nginx` (`NGINX_PORT`, по умолчанию `80`), порт PostgreSQL не публикуется;
- в контейнере принудительно задан `DEBUG=False`;
- WhiteNoise подключён как резервный механизм раздачи статики.

Перед запуском в `.env` укажите:

```dotenv
DEBUG=False
ALLOWED_HOSTS=your-domain.ru,www.your-domain.ru
CSRF_TRUSTED_ORIGINS=https://your-domain.ru,https://www.your-domain.ru
SECRET_KEY=<длинная случайная строка>
DB_PASSWORD=<надёжный пароль>
```

Запуск:

```bash
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec web python manage.py seed_demo
docker compose -f docker-compose.prod.yml exec web python manage.py createsuperuser
```

Для локальной проверки production-конфигурации можно задать `NGINX_PORT=8080` и открыть <http://127.0.0.1:8080/>.
Для HTTPS рекомендуется терминировать TLS на внешнем reverse-proxy и передавать заголовок `X-Forwarded-Proto: https` (он уже учитывается в `config/settings.py`). Production-стек использует отдельные volume `postgres_data_prod`, `staticfiles` и `media`.

## Переменные окружения

| Переменная | Назначение | Пример |
|---|---|---|
| `SECRET_KEY` | Секретный ключ Django (обязателен) | случайная строка |
| `DEBUG` | Режим отладки | `True` / `False` |
| `ALLOWED_HOSTS` | Разрешённые хосты через запятую | `localhost,127.0.0.1` |
| `CSRF_TRUSTED_ORIGINS` | Доверенные origin для CSRF через запятую | `https://example.com` |
| `DB_NAME` | Имя базы PostgreSQL | `restaurant_booking` |
| `DB_USER` | Пользователь PostgreSQL | `restaurant_booking` |
| `DB_PASSWORD` | Пароль PostgreSQL | `replace-with-db-password` |
| `DB_HOST` | Хост PostgreSQL | `localhost` (в Compose — `db`) |
| `DB_PORT` | Порт PostgreSQL | `5432` |
| `EMAIL_BACKEND` | Backend отправки писем | `django.core.mail.backends.console.EmailBackend` |
| `DEFAULT_FROM_EMAIL` | Адрес отправителя | `noreply@restaurant-booking.local` |
| `GUNICORN_WORKERS` | Количество воркеров Gunicorn | `2` |
| `NGINX_PORT` | Внешний порт Nginx в `docker-compose.prod.yml` | `80` |

## Демо-данные

```bash
python manage.py seed_demo
```

Команда идемпотентна — повторный запуск не создаёт дублей. Она создаёт:

- настройки ресторана «Тёплый вечер» (контакты, часы работы, правила бронирования, тексты);
- 5 услуг для главной страницы;
- 3 сотрудников команды;
- 4 зоны («Основной зал», «У окна», «Летняя веранда», «Банкетный зал») и 16 столиков;
- 4 изображения галереи (генерируются через Pillow и сохраняются в `media/gallery/`).

## Бизнес-правила бронирования

- Длительность брони, шаг слотов, часы работы, горизонт бронирования (`max_booking_days`), лимит активных броней (`max_active_reservations`) и дедлайн изменения/отмены (`cancellation_deadline_hours`) задаются в `SiteSettings` и меняются через админку.
- Новая бронь получает статус `pending` («Ожидает подтверждения») и подтверждается менеджером в админке. При включённом `auto_confirm` бронь сразу получает статус `confirmed`.
- Активными считаются статусы `pending` и `confirmed`; только они занимают столик и учитываются в ограничении пересечений.
- При создании брони в транзакции блокируются строка пользователя и столика (`select_for_update`), затем повторно проверяются лимит активных броней и пересечения по времени. Дополнительно PostgreSQL не позволяет вставить пересекающуюся активную бронь того же столика благодаря `ExclusionConstraint` на `tstzrange(start_at, end_at, '[)')`.
- Изменить или отменить бронь можно не позднее чем за `cancellation_deadline_hours` часов до начала.

## Тесты и проверка кода

```bash
source .venv/bin/activate
ruff check .
ruff format --check .

pytest                    # с отчётом покрытия
pytest -q --no-cov        # быстрый прогон
```

Тесты покрывают модели и ограничения БД, формы, сервисы бронирования, права доступа, сценарии бронирования и личного кабинета, админку, обратную связь и команду `seed_demo`.

CI настроен в `.github/workflows/ci.yml`: при push и pull request в `main`/`develop` запускаются ruff, `manage.py check`, проверка миграций, `collectstatic` и pytest с сервисом PostgreSQL 17.

## Структура проекта

```text
restaurant_booking/
├── accounts/              # кастомный User (вход по email), регистрация, профиль, смена пароля
├── booking/               # Zone, Table, Reservation, сервисы доступности, формы, views, шаблоны
│   ├── services.py        # правила бронирования, доступность столиков, создание/изменение/отмена
│   └── migrations/0002_*  # BtreeGistExtension + ExclusionConstraint
├── config/                # settings, urls, wsgi/asgi
├── core/                  # SiteSettings, Service, TeamMember, GalleryImage, ContactMessage
│   ├── context_processors.py
│   └── management/commands/seed_demo.py
├── static/                # main.css и локальный Bootstrap 5.3
├── templates/             # base.html, публичные страницы, общие partials
├── media/                 # загруженные изображения (не коммитится)
├── Dockerfile
├── docker-compose.yml
├── docker-compose.prod.yml
├── nginx/nginx.conf       # раздача static/media и проксирование на Gunicorn
├── requirements.txt       # Django, gunicorn, Pillow, psycopg, python-dotenv, whitenoise
├── requirements-dev.txt   # + pytest, pytest-django, pytest-cov, ruff
├── .env.template
└── pyproject.toml
```

## Основные маршруты

| URL | Имя | Описание |
|---|---|---|
| `/` | `core:home` | Главная страница |
| `/about/` | `core:about` | О ресторане |
| `/contacts/` | `core:contacts` | Контакты и форма обратной связи |
| `/health/` | `core:health` | JSON health-check |
| `/accounts/register/` | `accounts:register` | Регистрация |
| `/accounts/login/` | `accounts:login` | Вход по email |
| `/accounts/profile/` | `accounts:profile` | Личный кабинет и список броней |
| `/accounts/password/` | `accounts:password_change` | Смена пароля |
| `/booking/` | `booking:create` | Выбор параметров бронирования |
| `/booking/tables/` | `booking:available` | Свободные столики и подтверждение |
| `/booking/<id>/` | `booking:detail` | Детали брони |
| `/booking/<id>/edit/` | `booking:edit` | Изменение брони |
| `/booking/<id>/cancel/` | `booking:cancel` | Отмена брони (POST) |
| `/admin/` | — | Административная панель |

## Администрирование

- `/admin/` — стандартная админка Django с русской локализацией.
- `SiteSettings` — singleton: запись всегда одна, повторное добавление и удаление запрещены.
- В разделе «Брони» доступны фильтры по статусу, зоне и дате, поиск по клиенту и комментарию, действия подтверждения, завершения и отмены.
- В разделе «Сообщения обратной связи» доступно действие «Отметить как обработанные».
