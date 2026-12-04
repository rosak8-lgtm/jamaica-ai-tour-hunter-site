# S12 — запуск автоматической котировки (приватный сервер)

Публичный GitHub Pages не исполняет Python. S12 добавляет WSGI entrypoint backend.quote_runtime:create_application(), не развертывает службу и не создаёт реальные котировки.

Вне публичного checkout создайте приватную директорию 0700 под владельцем сервиса. В ней runtime.json и adapter.py (0600, обычные файлы, один hardlink). JSON имеет поля schema=jamaica.quote-runtime.v1, enabled=false, catalog_root (абсолютный путь к существующему checkout), db_path (абсолютный путь к приватной БД вне каталога), adapter_sha256 (SHA256 проверенного adapter.py). Адаптер — приватный, независимо проверенный код, НЕ пользовательская загрузка. build_adapters() возвращает supplier (реальный разрешённый check_preview), authenticate (проверяет настоящую сессию), permit (атомарный общий с ботами лимитер и lock, сохраняет HOLD). Никаких demo/nullcontext в production. Подготовленный код не предоставляет этих адаптеров.

Проверка без выполнения adapter.py и без сетевых запросов:
python3 -B -m backend.quote_runtime --check /absolute/private/runtime.json

Даже PASS означает только правильность конфигурации, прав, синтаксиса и SHA; не подтверждает разрешение оператора, наличие мест, сессию, HTTPS и готовность продажи. При фактической готовности трёх адаптеров владелец может запустить под проверенным WSGI сервером на loopback, например gunicorn с отдельным приватным конфигом и JAMAICA_QUOTE_RUNTIME_CONFIG. Reverse proxy HTTPS, ограничения запросов/таймаутов и внешний smoke обязательны до включения флага checkout. Служба и публичный адрес не создаются этим релизом. Не передавать ключи, runtime.json, БД или adapter.py в публичный репозиторий.

Тесты: python3 -B -m unittest -v backend.test_quote_runtime. Синтетический adapter только в временных тестах.

S13: BGReadOnlyPriceClient exposes sanitized SupplierHold(status, seconds) for 401/403/429/503 and latches the individual client instance. No automatic retry on that instance; create a new one only after the authorized shared limiter allows it. The private permit must catch SupplierHold inside its shared lock, persist the operator cooldown without shortening an existing hold, and re-raise. The HTTP boundary maps it to a generic 503, not a false no-inventory response. This is a transport signal, not a deployed shared limiter; no live requests or operator authorization are established by these tests.
