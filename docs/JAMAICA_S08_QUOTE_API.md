# S08 — HTTP граница автоматической проверки

S07 отделяет проверку стоимости от оплаты. S08 реализует WSGI-фабрику backend.preview_quote_api.create_app для POST /v1/preview-quotes, не создающую бронь и не списывающую деньги.

Production prerequisites: настоящий аутентификатор сессий покупателя; разрешённый read-only адаптер BG, выдающий свежую котировку и точное подтверждение обоих рейсов/номеров; приватная долговременная база; общий с действующими сборщиками лимитер и блокировка (включая паузы 429); HTTPS reverse proxy с ограниченными workers, размером тела, тайм-аутами; проверка источника и маршрута. Permit должен удерживать общую блокировку и резервировать лимит атомарно. Не используйте nullcontext или тестовый supplier в production. Ошибки 429/503 должны сохранять операторский HOLD. Не храните сессии/ключи в GitHub.

API на этом этапе только для точного состава 2 взрослых (BG p_). ANEX an_ и остальные составы не подменяются расчётом пары. Семейный price-only API и интеграция ANEX остаются отдельными задачами. Никакой реальной активации, endpoint или домен не выдумывается.

Тестирование: python3 -B -m unittest -v backend.test_preview_quote_api. Тестовый адаптер из существующих unit fixtures, без сети.

S10: optional quote_lookup=repo.get_offer_for_buyer enables authenticated GET /v1/private-quotes/<tour_id> for a previously generated, unexpired private quote. Lookup never calls the supplier, never extends expiry and does not return buyer or internal hotel IDs. Without an injected lookup the route fails closed. Real session verifier and deployment remain required.
