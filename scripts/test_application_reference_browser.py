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
            browser.close()
    finally:server.shutdown();server.server_close()
    print("JAMAICA_V53_SECOND_SOURCE_BROWSER_PASS")

if __name__=="__main__":main()
