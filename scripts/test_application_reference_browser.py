"""Browser regression with an intercepted synthetic feed, never published."""
import functools
import json
import threading
from datetime import datetime,timedelta,timezone
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass

def check_route_choices(browser, base, feed, row):
    cities = ["Абакан", "Барнаул", "Екатеринбург", "Казань", "Москва", "Омск", "Сочи"]
    countries = ["Турция", "Вьетнам"]
    rows = [
        dict(row, origin=city, country=country, id=f"an_{2*i+j:024x}")
        for i, city in enumerate(cities) for j, country in enumerate(countries)
    ]
    with browser.new_context() as context:
        page = context.new_page()
        page.route("**/anex-reference.json", lambda route: route.fulfill(json=dict(feed, previews=rows)))
        page.route("**/tour-visual-evidence.json", lambda route: route.fulfill(json={"entries":[]}))
        page.goto(base, wait_until="domcontentloaded")
        page.locator("#departure").select_option("Иркутск")
        page.locator("#liveCityMore summary").wait_for()
        assert page.locator("#liveCityChoices button").count() == 5
        page.locator("#liveCityMore summary").click()
        page.locator("#liveCityMore button").last.wait_for()
        assert page.locator("#liveCityMore button").count() == 2
        page.locator("#liveCityMore button[data-origin='Сочи']").click()
        assert page.locator("#departure").input_value() == "Сочи"
        page.locator("#departure").select_option("Иркутск")
        page.locator("#otherOriginCountryMore summary").click()
        tail = page.locator("#otherOriginCountryMore button")
        tail.last.wait_for()
        assert page.locator("#otherOriginCountryChoices button").count() == 12
        assert tail.count() == 2
        tail.filter(has_text="Сочи → Турция").click()
        assert page.locator("#departure").input_value() == "Сочи"
        assert page.locator("#destination").input_value() == "Турция"
        assert page.locator("#adults").input_value() == "2"
        page.locator("#previewCards [data-preview-id='an_00000000000000000000000c']").wait_for()
        assert page.locator("#otherOriginCountryMore").is_hidden()


def check_quick_cache_browser(browser,base):
    """No supplier or third-party network. UI must paint cache rows before
    the held POST is released; a tab reload must reuse fresh row evidence."""
    from urllib.parse import urlparse
    now=datetime.now(timezone.utc); stamp=now.isoformat()
    date=(now+timedelta(days=30)).date().isoformat()
    row={"id":"bg_"+"b"*24,"hotel_id":"100000000000","hotel":"Cache Race Hotel",
         "origin":"Иркутск","country":"Вьетнам","resort":"Нячанг","room":"DBL",
         "depart_date":date,"nights":9,"status":"BG_API_PRICE_REFERENCE_ONLY",
         "price_source":"BG_OFFICIAL_API_DIRECT_ECONOMY","price_reference_party":"TWO_ADULTS",
         "price_reference_rub":150000,"price_observed_at_utc":stamp,
         "bookable":False,"quote_verified":False,"availability_verified":False,"flight_verified":False,
         "evidence":{"evidence_type":"REPLAYED_OFFICIAL_BG_API","priority_price_list":True,
                     "direct_economy_both_directions":True,"hotel_quota_positive":True,
                     "visual_proof":False,"observed_at_utc":stamp,"catalog_observed_at_utc":stamp}}
    empty={"schema":"jamaica.bg-api-reference-catalog.v1","source_verified":True,
           "bookable":False,"quote_verified":False,"refreshed_at_utc":stamp,"previews":[]}
    result={"status":"CACHE_HIT","provider_requests":0,"count":1,"results":[row],
            "results_are_reference_only":True,"booking_allowed":False,"verified_count":0}
    scopes={"status":"SCOPES_READY","observed_at_utc":stamp,"provider_requests":0,
            "origins":[{"origin":"Иркутск","countries":["Вьетнам"]}]}
    headers={"Access-Control-Allow-Origin":"*","Access-Control-Allow-Methods":"GET,POST,OPTIONS",
             "Access-Control-Allow-Headers":"Content-Type"}
    with browser.new_context(viewport={"width":1366,"height":768}) as context:
        page=context.new_page(); pending=[]; calls=[]
        def route(r):
            u=urlparse(r.request.url); path=u.path
            if u.hostname=="jamaica-api.zordek555-6c3.workers.dev":
                if r.request.method=="OPTIONS":r.fulfill(status=204,headers=headers);return
                calls.append((path,r.request.method))
                if path=="/api/scopes":r.fulfill(status=200,headers=headers,json=scopes);return
                if path=="/api/catalog":r.fulfill(status=200,headers=headers,json=empty);return
                if path=="/api/search":r.fulfill(status=200,headers=headers,json=result);return
                if path=="/api/jobs" and r.request.method=="POST":pending.append(r);return
                r.abort();return
            if u.hostname=="127.0.0.1":
                if path=="/departure-geo-config.json":
                    r.fulfill(json={"schema":"jamaica.departure-geo-config.v1","enabled":False,"endpoint":""});return
                if path=="/bg-api-reference.json":r.fulfill(json=empty);return
                if path=="/tour-visual-evidence.json":r.fulfill(json={"entries":[]});return
                if path=="/anex-reference.json":r.fulfill(status=404,body="");return
                r.continue_();return
            r.abort()
        page.route("**/*",route)
        page.goto(base,wait_until="domcontentloaded")
        page.locator("#departure").select_option("Иркутск")
        page.wait_for_function("Array.from(document.querySelectorAll('#countryDatalist option')).some(x=>x.value==='Вьетнам')",timeout=10000)
        page.locator("#destination").fill("Вьетнам")
        page.locator("#dateFrom").fill(date)
        page.locator("#dateTo").fill(date)
        page.locator("#tourSearchForm button[type=submit]").click()
        card=page.locator("#previewCards [data-preview-id='"+row["id"]+"']")
        card.wait_for(timeout=7000)
        page.wait_for_function("document.querySelector('#demandSearchMessage').textContent.includes('Первые карточки отрисованы за')",timeout=3000)
        assert pending and ("/api/search","GET") in calls
        assert "Проверка завершена за" not in page.locator("#demandSearchMessage").inner_text()
        assert page.locator("#demandFirstCardLink").is_visible()
        pending[0].fulfill(status=200,headers=headers,json=dict(result,status="COMPLETE"))
        page.wait_for_function("document.querySelector('#demandSearchMessage').textContent.includes('Проверка завершена за')",timeout=5000)
        assert card.get_attribute("data-visual-verified")=="API_PRIORITY_DIRECT_ECONOMY"
        page.wait_for_function("Boolean(sessionStorage.getItem('jamaica.bg.reference-query-session.v1'))",timeout=5000)
        posts=sum(method=="POST" for _,method in calls)
        page.goto(base+"?country="+row["country"],wait_until="domcontentloaded")
        page.locator("#previewCards [data-preview-id='"+row["id"]+"']").wait_for(timeout=7000)
        assert sum(method=="POST" for _,method in calls)==posts
        print("JAMAICA_QUICK_FIRST_CARD_BEFORE_POST_AND_SESSION_RELOAD_PASS")


def main():
    now=datetime.now(timezone.utc)
    stamp=now.isoformat()
    row={"id":"an_"+"a"*24,"status":"ANEX_RECALCULATED_PRICE_REFERENCE_ONLY",
         "origin":"Иркутск","country":"Турция","hotel":"V53 TEST HOTEL","room":"DBL",
         "resort":"TEST RESORT","depart_date":(now+timedelta(days=7)).date().isoformat(),
         "nights":7,"price_reference_rub":120000,"price_reference_party":"TWO_ADULTS",
         "price_source":"ANEX_AGENT_RECALCULATION","price_observed_at_utc":stamp,
         "evidence":{"evidence_type":"AUTHORIZED_LIVE_OPERATOR_RESPONSE","synthetic":False,
           "flight_filter_verified":True,"no_stop_sale_filter_verified":True,"cheapest_eligible_selected":True,
           "outbound_transfer_confirmed":True,"return_transfer_confirmed":True,"recalculated_total_observed":True,
           "mandatory_fees_included":True,"same_itinerary_verified":True,"observed_at_utc":stamp},
         "bookable":False,"quote_verified":False,"availability_verified":False,"flight_verified":False}
    feed={"schema":"jamaica.anex-reference-catalog.v1","refreshed_at_utc":stamp,
          "source_verified":True,"publication_approved":True,"bookable":False,"quote_verified":False,"previews":[row]}
    server=ThreadingHTTPServer(("127.0.0.1",0),Quiet)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base="http://127.0.0.1:"+str(server.server_address[1])+"/"
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            page.route("**/anex-reference.json",lambda route:route.fulfill(status=200,content_type="application/json",body=json.dumps(feed)))
            page.goto(base,wait_until="domcontentloaded")
            page.locator("#departure").select_option("Иркутск")
            page.locator("#destination").fill("Турция")
            page.locator("#tourSearchForm button[type=submit]").click()
            card=page.locator("#previewCards [data-preview-id='"+row["id"]+"']")
            card.wait_for(timeout=25000)
            assert card.get_attribute("data-visual-verified")=="APPLICATION_PRICE_AND_FILTERS"
            assert "Проверено JAMAICA" in card.inner_text()
            assert "ЛУЧШАЯ ЦЕНА" not in card.inner_text()
            link=card.locator('a[href^="application-detail.html?id="]').first
            link.click()
            page.wait_for_url("**/application-detail.html?id=*")
            page.locator("#details").wait_for(state="visible")
            assert "120" in page.locator("#price").inner_text()
            assert "двух взрослых" in page.locator("#price").inner_text()
            row["price_reference_rub"]=123450
            page.locator("#refresh").click()
            page.wait_for_function("document.getElementById('price').textContent.replace(/\\s/g,'').includes('123450')")
            page.goto(base+"application-detail.html?id="+row["id"]+"&adults=2&kids=1&rooms=2%3A6")
            page.locator("#details").wait_for(state="visible")
            assert page.locator("#price").inner_text()=="Требуется отдельный расчёт"
            feed["previews"]=[]
            page.locator("#refresh").click()
            page.wait_for_function("document.getElementById('heading').textContent.includes('недоступен')")
            assert page.locator("#details").is_hidden()
            feed["previews"]=[row]
            page.locator("#refresh").click()
            page.locator("#details").wait_for(state="visible")
            assert page.locator("#price").inner_text()=="Требуется отдельный расчёт"
            check_route_choices(browser, base, feed, row)
            check_quick_cache_browser(browser,base)
            browser.close()
    finally:server.shutdown();server.server_close()
    print("JAMAICA_V53_SECOND_SOURCE_BROWSER_PASS")

if __name__=="__main__":main()

