# Чистый график — локальная CRM уборки

Веб-приложение для администратора: справочники городов, магазинов и уборщиков, месячное расписание, карта магазинов и выгрузка отчёта в Excel. Уборщики не входят в систему. Основной интерфейс и административная часть Django настроены на русский язык.

## Состав первой версии

- Вход администратора через штатную аутентификацию Django.
- Города Кемерово и Томск создаются миграцией; новые города добавляются через раздел «Пользователи системы» → «Города» в административной части.
- Карточки магазинов и сотрудников, архивирование без физического удаления и привязки сотрудников к магазинам.
- Расписание по дням месяца, ручное время, выходные, комментарии и замены. Пересекающиеся интервалы одного сотрудника отклоняются.
- Яндекс.Карты JavaScript API 2.1, группировка точек и выбор координат нажатием на карту.
- Выгрузка `.xlsx` с подробным листом и сводкой по сотрудникам.

Импорт Excel, кабинеты уборщиков, зарплата, рассылки и сложные роли не входят в эту версию.

## Базовые версии

Для Debian 13 используйте системный Python 3.13 и PostgreSQL 17; Django 5.2 поддерживает Python 3.13 и PostgreSQL 14 и новее. Точные версии зависимостей Python зафиксированы диапазонами в `requirements.txt`.

## Запуск на Linux

### 1. Установить системные пакеты

На Debian 13 установите системный Python, `pip`, PostgreSQL и Nginx:

```bash
apt update
apt install -y python3 python3-pip postgresql nginx git
```

### 2. Создать базу и пользователя PostgreSQL

Выполните в `psql` под системным администратором PostgreSQL:

```sql
CREATE ROLE cleaning LOGIN PASSWORD 'укажите-длинный-уникальный-пароль';
CREATE DATABASE cleaning OWNER cleaning ENCODING 'UTF8';
```

Пароль вводится вручную на сервере и не добавляется в репозиторий.

### 3. Установить приложение в системный Python

```bash
cd /opt/cln
python3 -m pip install --break-system-packages -r requirements.txt
cp .env.example .env
```

Debian защищает системную установку Python; флаг `--break-system-packages` снимает эту защиту и может привести к конфликту между `pip` и пакетами Debian. Используйте его только потому, что приложение устанавливается прямо в системный Python. Отредактируйте `.env`: задайте `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, параметры PostgreSQL и `CSRF_TRUSTED_ORIGINS`. Для генерации секрета выполните `python3 -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())'` и вставьте результат в `.env`. Не публикуйте этот файл; ограничьте права доступа к нему командой `chmod 600 .env`.

### 4. Подготовить базу и администратора

```bash
python3 manage.py migrate
python3 manage.py createsuperuser
python3 manage.py collectstatic --noinput
```

Команда `createsuperuser` запросит логин и пароль интерактивно. Пароль хранится штатным хешированием Django. Для постоянной работы подключите Gunicorn через systemd и Nginx по следующему разделу.

### 5. Открыть сайт по домену без порта

Порт `8000` используется только временным сервером разработки Django. Nginx принимает обычные запросы на порту 80 и передаёт их приложению Gunicorn через локальный сокет.

Сначала проверьте, что DNS-запись домена указывает на VPS. Затем установите systemd-службу и настройку Nginx:

```bash
cp /opt/cln/deploy/cleaning-crm.service.example /etc/systemd/system/cln-crm.service
cp /opt/cln/deploy/nginx.conf.example /etc/nginx/sites-available/cln-crm
nano /etc/nginx/sites-available/cln-crm
```

В конфигурации Nginx замените `example.com` на свой домен. Если сайт будет использоваться по HTTPS, убедитесь, что в `.env` указаны домен без схемы в `DJANGO_ALLOWED_HOSTS` и `https://ваш-домен` в `CSRF_TRUSTED_ORIGINS`.

Если на сервере активен стандартный сайт Nginx, отключите его ссылку перед включением CRM, чтобы запросы домена попадали в нужный сайт. Подготовьте каталоги и включите службы:

```bash
mkdir -p /opt/cln/media
chown -R www-data:www-data /opt/cln/media
chmod 600 /opt/cln/.env
rm -f /etc/nginx/sites-enabled/default
ln -s /etc/nginx/sites-available/cln-crm /etc/nginx/sites-enabled/cln-crm
nginx -t
systemctl daemon-reload
systemctl enable --now cln-crm nginx
systemctl reload nginx
```

После настройки DNS сайт откроется по `http://ваш-домен/` без `:8000`. Для HTTPS установите сертификат после того, как домен уже открывается по HTTP:

```bash
apt install -y certbot python3-certbot-nginx
certbot --nginx -d ваш-домен
```

Затем используйте `https://ваш-домен/` и проверьте, что этот адрес указан в `CSRF_TRUSTED_ORIGINS`.

## Яндекс.Карты

Карта магазинов и выбор координат используют JavaScript API Яндекс.Карт 2.1. Создайте и активируйте ключ JavaScript API; в ограничениях ключа разрешите домен CRM. Группировка точек встроена в API и не требует отдельного модуля с jsDelivr. Ключ браузерного API виден браузеру по назначению. Владелец должен отдельно проверить актуальные условия и тариф Яндекса для закрытой административной CRM. Официальная документация: [подключение API 2.1](https://yandex.ru/dev/jsapi-v2-1/doc/ru/v2-1/dg/concepts/load), [группировка точек](https://yandex.ru/dev/jsapi-v2-1/doc/ru/v2-1/ref/reference/Clusterer).

Ключ задаётся главным администратором в разделе «Настройки». Можно указать резервное значение в `YANDEX_MAPS_API_KEY` в `.env`. Не помещайте реальный ключ в исходный код и не передавайте его в отчёты или демонстрационные данные. При недоступной карте остальные разделы CRM продолжают работать; координаты можно ввести в карточке магазина вручную.

Загрузка ограничена 30 секундами. Если браузер не может скачать API, на карте появится сообщение о соединении и кнопка повторной загрузки. Ошибка загрузки сама по себе не означает, что ключ неверный. После обновления файлов карты выполните `python3 manage.py collectstatic --noinput` и перезапустите службу `cln-crm`.

## Обслуживание

После обновления приложения выполните из каталога проекта:

```bash
git pull
python3 -m pip install --break-system-packages -r requirements.txt
python3 manage.py migrate
python3 manage.py collectstatic --noinput
systemctl restart cln-crm
systemctl reload nginx
```

Пример ежедневной резервной копии PostgreSQL:

```bash
pg_dump --format=custom --file=/var/backups/cleaning-$(date +%F).dump cleaning
```

Сохраняйте копии каталога `media/` отдельно: в нём находятся фотографии сотрудников. Ограничьте доступ к резервным копиям и храните копию вне сервера. Восстановление базы:

```bash
createdb -O cleaning cleaning_restore
pg_restore --clean --if-exists --no-owner --dbname=cleaning_restore /путь/к/резервной-копии.dump
```

Для восстановления фотографий верните содержимое резервной копии в `media/` и проверьте владельца файлов, от которого запускается Gunicorn.

## Первый запуск и доступ

Вход доступен по адресу `/login/`. Используйте созданную учётную запись Django. Django Admin находится по адресу `/admin/`; в меню CRM он подписан «Пользователи системы». Первый запуск ориентирован на локальную сеть или VPN. При публикации в интернете отдельно настройте домен, HTTPS, межсетевой экран и ограничения доступа. Для рабочей конфигурации установите `DJANGO_DEBUG=false`.
