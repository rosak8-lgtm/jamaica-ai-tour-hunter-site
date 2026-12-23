#!/usr/bin/env python3
"""JAMAICA real Chromium navigation smoke test; safe localhost only.

Requires Python Playwright and downloaded Chromium; no Node or public network.
GET-only static files; does not contact any supplier API or submit payments.
"""
from __future__ import annotations

import functools
from base64 import b64decode
import http.server
import json
import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self,*args,**kwargs):
        pass

def ensure(cond,message):
    if not cond:raise AssertionError(message)

def check_duration_picker(page, picker, choices, done):
    """Test actual click target geometry, not just Playwright's visibility flag."""
    page.locator(picker+" summary").click()
    for value in ("5","9","180"):
        control=page.locator(choices+' input[value="'+value+'"]')
        control.scroll_into_view_if_needed()
        ensure(control.evaluate("""e=>{
          const r=e.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;
          const t=document.elementFromPoint(x,y);
          return r.width>0&&r.height>0&&(t===e||e.parentElement.contains(t));
        }"""),"DURATION_MENU_CLIPPED_"+picker+"_"+value)
        control.check()
    button=page.locator(done)
    button.scroll_into_view_if_needed()
    ensure(button.evaluate("""e=>{
      const r=e.getBoundingClientRect();
      return e.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
    }"""),"DURATION_DONE_CLIPPED_"+picker)
    button.click()
    ensure(page.locator(choices+" input:checked").count()==3,"DURATION_MULTI_SELECT_LOST")
    ensure(page.locator(picker).get_attribute("open") is None,"DURATION_DONE_NOT_CLOSED")

def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("JAMAICA_BROWSER_SMOKE_SKIP=PYTHON_PLAYWRIGHT_NOT_INSTALLED")
        return 3
    preview=json.loads((ROOT/"tour-previews.json").read_text(encoding="utf-8"))
    rows=preview.get("previews",[])
    ensure(isinstance(rows,list),"UNSAFE_PREVIEWS_ARRAY")
    # Synthetic receipts are used ONLY by Chromium localhost intercepts.
    # They are never written to GitHub, Oracle or any public JSON asset.
    today=datetime.now(timezone.utc).date().isoformat()
    # The legacy journey below explicitly selects Irkutsk, then tests an empty Moscow.
    # Do not mix other-origin fixture rows into this origin-specific scenario.
    candidate=[r for r in rows if r.get("origin")=="Иркутск" and r.get("status")=="REFERENCE_PRICE_LIST_ONLY"
               and r.get("depart_date","")>today and
               r.get("bookable") is False]
    per_country={}
    for row in candidate:
        group=per_country.setdefault(row["country"],[])
        if len(group)<18:group.append(row)
    test_rows=[row for group in per_country.values() for row in group][:290]
    counts={}
    for row in test_rows:
        counts[row["country"]]=counts.get(row["country"],0)+1
    test_country="Турция" if "Турция" in counts else next(iter(counts),"")
    fixture_checked_at=datetime.now(timezone.utc).isoformat()
    fixture_proofs={
        "schema":"jamaica.visual-selection.v1","bookable":False,
        "quote_verified":False,"availability_verified":False,
        "entries":[{
            "preview_id":r["id"],"observed_at_utc":fixture_checked_at,
            "route_best_price_seen":True,"both_green_planes_seen":True}
            for r in test_rows]
    }
    empty_proofs={**fixture_proofs,"entries":[]}
    # Registry fixtures distinguish available directions from current offers.
    scope_countries=sorted(set(counts)|{"Таиланд","Мальдивы"})
    scope_fixture={"status":"SCOPES_READY","scope_policy":"v3.3-origin-countries",
                   "observed_at_utc":fixture_checked_at,"provider_requests":0,
                   "origins":[{"origin":"Иркутск","countries":scope_countries},
                              {"origin":"Москва","countries":["Индия"]}]}
    def serve_scope(route):
        route.fulfill(status=200,headers={"Access-Control-Allow-Origin":"*"},
                      content_type="application/json",body=json.dumps(scope_fixture,ensure_ascii=False))

    handler=functools.partial(QuietHandler,directory=str(ROOT))
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    base="http://127.0.0.1:"+str(server.server_port)+"/"
    try:
        with sync_playwright() as playwright:
            try:
                browser=playwright.chromium.launch(headless=True,args=["--no-sandbox"])
            except Exception as exc:
                print("JAMAICA_BROWSER_SMOKE_HOLD=CHROMIUM_NOT_AVAILABLE")
                return 2
            try:
                # Failed initial root load must not look like permanent loading,
                # expose stale offers or leave the customer without contact.
                recovery=browser.new_page(viewport={"width":1365,"height":900})
                try:
                    recovery.route("**/departure-geo-config.json",lambda route:route.fulfill(
                        status=200,content_type="application/json",
                        body='{"schema":"jamaica.departure-geo-config.v1","enabled":false,"endpoint":""}'))
                    recovery.route("**/application-reference.json",lambda route:route.abort())
                    recovery.route("**/tour-visual-evidence.json",lambda route:route.fulfill(
                        status=200,content_type="application/json",body=json.dumps(empty_proofs)))
                    recovery.route("**/tour-previews.json",lambda route:route.fulfill(status=503,body="fixture"))
                    recovery.goto(base,wait_until="domcontentloaded")
                    recovery.wait_for_function(
                        "()=>document.querySelector('#searchProgress strong')?.textContent==='Не удалось загрузить каталог туров'",
                        timeout=18000)
                    ensure(recovery.locator("#previewCards article.offerCard").count()==0,
                           "ROOT_LOAD_FAILURE_DISPLAYED_UNVERIFIED_TOURS")
                    ensure(recovery.locator('#searchRecoveryActions a[href="tel:+79025695094"]').is_visible()
                           and recovery.locator('#searchRecoveryActions a[href="mailto:jamaica.ta@mail.ru"]').is_visible(),
                           "ROOT_LOAD_FAILURE_MANAGER_CONTACT_MISSING")
                    ensure(recovery.get_by_role("button",name="Повторить загрузку каталога",exact=True).is_visible(),
                           "ROOT_LOAD_FAILURE_RETRY_MISSING")
                    ensure("Это не означает, что туров нет" in recovery.locator("#searchProgress").inner_text(),
                           "ROOT_LOAD_FAILURE_MISREPRESENTED_AS_NO_AVAILABILITY")
                    print("ROOT_LOAD_FAILURE_CUSTOMER_RECOVERY_PASS")
                finally:
                    recovery.close()
                page=browser.new_page(viewport={"width":1365,"height":900})
                page.route("**/api/scopes",serve_scope)
                page.route("**/departure-geo-config.json",lambda route:route.fulfill(status=200,content_type="application/json",body='{"schema":"jamaica.departure-geo-config.v1","enabled":false,"endpoint":""}'))
                # Keep image-load tests deterministic: external photos stay on their
                # licensed origin in production, but CI serves only a valid pixel.
                pixel=b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/QRYAAAAASUVORK5CYII=")
                page.route("https://commons.wikimedia.org/wiki/Special:FilePath/**",
                  lambda route: route.fulfill(status=200,content_type="image/png",body=pixel))
                page.route("https://upload.wikimedia.org/**",
                  lambda route: route.fulfill(status=200,content_type="image/png",body=pixel))
                # Hotel photos must be identity verified: no unrelated country scenery.
                errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)[:220]))
                # FAIL-CLOSED: even 60,000 published source-only entries
                # MUST produce ZERO tour cards without the private route-first
                # badge and both-green verified bot sidecar.
                page.route("**/tour-visual-evidence.json",
                    lambda route: route.fulfill(status=200,
                        content_type="application/json",
                        body=json.dumps(empty_proofs,ensure_ascii=False)))
                page.goto(base,wait_until="domcontentloaded")
                page.wait_for_function(
                   "()=>document.querySelector('#visualProofNotice')?.textContent?.includes('Пока нет свежих проверенных вариантов')",
                   timeout=18000)
                ensure(page.locator("#previewCards article.offerCard").count()==0,
                       "UNVERIFIED_PRICE_LIST_TOURS_WERE_DISPLAYED")
                ensure(page.locator("#visualProofOnly").is_disabled() and
                       page.locator("#visualProofOnly").is_checked(),
                       "VISUAL_PROOF_MUST_BE_MANDATORY_NOT_OPTIONAL")
                ensure("Непроверенные" in page.locator("#visualProofNotice").inner_text(),
                       "MISSING_FAIL_CLOSED_EXPLANATION")
                if rows:
                    page.goto(base+"preview.html?id="+rows[0]["id"],
                              wait_until="domcontentloaded")
                    page.wait_for_function(
                        "()=>document.querySelector('#heading')?.textContent?.includes('Цена выбранного тура требует обновления')",
                        timeout=12000)
                    ensure(page.locator("#tripDetails").is_hidden() and
                           page.locator("#checkoutAside").is_hidden() and
                           page.locator("#quoteLink").is_hidden() and
                           page.locator("#recoverySearch").is_visible(),
                           "EXPIRED_PREVIEW_SHOWS_EMPTY_DETAILS_OR_CHECKOUT")
                    ensure(not page.locator("#quoteLink").get_attribute("href"),
                           "DIRECT_PREVIEW_URL_BYPASSED_VISUAL_GATE")
                    page.goto(base+"quote.html?preview="+rows[0]["id"]+
                              "&adults=2&kids=0",wait_until="domcontentloaded")
                    page.wait_for_function(
                        "()=>document.querySelector('#quoteNotice')?.textContent?.includes('нет свежего подтверждения')",
                        timeout=12000)
                    ensure(page.locator("#checkQuote").is_disabled(),
                           "DIRECT_PRICE_QUERY_BYPASSED_VISUAL_GATE")
                print("STRICT_PUBLIC_ZERO_CARDS_WITHOUT_BOT_PROOFS=PASS")
                # Independent regression: menu must remain clickable even when
                # catalogue is empty, on desktop, tablet and small mobile.
                for width in (1366,900,390,320):
                    picker_page=browser.new_page(viewport={"width":width,"height":768})
                    try:
                        picker_page.route("**/departure-geo-config.json",lambda route:route.fulfill(
                            status=200,content_type="application/json",body='{"schema":"jamaica.departure-geo-config.v1","enabled":false,"endpoint":""}'))
                        picker_page.route("**/tour-visual-evidence.json",lambda route:route.fulfill(
                            status=200,content_type="application/json",body=json.dumps(empty_proofs)))
                        picker_page.goto(base,wait_until="domcontentloaded")
                        check_duration_picker(picker_page,"#nightPicker","#nightChoices","#nightsDone")
                        picker_page.locator("#nightPicker summary").click()
                        picker_page.locator("#nightsClear").click()
                        picker_page.locator("#nightsDone").click()
                        if picker_page.locator("#filtersDisclosure").get_attribute("open") is None:
                            picker_page.locator("#filtersDisclosure summary").first.click()
                        check_duration_picker(picker_page,"#filterNightPicker","#filterNightChoices","#filterNightsDone")
                        ensure(picker_page.locator("#nightChoices input:checked").count()==3,
                               "DURATION_SIDEBAR_SYNC_LOST")
                        print("V135_DURATION_GEOMETRY_PASS viewport="+str(width),flush=True)
                    finally:
                        picker_page.close()
                # Independent local-only history fixture: no live proof, no offers.
                historical=browser.new_page(viewport={"width":390,"height":844})
                historical.route("**/api/scopes",serve_scope)
                try:
                    moment=datetime.now(timezone.utc)
                    future=(moment.date()+timedelta(days=14)).isoformat()
                    urgent=(moment.date()+timedelta(days=2)).isoformat()
                    item={"origin":"Иркутск","country":"Таиланд","date":future,
                          "nights":7,"observed_at_utc":(moment-timedelta(minutes=90)).isoformat(),
                          "count":5,"last_min_rub":85000}
                    history={"schema":"jamaica.recent-checked-dates.v1",
                             "classification":"HISTORICAL_SEARCH_ONLY_NOT_OFFERS",
                             "groups":[item,{**item,"date":urgent,"observed_at_utc":(moment-timedelta(minutes=31)).isoformat()}]}
                    historical.route("**/departure-geo-config.json",lambda route:route.fulfill(
                        status=200,content_type="application/json",body='{"schema":"jamaica.departure-geo-config.v1","enabled":false,"endpoint":""}'))
                    historical.route("**/tour-visual-evidence.json",lambda route:route.fulfill(
                        status=200,content_type="application/json",body=json.dumps(empty_proofs)))
                    historical.route("**/application-reference.json",lambda route:route.fulfill(
                        status=404,body=""))
                    historical.route("**/recent-checked-dates.json",lambda route:route.fulfill(
                        status=200,content_type="application/json",body=json.dumps(history,ensure_ascii=False)))
                    hotel_row={"id":"p_"+"a"*24,"hotel_id":"123456789","hotel":"History TEST","origin":"Иркутск",
                               "country":"Таиланд","date":future,"nights":7,"room":"DBL","resort":"",
                               "observed_at_utc":item["observed_at_utc"],"last_price_rub":85000}
                    hotel_history={"schema":"jamaica.recent-checked-hotels.v1","classification":"HISTORICAL_HOTELS_NOT_OFFERS",
                                   "rows":[hotel_row,{**hotel_row,"id":"p_"+"b"*24,"date":urgent,
                                             "observed_at_utc":(moment-timedelta(minutes=31)).isoformat()}]}
                    historical.route("**/recent-checked-hotels.json",lambda route:route.fulfill(
                        status=200,content_type="application/json",body=json.dumps(hotel_history,ensure_ascii=False)))
                    historical.goto(base,wait_until="domcontentloaded")
                    # Explicit search should surface historical hotels even before a date chip is clicked.
                    historical.locator("#dateFrom").fill(future)
                    historical.locator("#dateTo").fill(future)
                    historical.locator("#dateTo").evaluate("(e)=>e.form.requestSubmit()")
                    historical.wait_for_function("()=>document.querySelector('#historicalHotels')?.open===true")
                    historical.locator("#historicalHotelCards article").first.wait_for(timeout=18000)
                    ensure(historical.locator("#historicalHotelCards article").count()==1,"V117_HISTORY_FALLBACK_COUNT")
                    ensure(historical.locator("#previewCards article.offerCard").count()==0,"V117_HISTORY_ADMITTED_AS_LIVE")
                    print("V117_EXPLICIT_SEARCH_HISTORY_FALLBACK_PASS")

                    button=historical.locator("#hourlyCheckedChoices button").first
                    button.wait_for(timeout=18000)
                    ensure(historical.locator("#hourlyCheckedChoices button").count()==1,"V113_URGENT_EXPIRED_HISTORY_VISIBLE")
                    ensure("ранее" in button.inner_text() and "мин. назад" in button.inner_text(),"V113_HISTORY_LABEL_MISSING")
                    ensure(historical.locator("#previewCards article.offerCard").count()==0,"V113_HISTORY_ADMITTED_AS_LIVE")
                    button.click()
                    ensure(historical.locator("#dateFrom").input_value()==future,"V113_HISTORY_DATE_NOT_APPLIED")
                    ensure(historical.locator("#previewCards article.offerCard").count()==0,"V113_HISTORY_CLICK_CREATED_OFFER")
                    print("V113_HISTORICAL_120_MIN_ONLY_BROWSER_PASS")
                    hc=historical.locator("#historicalHotelCards article")
                    hc.first.wait_for(timeout=18000)
                    ensure(hc.count()==1,"V114_HISTORY_HOTEL_COUNT")
                    ensure("Ранее 85" in hc.first.inner_text() and "Наличие сейчас неизвестно" in hc.first.inner_text(),"V114_HISTORY_PRICE_LABEL")
                    ensure(hc.first.locator('a[href^="preview.html"]').count()==0,"V114_STALE_PREVIEW_LINK")
                    hc.first.get_by_role("button",name="Выбрать параметры для поиска").click()
                    ensure(historical.locator("#hotelSearch").input_value()=="History TEST","V114_HISTORY_HOTEL_FILTER")
                    ensure(historical.locator("#previewCards article.offerCard").count()==0,"V114_HISTORY_HOTEL_CLICK_ADMITTED_AS_LIVE")
                    print("V114_HISTORICAL_HOTEL_BROWSER_PASS")

                finally:
                    historical.close()

                if not test_rows:
                    print("STRICT_ZERO_PUBLISHED_SOURCE_CATALOG_BROWSER_PASS")
                    ensure(not errors,"BROWSER_SCRIPT_ERRORS: "+"; ".join(errors[:3]))
                    return 0
                # POSITIVE only in offline browser: inject distinct synthetic
                # same-preview proofs so historical layout, filter, families,
                # hotel media and checkout safety tests still execute.
                page.unroute("**/tour-visual-evidence.json")
                page.route("**/tour-visual-evidence.json",
                    lambda route: route.fulfill(status=200,
                        content_type="application/json",
                        body=json.dumps(fixture_proofs,ensure_ascii=False)))
                page.goto(base,wait_until="domcontentloaded")
                print("STRICT_SYNTHETIC_PROOF_ONLY_BROWSER_FIXTURE="+str(len(test_rows)))

                # Simulate a Pages generation mismatch: first proof request has
                # no matching entries twice, then the third returns the fixture.
                retry_page=browser.new_page(viewport={"width":390,"height":844})
                try:
                    hits=[]
                    def changing_proofs(route):
                        hits.append(1)
                        route.fulfill(status=200,content_type="application/json",
                            body=json.dumps(empty_proofs if len(hits)<=2 else fixture_proofs,
                                            ensure_ascii=False))
                    retry_page.route("**/departure-geo-config.json",lambda route:route.fulfill(
                        status=200,content_type="application/json",
                        body='{"schema":"jamaica.departure-geo-config.v1","enabled":false,"endpoint":""}'))
                    retry_page.route("**/tour-visual-evidence.json",changing_proofs)
                    retry_page.goto(base,wait_until="domcontentloaded")
                    retry_page.locator("#previewCards article.offerCard").first.wait_for(timeout=25000)
                    ensure(len(hits)>=3,"MIXED_PUBLICATION_GENERATIONS_NOT_RETRIED")
                    print("PUBLICATION_MISMATCH_RETRY_RECOVERS_VERIFIED_CARDS_PASS")
                finally:
                    retry_page.close()

                png_favicon=page.request.get(base+"favicon.png?v=20261122b")
                ico_favicon=page.request.get(base+"favicon.ico?v=20261122b")
                ensure(png_favicon.status==200 and
                       png_favicon.body().startswith(bytes((137,80,78,71,13,10,26,10))),
                       "NEW_BRANDED_PNG_FAVICON_UNAVAILABLE")
                ensure(ico_favicon.status==200 and
                       ico_favicon.body().startswith(bytes((0,0,1,0,1,0))),
                       "CLASSIC_ICO_FAVICON_UNAVAILABLE")
                ensure(page.evaluate("""async ()=> {
                  const img=new Image();
                  img.src='./favicon.png?v=20261122b';
                  await img.decode();
                  return img.naturalWidth===64&&img.naturalHeight===64;
                }"""),"NEW_PARROT_FAVICON_IMAGE_DECODE_FAILED")
                print("BRANDED_PARROT_FAVICON_PNG_ICO_PASS")
                page.locator("#previewCards article.offerCard").first.wait_for(timeout=25000)
                ensure(page.locator(".logo .bird img").count()==1 and
                       page.locator(".heroArt .mascotHero").count()==1,
                       "BRAND_MASCOT_MISSING")
                try:
                    page.wait_for_function(
                      "()=>[...document.querySelectorAll('.logo .bird img,.heroArt .mascotHero')]"+
                      ".every(img=>img.complete&&img.naturalWidth>0)",timeout=12000)
                except Exception:
                    debug=page.evaluate("""()=>
                     [...document.querySelectorAll('.logo .bird img,.heroArt .mascotHero')]
                       .map(img=>({src:img.src,currentSrc:img.currentSrc,
                                  naturalWidth:img.naturalWidth,complete:img.complete,
                                  type:img.parentElement?.tagName}))
                    """)
                    print("MASCOT_DECODE_DEBUG="+str(debug),flush=True)
                    raise
                ensure(page.evaluate("""()=>
                   document.querySelector('.heroArt .mascotHero').currentSrc.endsWith('jamaica-parrot-hero-v2.avif')&&
                   document.querySelector('.logo .bird img').currentSrc.endsWith('jamaica-parrot-logo-v2.avif')"""),
                   "REAL_PHOTOREALISTIC_MASCOT_FILES_NOT_USED_BY_BROWSER")
                ensure(page.locator("#catalogBreadth").count()==1,
                       "COUNTRY_BREADTH_SUMMARY_MISSING")
                # New branded search design must be a FUNCTIONAL, not decorative,
                # two-column filter + horizontal card travel shopping interface.
                ensure(page.locator(".resultsLayout").count()==1,
                       "PRO_SEARCH_RESULT_LAYOUT_MISSING")
                ensure(page.locator("#routes").count()==0 and
                       page.locator("#routeCards").count()==0 and
                       page.locator("#routeCountryChips").count()==0,
                       "NON_BOOKABLE_ROUTE_WALL_MUST_NOT_OCCUPY_CUSTOMER_PAGE")
                ensure(page.locator("#hotelDirectoryDisclosure").count()==1,
                       "OPTIONAL_HOTEL_REFERENCE_MISSING")
                ensure(page.locator("#hotelDirectoryDisclosure").get_attribute("open") is None,
                       "HOTEL_REFERENCE_MUST_BE_COLLAPSED_BY_DEFAULT")
                ensure(page.locator("#hotelGuideCards .destination").count()==0,
                       "HEAVY_HOTEL_DIRECTORY_SHOULD_BE_LOADED_ON_DEMAND")
                ensure(page.locator("#previewCards .tourResultCard").count()>0,
                       "HORIZONTAL_TOUR_RESULT_CARD_MISSING")
                ensure(page.locator("#filtersDisclosure").get_attribute("open") is not None,
                       "DESKTOP_FILTERS_NOT_OPEN")
                ensure(page.locator("#filterCountry option").count()>=min(3,len(counts)+1),
                       "COUNTRY_SIDEBAR_NOT_SOURCE_BACKED")
                ensure(page.locator("#filterResort").count()==1,
                       "REAL_RESORT_SIDEBAR_FILTER_MISSING")
                ensure(page.locator("#advancedFilters").count()==1,
                       "ADVANCED_BUDGET_HOTEL_FILTERS_MISSING")
                ensure(page.locator("#favoritesOnly").count()==1,
                       "BROWSER_SAVED_TOURS_CONTROL_MISSING")
                # Verify grouped view independently, then run legacy exact-row
                # journey in the explicitly ungrouped view.
                ensure(page.locator("#groupHotels").is_checked(),"DEFAULT_HOTEL_GROUPING")
                groups={ (r["country"],r.get("resort",""),str(r["hotel_id"]).strip().lower()) for r in test_rows }
                grouped_cards=page.locator("#previewCards article.offerCard")
                ensure(grouped_cards.count()==min(30,len(groups)),"GROUPED_HOTEL_COUNT")
                ensure(page.locator("#previewCards .commercialVariants").count()==grouped_cards.count(),
                       "GROUPED_VARIANTS_DISCLOSURE_MISSING")
                ensure(page.locator("#priceCalendarDates button").count()>0,
                       "PRICE_CALENDAR_EMPTY_WITH_MATCHES")
                page.locator("#groupHotels").uncheck()
                ensure(page.locator("#previewCards article.offerCard").count()==min(30,len(test_rows)),
                       "UNGROUPED_VIEW_LOST_VARIANTS")
                print("V134_GROUPED_AND_EXACT_TOUR_VIEWS_PASS")
                # A real filter changes the displayed catalog, not just its label.
                page.locator("#filterCountry").select_option(test_country)
                page.locator("#filterApply").click()
                page.locator("#previewCards article.offerCard").first.wait_for(timeout=15000)
                filtered=page.locator("#previewCards article.offerCard h3").all_text_contents()
                ensure(filtered and all(x.startswith(test_country+" · ") for x in filtered),
                       "SIDEBAR_FILTER_NOT_CONNECTED_TO_PUBLIC_TOURS")
                ensure(page.locator("#otherCountries").is_visible(),
                       "OTHER_COUNTRIES_ACTION_MISSING")
                page.locator("#otherCountries").click()
                page.locator("#previewCards article.offerCard").first.wait_for(timeout=12000)
                other_countries={name.split(" · ")[0] for name in
                   page.locator("#previewCards article.offerCard h3").all_text_contents()}
                ensure(len(other_countries)>=min(3,len(counts)) and other_countries.issubset(counts),
                       "OTHER_COUNTRIES_DID_NOT_RESTORE_MIXED_RESULTS")
                page.locator("#filterReset").click()
                page.locator("#previewCards article.offerCard").first.wait_for(timeout=15000)
                # Saved tours are local-only; they NEVER create a booking.
                page.locator("#previewCards .saveTour").first.click()
                page.locator("#favoritesOnly").check()
                ensure(page.locator("#previewCards article.offerCard").count()==1,
                       "LOCAL_FAVORITES_FILTER_NOT_FUNCTIONAL")
                ensure(page.locator("#previewCards .saveTour[aria-pressed='true']").count()==1,
                       "FAVORITE_SAVE_STATE_LOST")
                page.locator("#favoritesOnly").uncheck()
                page.locator("#previewCards article.offerCard").first.wait_for(timeout=15000)
                ensure(page.locator("#previewCountryChips").count()==0,
                       "COUNTRY_BUTTON_WALL_DISPLACES_TOURS")
                ensure(page.locator("#sourceCountryPriority").count()==0,
                       "TECHNICAL_COUNTRY_POLLING_WALL_DISPLACES_TOURS")
                ensure(page.locator("#sourceDetails").is_visible(),
                       "SOURCE_TRANSPARENCY_DETAILS_NOT_PRESENT")
                ensure(not page.locator("#sourceDetails").get_attribute("open"),
                       "TECHNICAL_STATUS_MUST_BE_COLLAPSED_BY_DEFAULT")
                ensure(page.locator("#previewCards").bounding_box()["y"] <
                       page.locator("#sourceDetails").bounding_box()["y"],
                       "REAL_TOUR_CARDS_MUST_APPEAR_BEFORE_TECHNICAL_DETAILS")
                page.wait_for_function("()=>document.querySelector('#countryScopeNotice').textContent.includes('направлений из выбранного города')")
                ensure(set(page.locator("#countryDatalist option").evaluate_all("(nodes)=>nodes.map(n=>n.value)"))==set(scope_countries),
                       "SEARCH_COUNTRIES_MUST_MATCH_ORIGIN_DIRECTORY")
                page.locator("#hotelDirectoryDisclosure summary").click()
                page.locator("#hotelGuideCards .destination").first.wait_for(timeout=25000)
                ensure(page.locator("#hotelDirectoryDisclosure").get_attribute("open") is not None,
                       "HOTEL_DIRECTORY_DISCLOSURE_FAILED")
                page.locator("#hotelDirectoryDisclosure summary").click()
                ensure(page.locator('#nights option[value="8"]').count()==1,
                       "EIGHT_NIGHT_OPTION_MISSING")
                ensure(page.locator('#nights option[value="9"]').count()==1,
                       "NINE_NIGHT_OPTION_MISSING")
                ensure(page.locator('#nights option[value="11"]').count()==1,
                       "ELEVEN_NIGHT_OPTION_MISSING")
                ensure(page.locator('#nights option').count()==179,
                       "NOT_ALL_3_TO_180_NIGHTS_PRESENT")
                ensure(page.locator("#dateTo").count()==1,
                       "DATE_RANGE_UPPER_BOUND_MISSING")
                # Select two independent durations, including actual fixture
                # lengths; assert exact union, not an intersection or last pick.
                lengths=sorted({r["nights"] for r in test_rows if r["origin"]=="Иркутск"})
                chosen=lengths[:2] if len(lengths)>1 else [lengths[0],3 if lengths[0]!=3 else 4]
                page.locator("#nightPicker summary").click()
                for n in chosen:
                    page.locator('#nightChoices input[value="'+str(n)+'"]').check()
                ensure(page.locator("#nightChoices input:checked").count()==2,
                       "MULTI_NIGHTS_LOST_FIRST_CHOICE")
                ensure(page.locator("#filterNightChoices input:checked").count()==2,
                       "MULTI_NIGHTS_SIDEBAR_NOT_SYNCHRONIZED")
                page.locator("#nightsDone").click()
                page.locator("#tourSearchForm button[type=submit]").click()
                expected={r["id"] for r in test_rows if r["origin"]=="Иркутск" and r["nights"] in chosen}
                shown=set(page.locator("#previewCards article.offerCard").evaluate_all(
                    "(nodes)=>nodes.map(n=>n.dataset.previewId)"))
                ensure(len(shown)==min(30,len(expected)) and shown.issubset(expected),
                       "MULTI_NIGHTS_OR_FILTER_MISMATCH")
                page.locator("#filterNightPicker summary").click()
                page.locator("#filterNightsClear").click()
                page.locator("#filterNightsDone").click()
                page.locator("#filterApply").click()
                ensure(page.locator("#nightChoices input:checked").count()==0,
                       "MULTI_NIGHTS_RESET_NOT_SYNCHRONIZED")
                ensure(page.locator("#previewCards article.offerCard").count()==min(30,len(test_rows)),
                       "MULTI_NIGHTS_RESET_DID_NOT_RESTORE_CATALOG")
                print("MULTI_NIGHTS_DESKTOP_SEARCH_UNION_PASS")
                ensure(page.locator("#departure option").count()==60,"OFFICIAL_CITY_COUNT")
                ensure(page.locator("#departure").input_value()=="Иркутск","IRKUTSK_DEFAULT_LOST")
                page.locator("#nightPicker summary").click()
                page.locator('#nightChoices input[value="7"]').check()
                page.locator('#nightChoices input[value="14"]').check()
                page.locator("#nightsDone").click()
                page.locator("#departure").select_option("Москва")
                ensure(page.locator("#previewCards article.offerCard").count()==0,
                       "IRKUTSK_ROWS_LEAKED_TO_MOSCOW")
                ensure(page.locator("#sourceSearchCoverage").is_hidden(),
                       "IRKUTSK_SOURCE_METADATA_LEAKED_TO_MOSCOW")
                ensure("В нашей текущей публикации нет свежих проверенных туров" in page.locator("#departureStatus").inner_text() and
                       "наличие у оператора не установлено" in page.locator("#departureStatus").inner_text(),
                       "CITY_WITHOUT_PROOFS_NOT_EXPLAINED")
                ensure(page.locator("#nightChoices input:checked").count()==2,
                       "CITY_CHANGE_LOST_SELECTED_NIGHTS")
                fallback=page.locator("#searchProgress .recoveryTourCard")
                ensure(fallback.count()>0,"EMPTY_CITY_NO_ACTUAL_ALTERNATIVE_CARDS")
                fallback_ids=set(fallback.evaluate_all("(nodes)=>nodes.map(n=>n.dataset.recoveryPreviewId)"))
                ensure(fallback_ids.issubset({r["id"] for r in test_rows}),
                       "EMPTY_CITY_ALTERNATIVE_NOT_IN_VERIFIED_FIXTURE")
                ensure(all("Вылет: Иркутск" in t for t in fallback.all_text_contents()),
                       "EMPTY_CITY_ALTERNATIVE_ORIGIN_NOT_DISCLOSED")
                ensure(page.locator("#departure").input_value()=="Москва" and
                       page.locator("#nightChoices input:checked").count()==2,
                       "EMPTY_CITY_ALTERNATIVE_CHANGED_SEARCH")
                city_shortcut=page.locator("#liveDepartureChoices .liveDepartureChoice")
                ensure(city_shortcut.count()==1 and city_shortcut.first.is_visible(),
                       "EMPTY_CITY_PRE_SEARCH_SHORTCUT_MISSING")
                ensure(city_shortcut.first.get_attribute("data-origin")=="Иркутск",
                       "EMPTY_CITY_PRE_SEARCH_WRONG_ORIGIN")
                ensure(page.locator("#departure").input_value()=="Москва",
                       "PRE_SEARCH_SHORTCUT_CHANGED_CITY_WITHOUT_CLICK")
                print("EMPTY_CITY_REAL_ALTERNATIVE_CARDS_PASS")
                page.get_by_role("button",name="Скопировать параметры поиска",exact=True).click()
                brief=page.locator("#searchRecoveryActions textarea.localSearchBrief")
                ensure(brief.count()==1 and "Город вылета: Москва" in brief.input_value()
                       and "Ночей: 7, 14" in brief.input_value()
                       and "не заявка и не бронь" in brief.input_value(),
                       "LOCAL_SEARCH_BRIEF_LOST_FILTERS")
                ensure(page.locator("#previewCards article.offerCard").count()==0,
                       "LOCAL_SEARCH_BRIEF_CREATED_UNVERIFIED_TOUR")
                print("LOCAL_SEARCH_BRIEF_NO_BOOKING_PASS")
                # A different city plus restrictive filters must not strand the
                # customer, and the explicit recovery must never change party.
                page.locator("#dateFrom").fill("2099-12-01")
                page.locator("#dateTo").fill("2099-12-10")
                advanced=page.locator("#advancedFilters")
                if advanced.get_attribute("open") is None:
                    advanced.locator("summary").click()
                ensure(page.locator("#hotelSearch").is_visible() and page.locator("#budget").is_visible(),
                       "EMPTY_SEARCH_ADVANCED_FILTERS_NOT_VISIBLE")
                party_before=page.locator("#partySummary").inner_text()
                page.locator("#hotelSearch").fill("NO_SUCH_HOTEL")
                page.locator("#budget").fill("1000")
                page.locator("#tourSearchForm button[type=submit]").click()
                ensure(page.locator("#previewCards article.offerCard").count()==0,
                       "EMPTY_SEARCH_RESTRICTIVE_FILTERS_NOT_APPLIED")
                recovery=page.locator(".resetAllSearchFilters").filter(has_text="Иркутск")
                ensure(recovery.count()==1,"EMPTY_SEARCH_FULL_CATALOG_RECOVERY_MISSING")
                recovery.click()
                ensure(page.locator("#departure").input_value()=="Иркутск"
                       and page.locator("#destination").input_value()==""
                       and page.locator("#dateFrom").input_value()==""
                       and page.locator("#dateTo").input_value()==""
                       and page.locator("#hotelSearch").input_value()==""
                       and page.locator("#budget").input_value()==""
                       and page.locator("#nightChoices input:checked").count()==0,
                       "EMPTY_SEARCH_FULL_CATALOG_RECOVERY_FILTERS_NOT_RESET")
                ensure(page.locator("#partySummary").inner_text()==party_before,
                       "EMPTY_SEARCH_FULL_CATALOG_RECOVERY_PARTY_CHANGED")
                ensure(page.locator("#previewCards article.offerCard").count()==min(30,len(test_rows)),
                       "EMPTY_SEARCH_FULL_CATALOG_RECOVERY_NO_CARDS")
                ensure(page.locator("#searchProgress .recoveryTourCard").count()==0,
                       "EMPTY_CITY_ALTERNATIVES_NOT_CLEARED_AFTER_RECOVERY")
                ensure(not page.locator("#liveDepartureChoices").is_visible(),
                       "LIVE_DEPARTURE_SHORTCUT_VISIBLE_WITH_MATCHING_CITY")
                print("EMPTY_SEARCH_EXPLICIT_CITY_FULL_FILTER_RECOVERY_PASS")

                page.locator("#departure").select_option("Иркутск")
                page.locator("#nightPicker summary").click()
                page.locator("#nightsClear").click()
                page.locator("#nightsDone").click()
                page.locator("#tourSearchForm button[type=submit]").click()
                ensure(page.locator("#previewCards article.offerCard").count()==min(30,len(test_rows)),
                       "IRKUTSK_RESTORE_AFTER_CITY_CHANGE_FAILED")
                print("OFFICIAL_CITY_PICKER_NO_CROSS_CITY_LEAK_PASS")

                # Isolated customer browser: mock only the IP endpoint, never
                # contact a real geo service during tests.
                geo_page=browser.new_page()
                try:
                    geo_url="https://jamaica-city-geo.example.workers.dev/api/departure-city"
                    geo_page.route("**/departure-geo-config.json",lambda route:route.fulfill(
                        status=200,content_type="application/json",body=json.dumps({
                            "schema":"jamaica.departure-geo-config.v1","enabled":True,"endpoint":geo_url})))
                    geo_page.route(geo_url,lambda route:route.fulfill(status=200,
                        headers={"Access-Control-Allow-Origin":"*"},
                        content_type="application/json",body=json.dumps({
                            "schema":"jamaica.departure-hint.v1","city":"Москва","source":"IP_APPROXIMATE"})))
                    geo_page.goto(base,wait_until="domcontentloaded")
                    geo_page.wait_for_function("()=>document.querySelector('#departure').value==='Москва'",timeout=10000)
                    ensure("по IP" in geo_page.locator("#departureGeoStatus").inner_text(),
                           "IP_CITY_HINT_NOT_LABELLED")
                    geo_page.locator("#departure").select_option("Красноярск")
                    geo_page.reload(wait_until="domcontentloaded")
                    geo_page.wait_for_function("()=>document.querySelector('#departure').value==='Красноярск'",timeout=10000)
                    ensure("сохранён" in geo_page.locator("#departureGeoStatus").inner_text(),
                           "MANUAL_CITY_NOT_PRESERVED")
                    geo_page.goto(base+"?country="+__import__("urllib.parse",fromlist=["quote"]).quote("Китай")+"&hotel=BAIYUN",wait_until="domcontentloaded")
                    geo_page.wait_for_function("()=>document.querySelector('#departureGeoStatus').textContent.includes('сохранён')",timeout=10000)
                    ensure(geo_page.locator("#destination").input_value()=="Китай",
                           "SAVED_CITY_CLEARED_DEEP_LINK_COUNTRY")
                    ensure(geo_page.locator("#hotelSearch").input_value()=="BAIYUN",
                           "SAVED_CITY_CLEARED_DEEP_LINK_HOTEL")
                    print("IP_CITY_BROWSER_AUTO_AND_MANUAL_OVERRIDE_PASS")
                finally:
                    geo_page.close()




                # Country chips must reflect ALL actually observed source
                # countries while keeping the 251-name reference directory
                # separate from the selectable *tour* results.
                # V98: search choices include explicitly unavailable countries,
                # while the quick chips must still represent ONLY verified stock.
                observed=page.locator("#filterCountry option").evaluate_all(
                    "(nodes)=>nodes.filter(n=>n.value&&!n.textContent.includes('нет свежих туров')).map(n=>n.value)")
                no_stock=page.locator("#filterCountry option").evaluate_all(
                    "(nodes)=>nodes.filter(n=>n.value&&n.textContent.includes('нет свежих туров')).map(n=>n.value)")
                ensure(not set(observed).intersection(no_stock),"COUNTRY_STOCK_LABEL_OVERLAP")
                ensure(page.locator("#otherOriginCountrySection").count()==1,"OTHER_ORIGIN_SECTION_MISSING")
                chips=page.locator("#quickCountries .quickCountryChip:not(.quickCountryMore)").evaluate_all(
                    "(nodes)=>nodes.map(n=>n.textContent.split(' · ')[0]).filter(n=>n!=='Все направления')")
                if len(observed)<=18:
                    ensure(set(chips)==set(observed),
                           "TEN_COUNTRY_QUICK_FILTER_DROPPED_REAL_DESTINATIONS")
                else:
                    more=page.locator("#quickCountries .quickCountryMore")
                    ensure(more.count()==1,"PUBLISHED_COUNTRY_EXPANDER_MISSING")
                    more.click()
                    expanded=page.locator("#quickCountries .quickCountryChip:not(.quickCountryMore)").evaluate_all(
                        "(nodes)=>nodes.map(n=>n.textContent.split(' · ')[0]).filter(n=>n!=='Все направления')")
                    ensure(set(expanded)==set(observed),
                           "EXPANDED_SOURCE_COUNTRIES_STILL_TRUNCATED")
                # Country shortcuts must open the fresh inventory they count.
                if observed:
                    selected=observed[0]
                    page.locator("#dateFrom").fill("2099-12-01")
                    page.locator("#dateTo").fill("2099-12-10")
                    if page.locator("#advancedFilters").get_attribute("open") is None:
                        page.locator("#advancedFilters summary").click()
                    page.locator("#hotelSearch").fill("NO_SUCH_HOTEL")
                    page.locator("#budget").fill("1000")
                    page.locator("#tourSearchForm button[type=submit]").click()
                    ensure(page.locator("#previewCards article.offerCard").count()==0,
                           "COUNTRY_SHORTCUT_FIXTURE_NOT_RESTRICTED")
                    before=page.locator("#partySummary").inner_text()
                    chip=page.locator("#quickCountries .quickCountryChip").filter(
                        has_text=__import__("re").compile("^"+__import__("re").escape(selected)+" · "))
                    if not chip.count():
                        page.locator("#quickCountries .quickCountryMore").click()
                    chip.first.click()
                    ensure(page.locator("#destination").input_value()==selected
                           and page.locator("#dateFrom").input_value()==""
                           and page.locator("#dateTo").input_value()==""
                           and page.locator("#hotelSearch").input_value()==""
                           and page.locator("#budget").input_value()==""
                           and page.locator("#nightChoices input:checked").count()==0,
                           "COUNTRY_SHORTCUT_LEFT_CONFLICTING_FILTERS")
                    ensure(page.locator("#departure").input_value()=="Иркутск"
                           and page.locator("#partySummary").inner_text()==before,
                           "COUNTRY_SHORTCUT_CHANGED_CITY_OR_PARTY")
                    ensure(page.locator("#previewCards article.offerCard").count()>0,
                           "COUNTRY_SHORTCUT_DID_NOT_DISPLAY_VERIFIED_TOURS")
                    page.locator("#quickCountries").get_by_role("button",name="Все направления",exact=True).click()
                    print("COUNTRY_SHORTCUT_OPENS_FRESH_INVENTORY_PASS")
                first30=page.locator("#previewCards article.offerCard h3").all_text_contents()
                shown={text.split(" · ")[0] for text in first30}
                ensure(len(shown)>=min(3,len(counts)) and shown.issubset(counts),"FIRST_PAGE_DOES_NOT_SHOW_MULTIPLE_COUNTRIES")
                ensure(page.locator("#previewCards .previewMedia").count()>0,
                       "VISUAL_TOUR_CARD_MISSING")
                # A Beijing hotel cannot show a Shanghai skyline or a
                # Pattaya / Abkhazia destination image as if it were the hotel.
                # No card, in ANY country, may render an image without exact
                # hotel ID linkage and independent licensed photo evidence.
                page.wait_for_timeout(650)
                photo_audit=page.locator(
                    "#previewCards article.offerCard").evaluate_all("""cards => {
                     let photos=0,placeholders=0,bad=0;
                     for(const card of cards){
                       const area=card.querySelector('.previewMedia');
                       const hotelLink=card.querySelector('a.hotelLink');
                       const id=hotelLink?.getAttribute('href')?.split('id=')[1];
                       const imgs=area?.querySelectorAll('img')||[];
                       if(!area||!id||area.dataset.mediaPolicy!=='EXACT_HOTEL_ONLY'||
                          area.dataset.hotelId!==id)bad++;
                       if(imgs.length){
                         photos+=imgs.length;
                         for(const img of imgs){
                           if(img.dataset.mediaEvidence!=='EXACT_PROPERTY_LICENSED'||
                              img.dataset.hotelId!==id||
                              !area.querySelector('.hotelPhotoLabel')||
                              !area.querySelector('.mediaSourceCredit'))bad++;
                         }
                       }else{
                         placeholders++;
                         if(!area.querySelector('.previewScenePlaceholder')&&
                            !area.querySelector('.previewPlaceholderText'))bad++;
                       }
                       if(card.textContent.includes('Пейзаж:')||
                          area?.querySelector('a[href*="jamaica-destination"]'))bad++;
                     }
                     return {cards:cards.length,photos,placeholders,bad};
                    }""")
                ensure(photo_audit["cards"]>0 and photo_audit["bad"]==0,
                       "WRONG_HOTEL_IMAGE_OR_ORIGIN_IN_TOUR_CARD")
                ensure(not page.locator(
                   "#previewCards img[alt*='Фотография направления']").count(),
                   "DESTINATION_LANDSCAPE_WAS_DISPLAYED_AS_HOTEL_MEDIA")
                if counts.get("Таиланд",0)>0:
                    thai_cards=page.locator("#previewCards article.offerCard").filter(
                        has_text="Таиланд ·")
                    ensure(thai_cards.count()>0,"THAILAND_CARD_MISSING")
                if counts.get("Абхазия",0)>0:
                    abkh=page.locator("#previewCards article.offerCard").filter(
                        has_text="Абхазия ·")
                    ensure(abkh.count()>0,"ABKHAZIA_CARD_MISSING")
                    ensure(abkh.first.locator(".previewMedia img").count()==0,
                           "UNVERIFIED_ABKHAZIA_PROPERTY_PHOTO_PUBLISHED")
                print("EXACT_HOTEL_CARD_MEDIA_POLICY_PASS="+
                      str(photo_audit["cards"])+" cards checked; "+
                      str(photo_audit["photos"])+" sourced photos")
                # Price sort must order known two-adult references, not departure dates.
                page.locator("#previewSort").select_option("price")
                texts=page.locator("#previewCards article.offerCard strong").all_text_contents()
                prices=[]
                for line in texts:
                    digits="".join(ch for ch in line.split(":")[-1] if ch.isdigit())
                    if digits:
                        prices.append(int(digits))
                ensure(prices==sorted(prices),"GLOBAL_PRICE_SORT_NOT_ASCENDING")
                # Multi-country default continues showing other countries on the first page.
                page.locator("#previewSort").select_option("balanced")
                shown_again={name.split(" · ")[0] for name in page.locator("#previewCards article.offerCard h3").all_text_contents()}
                ensure(len(shown_again)>=min(3,len(counts)) and shown_again.issubset(counts),"PRICE_SORT_BROKE_COUNTRY_COVERAGE")
                if preview.get("truncated_to_public_limit") is True:
                    # Disclosure exists but is intentionally collapsed BELOW cards.
                    page.locator("#sourceDetails summary").click()
                    ensure(page.locator("#sourceDetails").get_attribute("open") is not None,
                           "SOURCE_TRANSPARENCY_CANNOT_BE_OPENED")
                    ensure("ВАЖНО" in page.locator("#previewCoverage").inner_text(),
                           "TRUNCATED_CATALOGUE_WARNING_NOT_AVAILABLE")
                    page.locator("#sourceDetails summary").click()

                selected_dates=sorted({r["depart_date"] for r in test_rows if r["country"]==test_country})
                ensure(bool(selected_dates),"NO_SELECTED_COUNTRY_DATES_FOR_RANGE_TEST")
                page.locator("#dateFrom").fill(selected_dates[0])
                page.locator("#dateTo").fill(selected_dates[0])
                page.locator("#destination").fill(test_country)
                page.locator("#tourSearchForm button[type=submit]").click()
                page.locator("#previewCards article.offerCard").first.wait_for(timeout=15000)
                visible=page.locator("#previewCards article.offerCard h3").all_text_contents()
                ensure(visible and all(text.startswith(test_country+" · ") for text in visible),
                       "COUNTRY_FILTER_DID_NOT_REFRESH_PREVIEWS")
                ensure(page.locator("#previewCards article.offerCard").count()>0,
                       "EXACT_DATE_RANGE_EXCLUDED_SOURCE_RECORD")
                calendar=page.locator("#priceCalendarV133")
                ensure(calendar.locator("#priceCalendarDates button").count()==1+len(selected_dates),
                       "V137_CALENDAR_LOST_ALTERNATIVE_DATES")
                if calendar.get_attribute("open") is None:
                    calendar.locator("summary").click()
                ensure(calendar.locator("button[aria-pressed='true']").count()==1,
                       "V137_EXACT_DATE_NOT_HIGHLIGHTED")
                if len(selected_dates)>1:
                    calendar.locator("#priceCalendarDates button").last.click()
                    ensure(page.locator("#dateFrom").input_value()==selected_dates[-1] and
                           page.locator("#dateTo").input_value()==selected_dates[-1],
                           "V137_ALTERNATIVE_DATE_NOT_APPLIED")
                calendar.locator("#priceCalendarDates button").first.click()
                ensure(not page.locator("#dateFrom").input_value() and not page.locator("#dateTo").input_value(),
                       "V137_CLEAR_DATES_FAILED")
                ensure(page.locator("#destination").input_value()==test_country,
                       "V137_CLEAR_DATES_LOST_COUNTRY")
                print("V137_INDEPENDENT_PRICE_CALENDAR_PASS",flush=True)

                link=page.locator('#previewCards article.offerCard a[href^="preview.html?id="]').first
                href=link.get_attribute("href")
                ensure(href and href.startswith("preview.html?id=p_"),"NO_SELECTED_TOUR_LINK")
                link.click()
                page.wait_for_url("**/preview.html?id=*",timeout=20000)
                page.locator("#facts .fact").first.wait_for(timeout=15000)
                heading=page.locator("#heading").inner_text()
                ensure(test_country in heading,"SELECTED_COUNTRY_LOST_IN_DETAILS")
                booking=page.locator("#bookingStatus").inner_text().lower()
                ensure(any(term in booking for term in ("оплат","подтверд","расчёт","договор")),
                       "BOOKING_SAFETY_MESSAGE_NOT_VISIBLE")
                ensure("тур забронирован" not in booking,
                       "UNVERIFIED_TOUR_CLAIMS_BOOKED")
                quote_link=page.locator("#quoteLink")
                ensure(quote_link.count()==1 and
                       (quote_link.get_attribute("href") or "").startswith("quote.html?preview=p_"),
                       "NO_QUOTE_AND_CONTRACT_HANDOFF")
                ensure(not page.locator("#providerFrame").count(),"UNAPPROVED_PAYMENT_IFRAME")
                page.wait_for_function(
                    "()=>document.querySelector('#alternativesStatus')?.textContent?.includes('Проверены все опубликованные разделы')",
                    timeout=45000)
                related=page.locator("#alternatives a.alternativeTour")
                ensure(related.count()>0 or len(test_rows)==1,
                       "SOURCE_BACKED_RELATED_TOURS_NOT_VISIBLE")
                ensure(related.count()<=12,
                       "RELATED_TOUR_CAROUSEL_NOT_BOUNDED")
                if len(counts)>1:
                    ensure(page.locator("#alternatives a[data-category='otherCountry']").count()>0,
                           "RELATED_TOURS_HIDE_PUBLISHED_OTHER_COUNTRIES")
                ensure(all("preview.html?id=p_" in (value or "")
                     for value in related.evaluate_all("(nodes)=>nodes.map(n=>n.getAttribute('href'))")),
                       "RELATED_TOURS_WITHOUT_REAL_SOURCE_IDS")
                ensure(all("₽" not in text for text in related.all_text_contents()),
                       "UNVERIFIED_REFERENCES_ARE_NOT_BOOKABLE_PRICES")
                quote_link.click()
                page.wait_for_url("**/quote.html?preview=*",timeout=20000)
                # The element exists before its async preview JSON resolves:
                # wait for the *country content*, not just element attachment.
                page.wait_for_function(
                   "(country)=>document.querySelector('#hotelTitle')?.textContent?.includes(country)",arg=test_country,
                   timeout=20000)
                ensure(test_country in page.locator("#hotelTitle").inner_text(),
                       "SELECTED_COUNTRY_LOST_ON_QUOTE_PAGE")
                ensure(page.locator("#checkQuote").is_disabled(),
                       "UNCONFIGURED_REAL_PAYMENT_WAS_UNEXPECTEDLY_ENABLED")
                ensure("недоступ" in page.locator("#quoteNotice").inner_text().lower(),
                       "UNCONFIGURED_QUOTE_SAFETY_GATE_NOT_VISIBLE")
                page.goto(base+"account.html",wait_until="domcontentloaded")
                page.locator("#orderMessage").wait_for(timeout=15000)
                page.wait_for_function(
                    "()=>document.getElementById('orderMessage').textContent.includes('недоступны')",
                    timeout=10000
                )
                ensure(not page.locator("#payment iframe:visible").count(),
                       "UNCONFIGURED_ACCOUNT_PAYMENT_ENABLED")

                # The traveler party from search must NEVER silently become 2 adults.
                page.goto(base,wait_until="domcontentloaded")
                page.locator("#previewCards article.offerCard").first.wait_for(timeout=25000)
                page.locator("#destination").fill(test_country)
                page.locator("#adults").fill("1")
                page.locator("#kids").fill("1")
                page.locator("#primaryChildAges select").first.select_option("7")
                page.locator("#tourSearchForm button[type=submit]").click()
                custom=page.locator('#previewCards article.offerCard a[href^="preview.html?id="]').first
                custom.wait_for(timeout=15000)
                ensure("&adults=1&kids=1&rooms=1%3A7" in custom.get_attribute("href"),
                       "TRAVELER_COUNT_LOST_FROM_SEARCH")
                custom.click()
                page.wait_for_url("**/preview.html?id=*",timeout=20000)
                page.locator("#facts .fact").first.wait_for(timeout=15000)
                ensure("1 взрослый, 1 ребёнок" in page.locator("#facts").inner_text(),
                       "TRAVELER_COUNT_LOST_ON_DETAILS")
                ensure("Ориентир по прайс-листу на 2 взрослых" not in
                       page.locator("#facts").inner_text(),
                       "PAIR_PRICE_MISREPRESENTED_FOR_FAMILY")
                q=page.locator("#quoteLink").get_attribute("href")
                ensure("&adults=1&kids=1&rooms=1%3A7" in q,
                       "TRAVELER_COUNT_LOST_TO_QUOTATION")
                page.locator("#quoteLink").click()
                page.wait_for_url("**/quote.html?preview=*",timeout=20000)
                page.wait_for_function(
                    "()=>document.getElementById('quoteNotice').textContent.includes('Состав туристов сохранён:')",
                    timeout=12000)
                ensure(page.locator("#checkQuote").is_disabled(),
                       "UNSUPPORTED_TRAVELERS_ENTERED_TWO_ADULT_CHECKOUT")
                ensure("7 лет" in page.locator("#tripSummary").inner_text(),
                       "CHILD_AGE_LOST_IN_QUOTE_SUMMARY")
                print("CUSTOM_TRAVELER_PARTY_1_ADULT_1_CHILD_PROTECTED=YES")
                # Multi-room family retains each child's age and the selected
                # room group; this is not a verified supplier quotation.
                page.goto(base,wait_until="domcontentloaded")
                page.locator("#previewCards article.offerCard").first.wait_for(timeout=25000)
                page.locator("#adults").fill("2")
                page.locator("#kids").fill("2")
                ages=page.locator("#primaryChildAges select")
                ensure(ages.count()==2,"CHILD_AGE_SELECTORS_MISSING")
                ages.nth(0).select_option("6")
                ages.nth(1).select_option("12")
                page.locator("#addRoom").click()
                ensure(page.locator("#extraRooms .partyRoom").count()==1,
                       "SECOND_ROOM_CONTROL_MISSING")
                page.locator("#tourSearchForm button[type=submit]").click()
                family=page.locator('#previewCards article.offerCard a[href^="preview.html?id="]').first
                family.wait_for(timeout=15000)
                ensure("&adults=3&kids=2&rooms=2%3A6%2C12%7C1%3A" in family.get_attribute("href"),
                       "ROOM_GROUP_AND_CHILD_AGES_LOST_FROM_SEARCH")
                family.click()
                page.wait_for_url("**/preview.html?id=*",timeout=20000)
                page.locator("#facts .fact").first.wait_for(timeout=15000)
                ensure("Номер 2: 1 взрослый" in page.locator("#facts").inner_text(),
                       "SECOND_ROOM_NOT_PRESERVED_IN_DETAILS")
                ensure("Номер 1: 2 взрослых, 2 ребёнка (6 лет, 12 лет)" in
                       page.locator("#facts").inner_text(),
                       "CHILD_AGES_NOT_PRESERVED_IN_DETAILS")
                ensure("Цена по прайс-листу на 2 взрослых" not in page.locator("#facts").inner_text(),
                       "TWO_ADULT_REFERENCE_CANNOT_BE_FAMILY_PRICE")
                page.locator("#quoteLink").click()
                page.wait_for_url("**/quote.html?preview=*",timeout=20000)
                # The quote page loads the selected preview/shards asynchronously.
                # A URL match only proves navigation; wait for populated content
                # before asserting that the second room was preserved.
                page.wait_for_function(
                    "()=>document.querySelector('#tripSummary')?.textContent?.includes('Номер 2: 1 взрослый')",
                    timeout=25000)
                ensure("Номер 2: 1 взрослый" in page.locator("#tripSummary").inner_text(),
                       "SECOND_ROOM_MISSING_IN_QUOTE_SUMMARY")
                ensure(page.locator("#checkQuote").is_disabled(),
                       "UNVERIFIED_MULTI_ROOM_QUOTE_MUST_NOT_ENABLE_PAYMENT")
                print("MULTI_ROOM_CHILD_AGES_FULL_PATH_PASS")

                # Registered countries remain searchable without fresh prices.
                # Unregistered countries must not be injected into the form list.
                page.goto(base,wait_until="domcontentloaded")
                page.locator("#previewCards article.offerCard").first.wait_for(timeout=25000)
                ensure(page.locator("#destinations").count()==0,
                       "ALL_COUNTRIES_WALL_SHOULD_NOT_BE_ON_HOMEPAGE")
                ensure(page.locator("#destinationGrid").count()==0,
                       "EMPTY_COUNTRY_CARDS_SHOULD_NOT_OCCUPY_PAGE")
                options=page.locator("#countryDatalist option")
                page.wait_for_function("()=>document.querySelector('#countryScopeNotice').textContent.includes('направлений из выбранного города')")
                ensure(set(options.evaluate_all("(nodes)=>nodes.map(n=>n.value)"))==set(scope_countries),
                       "ORIGIN_DIRECTORY_CHOICES_MISMATCH")
                ensure("Неподключенное направление" not in options.evaluate_all("(nodes)=>nodes.map(n=>n.value)"),
                       "UNREGISTERED_COUNTRY_IN_CHOICES")
                page.locator("#destination").fill("Неподключенное направление")
                page.locator('#tourSearchForm button[type="submit"]').click()
                ensure("не подключено" in page.locator("#countryScopeNotice").inner_text(),
                       "UNREGISTERED_COUNTRY_NOT_REJECTED")
                page.locator("#destination").fill("Мальдивы")
                page.locator('#tourSearchForm button[type="submit"]').click()
                ensure(page.locator("#destination").input_value()=="Мальдивы",
                       "COUNTRY_SEARCH_FIELD_NOT_CONNECTED")
                heads=page.locator("#previewCards article.offerCard h3").all_text_contents()
                ensure(all(h.startswith("Мальдивы · ") for h in heads),
                       "COUNTRY_FILTER_MIXED_UNRELATED_TOURS")
                if not heads:
                    ensure("Пока нет свежих подтверждений по выбранным параметрам" in page.locator("#searchProgress").inner_text()
                           and "Показываем только актуальные проверенные варианты" in page.locator("#searchProgress").inner_text(),
                           "UNAVAILABLE_COUNTRY_NOT_EXPLAINED")
                print("ORIGIN_SCOPED_COUNTRY_DIRECTORY_SEARCH_IN_RESULTS=PASS")

                # Tour results are visible first; the old "0 confirmed bookings"
                # block cannot be mistaken for zero search matches.
                page.locator("#destination").fill("")
                page.locator('#tourSearchForm button[type="submit"]').click()
                page.locator("#previewCards article.offerCard").first.wait_for(timeout=20000)
                ensure(page.locator("#searchResultsCount").is_visible(),
                       "MAIN_RESULTS_COUNT_NOT_VISIBLE")
                ensure(page.locator("#confirmedSection").is_hidden(),
                       "EMPTY_VERIFIED_BOOKINGS_MISLEAD_CUSTOMER")
                link=page.locator('#previewCards article.offerCard a[href^="hotel.html?id="]').first
                ensure(link.count()>0,"REAL_TOUR_MUST_LINK_TO_HOTEL_DESCRIPTION")
                link.click()
                page.wait_for_url("**/hotel.html?id=*",timeout=20000)
                page.wait_for_function(
                  "()=>document.getElementById('name').textContent.length>2 && "+
                  "!document.getElementById('name').textContent.includes('Загружаем')",
                  timeout=15000)
                ensure(page.locator("#facts .fact").count()>=3,
                       "HOTEL_DESCRIPTION_FACTS_NOT_LOADED")
                ensure(page.locator("#gallery").count()==1,
                       "HOTEL_PHOTO_GALLERY_MISSING")
                ensure(page.locator("#reviewForm").count()==1,
                       "HOTEL_REVIEW_FORM_MISSING")
                ensure(page.locator("#reviewSubmit").is_disabled(),
                       "REVIEW_SUBMISSION_ENABLED_WITHOUT_HTTPS_BACKEND")
                print("REAL_TOUR_TO_HOTEL_PHOTOS_DESCRIPTION_REVIEWS=PASS")

                # Supplier hotel descriptions remain, but historical views of a
                # neighborhood and country scenery are NOT actual hotel photos.
                page.goto(base+"hotel.html?id=102610001140",wait_until="domcontentloaded")
                page.wait_for_function(
                   "()=>document.getElementById('description').textContent.includes('Adriatic Palace Pattaya') && "+
                   "document.getElementById('curatedRooms').textContent.includes('Panorama')",
                   timeout=15000)
                ensure("Пратамнак" in page.locator("#description").inner_text(),
                       "ADRIATIC_HOTEL_DETAIL_STILL_GENERIC")
                page.wait_for_function(
                  "()=>document.querySelector('#gallery .hero')!==null",timeout=12000)
                ensure(page.locator("#gallery figure.photo").count()==0,
                       "HISTORIC_SCENERY_WAS_LABELED_AS_PROPERTY_PHOTO")
                ensure("Подтверждённые фотографии" in page.locator("#gallery").inner_text(),
                       "HONEST_HOTEL_MEDIA_PLACEHOLDER_MISSING")

                page.goto(base+"hotel.html?id=102623766108",wait_until="domcontentloaded")
                page.wait_for_function(
                  "()=>document.getElementById('description').textContent.toLowerCase().includes('basaya beach')",
                  timeout=15000)
                ensure("NEW STANDARD" in page.locator("#curatedRooms").inner_text(),
                       "BASAYA_VERIFIED_ROOM_INFO_MISSING")
                page.wait_for_function(
                  "()=>document.querySelector('#gallery .hero')!==null",timeout=12000)
                ensure(page.locator("#gallery img").count()==0,
                       "BASAYA_MUST_NOT_GET_UNRELATED_RESORT_PHOTO")
                print("BASAYA_AND_ADRIATIC_HOTEL_ONLY_PHOTO_POLICY_PASS")

                page.goto(base+"hotel.html?id=102667206879",wait_until="domcontentloaded")
                page.wait_for_function(
                  "()=>document.getElementById('description').textContent.includes('Asia International Hotel') && "+
                  "document.getElementById('gallery').querySelectorAll('figure.photo').length===3",
                  timeout=18000)
                ensure(page.locator("#gallery a").filter(has_text="CC BY-SA 4.0").count()==3,
                       "GUANGZHOU_LICENSED_FACADE_IMAGES_MISSING")
                # Never pass on empty FIGURE shells: pixels must actually load.
                ensure(page.locator("#gallery figure.photo img").count()==3,
                       "GUANGZHOU_ACTUAL_IMG_ELEMENTS_MISSING")
                page.locator("#gallery").scroll_into_view_if_needed()
                page.wait_for_function(
                  "()=>[...document.querySelectorAll('#gallery figure.photo img')]"+
                  ".every(img=>img.complete&&img.naturalWidth>0)",timeout=15000)
                ensure(page.locator('#gallery figure.photo img[src$="width=960"]').count()==3,
                       "WIKIMEDIA_STANDARD_HOTEL_THUMBNAIL_SIZE_MISSING")
                ensure("Вид из гостиницы" not in page.locator("#gallery").inner_text(),
                       "GUANGZHOU_PANORAMAS_MUST_NOT_BE_MISTAKEN_FOR_HOTEL_FACADE")

                # A request for a larger thumbnail may be rate-limited:
                # display the SAME hotel's verified photo at standard 500px.
                page.route("https://commons.wikimedia.org/wiki/Special:FilePath/**",
                  lambda route: route.abort("failed") if
                    route.request.url.endswith("width=960")
                    else route.fulfill(status=200,content_type="image/png",body=pixel))
                page.goto(base+"hotel.html?id=102667206879",wait_until="domcontentloaded")
                page.locator("#gallery").scroll_into_view_if_needed()
                page.wait_for_function(
                  "()=>[...document.querySelectorAll('#gallery figure.photo img')]"+
                  ".length===3&&[...document.querySelectorAll('#gallery figure.photo img')]"+
                  ".every(img=>img.complete&&img.naturalWidth>0&&img.src.endsWith('width=500'))",
                  timeout=18000)
                print("WIKIMEDIA_960_TO_500_HOTEL_IMAGE_RETRY_PASS")
                page.unroute("https://commons.wikimedia.org/wiki/Special:FilePath/**")

                # Check actual decoded photos for four additional, exactly
                # identified hotels in Thailand, Vietnam and China.
                for hid in ("102610001177","102610001141",
                            "102616490643","102667202290"):
                    page.goto(base+"hotel.html?id="+hid,wait_until="domcontentloaded")
                    page.locator("#gallery figure.photo img").first.wait_for(timeout=18000)
                    page.locator("#gallery").scroll_into_view_if_needed()
                    page.wait_for_function(
                       "()=>[...document.querySelectorAll('#gallery figure.photo img')]"+
                       ".some(img=>img.complete&&img.naturalWidth>0)",timeout=15000)
                    ensure(page.locator('#gallery a').filter(has_text="Оригинал").count()>=1,
                           "MISSING_ORIGINAL_LICENSE_CREDIT_"+hid)
                print("FOUR_EXTRA_EXACT_HOTEL_PHOTOS_DECODED_PASS")
                # The prior fallback test intentionally called unroute() on all
                # Commons handlers. Restore the deterministic licensed-photo
                # network fixture before checking public tour preview cards.
                page.route("https://commons.wikimedia.org/wiki/Special:FilePath/**",
                  lambda route: route.fulfill(
                     status=200,content_type="image/png",body=pixel))
                # A particular supplier property may disappear from a
                # rotating source feed. Test exact licensed card images WHEN
                # that hotel is actually offered in the full current catalog,
                # never manufacture an offer to satisfy a screenshot test.
                from urllib.parse import urlencode
                checked_preview_hotel_photos=0
                for country,name,hid in (
                    ("Китай","BAIYUN HOTEL GUANGZHOU","102618075164"),
                    ("Китай","CHINA HOTEL GUANGZHOU","102624989868"),
                    ("Россия","КРАСНОЯРСК, гостиница","102625907920"),
                ):
                    page.goto(base+"?"+urlencode({"country":country,"hotel":name}),
                              wait_until="domcontentloaded")
                    page.wait_for_function(
                        """() => {
                          const coverage=document.querySelector('#previewCoverage')?.textContent||'';
                          return coverage.includes('вариантов каталога.') ||
                            (coverage.includes('предварительные варианты опубликованы по') &&
                             !coverage.includes('Загружается расширенный каталог:'));
                        }""",
                        timeout=50000)
                    offers=page.locator("#previewCards article.offerCard")
                    if offers.count()==0:
                        ensure("пока нет свежих вариантов" in
                               page.locator("#previewCards").inner_text(),
                               "SOURCE_ABSENT_MUST_NOT_FABRICATE_OFFER_"+hid)
                        print("EXACT_HOTEL_NOT_IN_CURRENT_SOURCE="+hid)
                        continue
                    # The text search also looks through resort and room,
                    # so a non-exact hotel can appear. Never count its photo
                    # as proof of a different property's identity or license.
                    exact=page.locator(
                      "#previewCards article.offerCard:has("+
                      "a.hotelLink[href='hotel.html?id="+hid+"'])")
                    if exact.count()==0:
                        print("EXACT_HOTEL_NOT_IN_VISIBLE_RESULTS="+hid)
                        continue
                    checked_preview_hotel_photos+=1
                    # The result feed finishes loading BEFORE its independent
                    # rights-vetted photo indexes. Wait for the matching ID.
                    page.wait_for_function(
                      """hid=>[...document.querySelectorAll(
                        '#previewCards article.offerCard')].some(card=>{
                          const a=card.querySelector('a.hotelLink');
                          return a?.getAttribute('href')==='hotel.html?id='+hid &&
                            card.querySelector('.previewMedia img') &&
                            card.querySelector('.hotelPhotoLabel');
                        })""",arg=hid,timeout=20000)
                    ensure(exact.first.locator(".previewMedia img").count()>0 and
                           exact.first.locator(".hotelPhotoLabel").count()>0,
                           "CURRENT_EXACT_HOTEL_CARD_PHOTO_MISSING_"+hid)
                    exact.first.locator(".previewMedia img").scroll_into_view_if_needed()
                    page.wait_for_function(
                      """hid=>[...document.querySelectorAll(
                        '#previewCards article.offerCard')].some(card=>{
                          const a=card.querySelector('a.hotelLink');
                          const img=card.querySelector('.previewMedia img');
                          return a?.getAttribute('href')==='hotel.html?id='+hid &&
                            img?.complete && img.naturalWidth>0;
                        })""",arg=hid,timeout=20000)
                    ensure(exact.first.locator(".mediaSourceCredit").count()>=1,
                           "EXACT_PREVIEW_HOTEL_PHOTO_SOURCE_MISSING_"+hid)
                print("LIVE_PREVIEW_SOURCE_PRESENT_EXACT_HOTEL_PHOTOS_PASS="+
                      str(checked_preview_hotel_photos))

                # When the actual hotel images fail, do not replace them
                # with photos of Guangzhou skyline or unrelated hotels.
                page.route("https://commons.wikimedia.org/wiki/Special:FilePath/**",
                  lambda route: route.abort("failed"))
                page.goto(base+"hotel.html?id=102667206879",wait_until="domcontentloaded")
                page.locator("#gallery").scroll_into_view_if_needed()
                page.wait_for_function(
                  "()=>document.querySelector('#gallery .hero')!==null",timeout=20000)
                ensure(page.locator("#gallery img").count()==0,
                       "BROKEN_HOTEL_PHOTOS_WERE_NOT_CLEARED")
                print("GUANGZHOU_HOTEL_EXTERIOR_ONLY_AND_FAIL_CLOSED_PASS")

                # Confirm a commercially authorized external hotel's image
                # can be displayed by URL without downloading to Oracle.
                # CI data is synthetic and never enters production JSON.
                mock_manifest={
                  "schema":"jamaica.hotel-media-approved.v1",
                  "hotels":{"102623766108":{
                    "hotel_name":"BASAYA BEACH HOTEL & RESORT","country":"Таиланд",
                    "rights_verified":True,"commercial_publication_allowed":True,
                    "rights_verified_at":"2026-11-21",
                    "permission_reference":"TEST_SIGNED_GRANT_ONLY",
                    "approved_image_hosts":["cdn.approved-hotel.example"],
                    "approved_source_hosts":["www.approved-hotel.example"],
                    "photos":[{
                      "src":"https://cdn.approved-hotel.example/photos/basaya/exterior.jpg",
                      "source":"https://www.approved-hotel.example/basaya/gallery",
                      "license":"contract-authorized",
                      "alt":"Внешний вид BASAYA BEACH HOTEL & RESORT",
                      "credit":"Тестовый разрешённый правообладатель",
                      "kind":"exterior"
                    }]
                  }}
                }
                page.route("**/hotel-media-approved.json",
                  lambda route: route.fulfill(status=200,content_type="application/json",
                    body=json.dumps(mock_manifest,ensure_ascii=False)))
                pixel=b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/QRYAAAAASUVORK5CYII=")
                page.route("https://cdn.approved-hotel.example/photos/basaya/exterior.jpg",
                  lambda route: route.fulfill(status=200,content_type="image/png",body=pixel))
                page.goto(base+"hotel.html?id=102623766108",wait_until="domcontentloaded")
                page.locator('img[src="https://cdn.approved-hotel.example/photos/basaya/exterior.jpg"]').wait_for(timeout=12000)
                page.locator("#gallery").scroll_into_view_if_needed()
                page.wait_for_function(
                  "()=>[...document.querySelectorAll('#gallery figure.photo img')]"+
                  ".some(img=>img.complete&&img.naturalWidth>0)",timeout=12000)
                ensure("использовано с разрешения" in page.locator("#gallery").inner_text(),
                       "EXTERNAL_HOTEL_PHOTO_MISSING_RIGHTS_ATTRIBUTION")
                page.unroute("**/hotel-media-approved.json")
                print("EXTERNAL_HOTEL_CDN_IMAGE_URL_WITH_EXPLICIT_RIGHTS=PASS")

                # Licensed HBX content can be found via id -> shard lookup. The
                # site must NEVER guess a source photo using similar hotel names.
                media_entry={
                  "hotel_name":"BASAYA BEACH HOTEL & RESORT","country":"Таиланд",
                  "rights_verified":True,"commercial_publication_allowed":True,
                  "rights_verified_at":"2026-11-21",
                  "rights_expires_at":"2099-12-31",
                  "permission_reference":"TEST_REAL_HBX_LICENSE_REQUIRED",
                  "approved_image_hosts":["photos.hotelbeds.com"],
                  "approved_source_hosts":["photos.hotelbeds.com"],
                  "photos":[{
                    "src":"https://photos.hotelbeds.com/giata/bigger/00/004200/photo.jpg",
                    "source":"https://photos.hotelbeds.com/giata/00/004200/photo.jpg",
                    "license":"contract-authorized",
                    "alt":"Фото гостиницы BASAYA BEACH HOTEL & RESORT от правообладателя",
                    "credit":"HBX Group licensed property photographer",
                    "kind":"other"
                  }]
                }
                media_index={"schema":"jamaica.hotel-media-feed-index.v1",
                             "total_hotels":1,
                             "entries":{"102623766108":
                                        "hotel-media-feed/part-0001.json"}}
                media_part={"schema":"jamaica.hotel-media-feed-part.v1",
                            "hotels":{"102623766108":media_entry}}
                page.route("**/hotel-media-feed/index.json",
                  lambda route: route.fulfill(status=200,content_type="application/json",
                                             body=json.dumps(media_index)))
                page.route("**/hotel-media-feed/part-0001.json",
                  lambda route: route.fulfill(status=200,content_type="application/json",
                                             body=json.dumps(media_part,ensure_ascii=False)))
                page.route("https://photos.hotelbeds.com/giata/bigger/00/004200/photo.jpg",
                  lambda route: route.fulfill(status=200,content_type="image/png",body=pixel))
                page.goto(base+"hotel.html?id=102623766108",wait_until="domcontentloaded")
                page.locator('img[src="https://photos.hotelbeds.com/giata/bigger/00/004200/photo.jpg"]').wait_for(timeout=12000)
                ensure(page.locator("#gallery figure[data-photo-source=partner]").count()==1,
                       "LICENSED_HBX_SHARD_PHOTO_NOT_DISPLAYED")
                ensure("HBX Group" in page.locator("#gallery").inner_text(),
                       "LICENSED_HBX_PHOTO_CREDIT_MISSING")
                ensure("BASAYA BEACH HOTEL & RESORT" in page.locator("#name").inner_text(),
                       "HBX_PHOTO_WAS_ATTACHED_TO_WRONG_HOTEL")
                print("LICENSED_HBX_HOTEL_ID_MEDIA_SHARD_IN_BROWSER=PASS")
                # Open commercial license and verified identity: no HBX
                # credentials or photo files stored on Oracle.
                page.unroute("**/hotel-media-feed/index.json")
                page.unroute("**/hotel-media-feed/part-0001.json")
                name="BASAYA BEACH HOTEL & RESORT"
                filename="Basaya Beach Hotel - Verified Exterior.jpg"
                from urllib.parse import quote
                media_photo={
                 "file":filename,
                 "src":"https://commons.wikimedia.org/wiki/Special:FilePath/"+
                    quote(filename,safe="!'()*-._~")+"?width=500",
                 "source":"https://commons.wikimedia.org/wiki/File:"+
                    quote(filename.replace(" ","_"),safe="!'()*-._~"),
                 "license":"CC BY-SA 4.0",
                 "license_url":"https://creativecommons.org/licenses/by-sa/4.0/",
                 "author":"Verified photographer",
                 "alt":"Фотография конкретной гостиницы Basaya Beach Hotel & Resort",
                 "kind":"hotel_property","wikidata_qid":"Q123456"}
                open_media_index={
                  "schema":"jamaica.hotel-open-media-index.v1",
                  "total_hotels":1,
                  "entries":{"102623766108":"hotel-open-media/part-0001.json"}}
                open_media_part={
                  "schema":"jamaica.hotel-open-media-part.v1",
                  "hotels":{"102623766108":{
                    "hotel_name":name,"country":"Таиланд",
                    "wikidata_qid":"Q123456",
                    "identity_reviewed":True,
                    "identity_review_reference":"https://www.wikidata.org/wiki/Q123456",
                    "photos":[media_photo]}}}
                page.route("**/hotel-open-media/index.json",
                   lambda route:route.fulfill(status=200,content_type="application/json",
                       body=json.dumps(open_media_index,ensure_ascii=False)))
                page.route("**/hotel-open-media/part-0001.json",
                   lambda route:route.fulfill(status=200,content_type="application/json",
                       body=json.dumps(open_media_part,ensure_ascii=False)))
                page.route(media_photo["src"],
                   lambda route:route.fulfill(status=200,content_type="image/png",body=pixel))
                page.goto(base+"hotel.html?id=102623766108",wait_until="domcontentloaded")
                page.locator('#gallery figure[data-photo-source="commons-open"]').wait_for(timeout=12000)
                page.locator("#gallery").scroll_into_view_if_needed()
                page.wait_for_function(
                  "()=>[...document.querySelectorAll('#gallery figure[data-photo-source=commons-open] img')]"+
                  ".some(img=>img.complete&&img.naturalWidth>0)",timeout=12000)
                ensure(page.locator('#gallery a[href="https://creativecommons.org/licenses/by-sa/4.0/"]').count()==1,
                   "COMMERCIAL_CC_LICENSE_LINK_NOT_VISIBLE")
                ensure(page.locator('#gallery').inner_text().find("Verified photographer")>=0,
                   "COMMONS_PROPERTY_PHOTO_AUTHOR_MISSING")
                ensure(page.locator('#gallery img').count()==1,
                   "VERIFIED_WIKIDATA_COMMONS_PHOTO_NOT_SHOWN")
                print("COMMONS_EXACT_PROPERTY_COMMERCIAL_LICENSE_BROWSER_PASS")
                # Independent safe alternative: direct link to the VERIFIED
                # official hotel gallery, never copy its image bytes into JAMAICA.
                approved_link={"schema":"jamaica.hotel-official-sites.v1",
                  "hotels":{"102623766108":{
                  "hotel_name":"BASAYA BEACH HOTEL & RESORT",
                  "country":"Таиланд",
                  "identity_verified":True,
                  "identity_evidence_url":"https://hotel.example/official-details",
                  "official_site_url":"https://hotel.example/",
                  "gallery_url":"https://hotel.example/gallery",
                  "reviewed_at":"2026-11-21"}}}
                page.route("**/hotel-official-sites.json",
                  lambda route:route.fulfill(status=200,content_type="application/json",
                     body=json.dumps(approved_link,ensure_ascii=False)))
                page.goto(base+"hotel.html?id=102623766108",wait_until="domcontentloaded")
                page.locator('#officialGallery a[href="https://hotel.example/gallery"]').wait_for(timeout=12000)
                ensure(page.locator("#officialGallery").is_visible(),
                  "SAFE_OFFICIAL_HOTEL_GALLERY_LINK_MISSING")
                ensure(page.locator("#officialGallery img").count()==0,
                  "OFFICIAL_SITE_IMAGE_COPYING_NOT_ALLOWED")
                print("LINK_TO_REVIEWED_OFFICIAL_HOTEL_GALLERY_BROWSER_PASS")

                # Mobile variant: single-column offers and collapsed, usable
                # filter drawer with no horizontal page overflow.
                mobile=browser.new_page(viewport={"width":390,"height":844})
                try:
                    mobile.route("**/departure-geo-config.json",lambda route:route.fulfill(status=200,content_type="application/json",body='{"schema":"jamaica.departure-geo-config.v1","enabled":false,"endpoint":""}'))
                    mobile.route("**/tour-visual-evidence.json",
                        lambda route: route.fulfill(status=200,
                            content_type="application/json",
                            body=json.dumps(fixture_proofs,ensure_ascii=False)))
                    mobile.goto(base,wait_until="domcontentloaded")
                    mobile.locator("#previewCards article.offerCard").first.wait_for(timeout=25000)
                    mobile.locator("#nightPicker summary").click()
                    for n in (7,9,14):
                        mobile.locator('#nightChoices input[value="'+str(n)+'"]').check()
                    ensure(mobile.locator("#nightChoices input:checked").count()==3,
                           "MOBILE_MULTI_NIGHTS_CANNOT_SELECT_THREE")
                    ensure(mobile.locator("#nightsSummary").inner_text()=="7, 9, 14 ноч.",
                           "MOBILE_MULTI_NIGHTS_SUMMARY_MISMATCH")
                    mobile.locator("#nightsClear").click()
                    mobile.locator("#nightsDone").click()
                    ensure(mobile.locator("#nightChoices input:checked").count()==0,
                           "MOBILE_MULTI_NIGHTS_RESET_FAILED")
                    print("MULTI_NIGHTS_MOBILE_TOUCH_LAYOUT_PASS")

                    ensure(mobile.locator("#filtersDisclosure").get_attribute("open") is None,
                           "MOBILE_FILTER_DRAWER_NOT_COLLAPSED")
                    mobile.locator("#filtersDisclosure > summary").click()
                    ensure(mobile.locator("#filterCountry").is_visible(),
                           "MOBILE_FILTER_CONTROLS_NOT_ACCESSIBLE")
                    # Wait for media-query layout on current source cards
                    # rather than reading computed style during async first paint.
                    mobile.wait_for_function("""() => {
                        const card=document.querySelector('#previewCards .tourResultCard');
                        return window.matchMedia('(max-width: 580px)').matches &&
                               card && getComputedStyle(card).display==='flex' &&
                               getComputedStyle(card).flexDirection==='column';
                    }""",timeout=12000)
                    # The wait above atomically verifies flex + column on
                    # the rendered card. Do not immediately query a second
                    # card: its node may have been replaced by the next 4k-row
                    # source shard before this separate read executes.
                    ensure(mobile.evaluate(
                        "()=>document.documentElement.scrollWidth<=window.innerWidth+2"),
                        "MOBILE_HORIZONTAL_OVERFLOW")
                    print("JAMAICA_PRO_SEARCH_MOBILE_FILTERS_PASS")
                finally:
                    mobile.close()


                ensure(not errors,"BROWSER_SCRIPT_ERRORS: "+"; ".join(errors[:3]))
                print("JAMAICA_CHROMIUM_CUSTOMER_JOURNEY_PASS")
                print("SELECTED_TOUR_TO_QUOTE=PASS")
                print("UNCONFIGURED_ACCOUNT_PAYMENT=BLOCKED")
                print("DIFFERENT_COUNTRIES_ON_FIRST_PAGE="+str(len(shown)))
                print("FILTERED_COUNTRY="+test_country)
                print("DETAILED_TOUR_LINK=PASS")
                print("PAYMENT_PROTECTED=YES")
                return 0
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()

if __name__=="__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print("JAMAICA_BROWSER_SMOKE_HOLD="+type(exc).__name__+":"+str(exc)[:180])
        raise SystemExit(2)
