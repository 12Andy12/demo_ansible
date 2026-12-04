# Деплой на 195.225.110.62

Ansible ставит Docker на Ubuntu, обновляет пять уже существующих compose-проектов через `git fetch`, записывает `.env` и запускает их по порядку. Подключение — `root` по адресу `195.225.110.62`.

На сервере Ubuntu 26.04 и Python 3.14. Ansible из apt (2.10) на этом Python падает при сборе фактов. В проекте `ansible-core` 2.21 ставится через uv:

```bash
uv sync
uv run ansible --version
```

В выводе должно быть `core 2.21`, не `2.10`. Дальше все команды Ansible запускаются так же, через `uv run`.

Каталоги на сервере уже должны быть клонами с `origin`:

| Каталог | Репозиторий |
|---|---|
| `/root/demo_project/demo_infrastructure` | `git@github.com:12Andy12/demo_infrastructure.git` |
| `/root/demo_project/demo_monitoring` | `git@github.com:12Andy12/demo_monitoring.git` |
| `/root/demo_project/demo_fast_api` | `git@github.com:12Andy12/demo_fast_api.git` |
| `/root/demo_project/demo_mail` | `git@github.com:12Andy12/demo_mail.git` |
| `/root/demo_project/demo_react` | `git@github.com:12Andy12/demo_react.git` |

Порядок запуска: infrastructure, monitoring, API, почтовый воркер, фронт. Воркер подключается к сети `broker`, которую создаёт compose API, поэтому каталог `demo_mail` на сервере уже должен быть клоном до деплоя. Остановка идёт в обратную сторону и только командой `docker compose stop`. `docker compose down` не используется: он снимает сети `edge`, `observability`, `fast-api` и `broker`. Volume не удаляются: там Postgres, Redis, MinIO, сертификаты Caddy и пароль Grafana.

Сайты: <https://project.devlinks.ru> и <https://monitor.devlinks.ru>.

## Перед первым запуском

Команды ниже выполняются из корня этого репозитория.

1. С ноутбука должен открываться SSH: `ssh root@195.225.110.62`.

2. Проверьте DNS. Обе A-записи должны быть `195.225.110.62`. Wildcard-записи нет.

   ```bash
   dig +short A project.devlinks.ru monitor.devlinks.ru
   ```

   Пока записи смотрят в другое место, деплой не запускайте: Caddy не выпустит сертификат. Плейбук сравнивает их сам и останавливается до изменений на сервере.

3. Секреты лежат в `inventory/group_vars/all/vault.yml`. Файл в `.gitignore`. Если его ещё нет:

   ```bash
   scripts/init-vault.sh
   ```

   Впишите настоящие `vault_coin_market_cap_api_key`, `vault_smtp_user` и `vault_smtp_password`. Логин SMTP — номер ресурса Selectel, пароль — от этого ящика (`SMTP_USER` и `SMTP_PASSWORD` в `.env` воркера). Остальные значения скрипт уже генерирует: пароли Postgres, Redis, MinIO, `SECRET_KEY` и пароль Grafana. Плейсхолдеры из `.env.example` (`strong_password`, `redis_strong_password`, `minio_strong_password`, `minio_user`, `change_me`) на сервер класть нельзя.

   Посмотрите пароль Grafana и сохраните его. После первого старта он записывается в volume, и смена `vault_grafana_admin_password` уже созданный volume не обновляет.

4. Зашифруйте vault до деплоя. После этого плейбуки запускаются с `--ask-vault-pass`.

   ```bash
   uv run ansible-vault encrypt inventory/group_vars/all/vault.yml
   ```

## Деплой

```bash
uv run ansible-playbook playbooks/deploy.yml --ask-vault-pass
```

Плейбук можно запускать повторно. Без дополнительной переменной каждый каталог переключается на верхушку своего `origin`. Нужный коммит, тег или ветка:

```bash
uv run ansible-playbook playbooks/deploy.yml --ask-vault-pass -e demo_revision=<sha|ветка|тег>
```

На сервере снаружи остаются порты 22, 80 и 443. UDP 51820 lockdown не удаляет и сам не добавляет: его открывает плейбук WireGuard, а следующий деплой это правило не снимает и из-за него Docker не перезапускает. Порт 8010 снаружи не открывается. После запуска плейбук проверяет сети, состояние контейнеров, что Postgres, Redis, RabbitMQ, API и MinIO не слушают публичный адрес, HTTPS обоих сайтов и что сертификат не самоподписанный. `https://project.devlinks.ru/api/v1/user/me` без токена должен ответить 401. Воркер писем наружу порты не публикует: живость — `127.0.0.1:8080/health` внутри контейнера.

## WireGuard

Отдельный плейбук, не часть деплоя сайта. Caddy, compose и сети `edge` / `observability` он не трогает. vLLM, драйвер NVIDIA и проброс `8010` на Windows тоже не ставит.

Сервер — единственный peer с белым IP: `10.10.0.1/24`, UDP `51820`. Домашние ПК за NAT сами начинают соединение. На сервере у каждого peer в `AllowedIPs` только его адрес: `10.10.0.2/32` и место под `10.10.0.3/32`. `Endpoint` и `PersistentKeepalive` в конфиге сервера нет. `AllowedIPs 0.0.0.0/0` нет, сервер не становится шлюзом в интернет. Публично добавляется только UDP `51820`. Порт `8010` наружу не открывается: vLLM на домашнем ПК слушает адрес туннеля.

Приватный ключ сервера генерируется на сервере командой `wg genkey`, если файла ещё нет. В git он не попадает. Копия лежит в `inventory/group_vars/all/wireguard_server_key.yml`, файл в `.gitignore` и зашифрован ansible-vault тем же паролем, что и `vault.yml`. Повторный запуск существующий ключ не перезаписывает. Если файл на сервере пропал, а копия в vault на месте, ключ восстанавливается из vault, а не создаётся заново. Пока `wg0.conf` не менялся, интерфейс не перезапускается: новые peer применяются через `wg syncconf`.

В инвентарь кладутся только публичные ключи домашних peer: `inventory/group_vars/all/wireguard.yml`. Пустая строка значит, что слот ещё не занят. Приватные ключи Windows плейбук не генерирует и не хранит. Блок для приложения WireGuard на Windows — в `playbooks/wireguard.inventory.example.yml`. Публичный ключ сервера плейбук печатает в конце; `Endpoint` клиента — `195.225.110.62:51820`.

```bash
uv run ansible-playbook playbooks/wireguard.yml --ask-vault-pass
```

`--ask-vault-pass` нужен, чтобы зашифровать ключ сервера. Плейбук проверяет, что `wg0` поднят и слушает `51820/udp`. Домашний ПК для этой проверки не нужен.

Когда туннель на Windows включён, с сервера:

```bash
wg show
ping 10.10.0.2
curl http://10.10.0.2:8010/health
```

`wg show` должен показать handshake с `10.10.0.2/32`. `ping` проверяет туннель. `curl` проверяет vLLM на домашнем ПК. Пока туннель или нода не подняты, эти две команды с сервера не ответят, и плейбук их не запускает.

## Остановка

```bash
uv run ansible-playbook playbooks/stop.yml --ask-vault-pass
```

Останавливаются `demo_react`, `demo_mail`, `demo_fast_api`, `demo_monitoring`, `demo_infrastructure`. Сети и volume остаются.
