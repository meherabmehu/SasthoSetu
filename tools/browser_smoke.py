"""Browser checks against tools/review_server.py, never the hosted application.

python tools/review_server.py  # terminal 1
python tools/browser_smoke.py # terminal 2; install Playwright's Chromium first
"""
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

BASE = os.environ.get("QA_BASE_URL", "http://127.0.0.1:8765")
NUMBER_ANSWERS = {"age": "30", "hx:preg:months": "4", "duration": "2"}


def answer_page(page, overrides=None):
    """Answer every question on the interview page and press its button.

    Yes/no questions get "no", other choices "Not sure", typed questions a
    plain value, unless ``overrides`` names the answer. Returns the ids.
    """
    overrides = overrides or {}
    keys = []
    rows = page.locator("#followUpCard [data-row]").all()
    for row in rows:
        key = row.get_attribute("data-row")
        keys.append(key)
        radios = row.locator('input[type="radio"]')
        if radios.count():
            values = radios.evaluate_all("inputs => inputs.map(input => input.value)")
            choice = overrides.get(key) or ("no" if "no" in values else "unknown")
            if len(rows) == 1:
                # A single choice question moves on as soon as it is tapped.
                with page.expect_response(lambda response: "/triage/" in response.url):
                    row.locator(f'input[value="{choice}"]').click()
                return keys
            row.locator(f'input[value="{choice}"]').check()
        else:
            row.locator("input").fill(overrides.get(key) or NUMBER_ANSWERS.get(key, "না"))
    with page.expect_response(lambda response: "/triage/" in response.url):
        page.locator("#continueFollowUp").click()
    return keys


def choose(page, selector):
    """Tap an answer and move on: one tap is enough on a one-question page."""
    single = page.locator("#followUpCard [data-row]").count() == 1
    page.locator(selector).click()
    if not single:
        page.locator("#continueFollowUp").click()


def finish_interview(page, result="#result .severity-banner", overrides=None):
    """Answer the interview page by page until the assessment appears.

    Returns the pages, each a list of question ids, in the order asked.
    """
    pages = []
    for _ in range(8):
        page.locator(f"{result}, #followUpCard").first.wait_for()
        if page.locator(result).count():
            return pages
        pages.append(answer_page(page, overrides))
    raise AssertionError(f"interview did not finish: {pages}")


def run():
    with sync_playwright() as playwright:
        # A synthetic microphone lets the voice recording path run headless.
        options = {"headless": True, "args": [
            "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
        ]}
        if os.environ.get("QA_CHROMIUM_PATH"):
            options["executable_path"] = os.environ["QA_CHROMIUM_PATH"]
        browser = playwright.chromium.launch(**options)
        context = browser.new_context(viewport={"width": 390, "height": 844})
        import json
        context.add_init_script("localStorage.setItem('sasthosetu.apiBase', " +
                                json.dumps(BASE + "/api/v1") + ");")
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(BASE + "/login.html")
        page.locator("#loginEmail").fill("patient@qa.example")
        page.locator("#loginPassword").fill("BrowserDemo123!")
        page.locator("#loginBtn").click()
        page.wait_for_url(lambda url: "login.html" not in str(url))

        page.goto(BASE + "/docs")
        page.get_by_role("button", name="An interview that stops when it has enough context").click()
        page.locator("#caseResult").get_by_text("Questions and answers").wait_for()
        page.get_by_role("button", name="Reported warning signs bypass the interview").click()
        page.locator("#caseResult").get_by_text("Emergency Medicine").wait_for()
        page.get_by_role("button", name="An image category and a separate symptom in one form").click()
        page.locator("#caseResult").get_by_text("Image category", exact=True).wait_for()
        assert page.locator("#evaluationCard table").count()
        assert page.locator("#interviewReport tbody tr").count() >= 12
        assert page.locator("#product tbody tr").count() >= 12
        page.get_by_role("heading", name="API availability").wait_for()
        assert "Registered" in page.locator("#product li").filter(has_text="/api/v1/fhir/metadata").inner_text()
        assert context.request.get(BASE + "/api/v1/docs/status").json()["live"]["users"] > 0

        # Voice input: a microphone recording sent for server transcription
        # fills the note. It runs in its own context so that browser speech
        # recognition can be removed, which makes the recording path run, and
        # so that the service worker is blocked, which lets the fixtures below
        # answer the API calls it would otherwise make itself.
        voice = browser.new_context(
            viewport={"width": 390, "height": 844},
            permissions=["microphone"], service_workers="block",
        )
        voice.add_init_script(
            "localStorage.setItem('sasthosetu.apiBase', " + json.dumps(BASE + "/api/v1") + ");"
            "for (const name of ['SpeechRecognition', 'webkitSpeechRecognition'])"
            " Object.defineProperty(window, name, {value: undefined, configurable: true});")
        voice.route("**/ai/data-sources/status", lambda route: route.fulfill(
            json={"voice": {"server_transcription_configured": True}}))
        recordings = []

        def transcribe_fixture(route):
            recordings.append(route.request.headers["content-type"])
            route.fulfill(json={"transcript": "fever and cough"})

        voice.route("**/ai/voice/transcribe", transcribe_fixture)
        voice_page = voice.new_page()
        voice_page.on("pageerror", lambda error: errors.append(str(error)))
        voice_page.goto(BASE + "/login.html")
        voice_page.locator("#loginEmail").fill("patient@qa.example")
        voice_page.locator("#loginPassword").fill("BrowserDemo123!")
        voice_page.locator("#loginBtn").click()
        voice_page.wait_for_url(lambda url: "login.html" not in str(url))
        voice_page.goto(BASE + "/triage.html")
        microphone = voice_page.locator("#micBtn")
        microphone.wait_for()
        microphone.click()
        voice_page.locator('#micBtn[aria-pressed="true"]').wait_for()
        voice_page.locator("#submitBtn").click()
        voice_page.locator("#symptomError").wait_for()
        assert microphone.evaluate("(element) => document.activeElement === element")
        microphone.click()
        voice_page.wait_for_function("document.querySelector('#symptoms').value === 'fever and cough'")
        assert len(recordings) == 1 and "multipart/form-data" in recordings[0]
        voice_page.locator("#submitBtn").click()
        voice_page.locator("#symptomError").wait_for()
        assert voice_page.locator("#voiceConfirmed").evaluate("(element) => document.activeElement === element")
        wording_requests = []

        def review_wording_fixture(route):
            wording_requests.append(route.request.post_data_json)
            route.fulfill(json={"status": "reviewed", "suggestions": [
                {"id": "rash", "label_en": "Rash", "label_bn": "র‍্যাশ"},
                {"id": "headache", "label_en": "Headache", "label_bn": "মাথাব্যথা"},
            ]})

        voice.route("**/triage/wording-review", review_wording_fixture)
        voice_page.locator("#reviewWording").click()
        assert not wording_requests
        voice_page.locator("#voiceConfirmed").check()
        voice_page.locator("#reviewWording").click()
        voice_page.locator('#wordingOptions input[value="rash"]').check()
        assert wording_requests[0]["allow_external_review"] is True
        with voice_page.expect_response(lambda response: response.url.endswith("/triage/follow-up")) as confirmed:
            voice_page.locator("#submitBtn").click()
        assert confirmed.value.request.post_data_json["modality"] == "voice"
        assert confirmed.value.request.post_data_json["answers"] == {"symptom:rash": "yes"}
        voice.close()

        page.goto(BASE + "/triage.html")
        page.locator("#chips .chip").first.wait_for()
        # Switching language must not lose what the patient typed.
        page.locator("#symptoms").fill("typed before switching")
        with page.expect_navigation():
            page.locator("#langBtn").click()
        page.locator("#chips .chip").first.wait_for()
        assert page.locator("#symptoms").input_value() == "typed before switching"
        assert page.evaluate("sessionStorage.getItem('sasthosetu.typed')") is None
        with page.expect_navigation():
            page.locator("#langBtn").click()
        page.locator("#chips .chip").first.wait_for()
        page.locator("#symptoms").fill("fever and cough")
        with page.expect_response(lambda response: response.url.endswith("/triage/follow-up")) as simple:
            page.locator("#submitBtn").click()
        assert [q["id"] for q in simple.value.json()["questions"]] == ["symptom:shortness_of_breath"]
        page.locator("#continueFollowUp").click()
        page.locator("#followUpError").wait_for()
        assert not page.locator("#result .severity-banner").count()
        # Tapping the answer moves on at once; each later question has its own screen.
        with page.expect_response(lambda response: response.url.endswith("/triage/follow-up")) as asked:
            page.locator('input[data-question="symptom:shortness_of_breath"][value="no"]').click()
        assert [q["id"] for q in asked.value.json()["questions"]] == ["age"]
        progress = page.locator("#followUpProgress").inner_text()
        assert ("Question 1 of up to 5" in progress or "প্রশ্ন ১ / সর্বোচ্চ ৫" in progress), progress
        assert page.locator('input[data-question="age"]').get_attribute("inputmode") == "numeric"
        page.locator('input[data-question="age"]').fill("abc")
        with page.expect_response(lambda response: response.url.endswith("/triage/follow-up")):
            page.locator("#continueFollowUp").click()
        page.locator("#followUpError").wait_for()
        assert page.locator("#followUpError").inner_text().strip()
        assert page.locator('[data-row="age"].is-missing').count() == 1
        with page.expect_response(lambda response: urlparse(response.url).path.endswith("/triage/sessions")) as routine:
            pages = finish_interview(page)
        assert routine.value.ok
        assert all(len(keys) == 1 for keys in pages) and len(pages) <= 5, pages
        assert page.locator("#result .severity-banner").count()

        # Age, temperature and the answers point to one cause, shown with its chance.
        page.locator("#symptoms").fill("pet betha ar bomi")
        page.locator("#age").fill("22")
        page.locator("#temp").fill("101.5")
        page.locator("#submitBtn").click()
        finish_interview(page, overrides={
            "hx:abdomen:site": "lower_right", "hx:abdomen:pattern": "constant", "sex": "male",
        })
        likely = page.locator("#likelyCauses h3").inner_text()
        assert ("appendicitis" in likely.lower() or "অ্যাপেন্ডিসাইটিস" in likely) and "%" in likely, likely
        page.locator("#temp").fill("")

        # A man is never asked about periods, and every page says what was
        # understood from the note and why the question is asked.
        page.locator("#symptoms").fill("fever, vomiting, weakness")
        page.locator("#age").fill("30")
        page.locator("#submitBtn").click()
        cards, reasons = [], 0
        for _ in range(14):
            page.locator("#result .severity-banner, #followUpCard").first.wait_for()
            if page.locator("#result .severity-banner").count():
                break
            assert page.locator("#understoodSymptoms").count(), "the understood symptoms are not shown"
            reasons += page.locator("#followUpCard .follow-up-reason").count()
            cards.append(page.locator("#followUpCard").inner_text())
            answer_page(page, {"sex": "male"})
        else:
            raise AssertionError(f"interview did not finish: {cards}")
        understood = cards[0].lower()
        assert "weakness" in understood or "দুর্বলতা" in understood, cards[0]
        assert reasons, "no question said why it is asked"
        assert not any("period" in card.lower() or "মাসিক" in card for card in cards), cards
        page.locator("#age").fill("")

        page.locator("#symptoms").fill("chest pain, vomiting and diarrhea")
        page.locator("#submitBtn").click()
        page.locator("#noneOfThese").wait_for()
        assert page.locator("#followUpCard [data-row]").count() >= 3
        with page.expect_response(lambda response: response.url.endswith("/triage/follow-up")):
            page.locator("#noneOfThese").click()
        assert not page.locator("#noneOfThese").count()
        # Five questions, and here one more: with watery stool and vomiting,
        # cholera is still possible behind gastroenteritis after the fifth.
        mixed = finish_interview(page)
        assert len(mixed) <= 6, mixed

        page.locator("#symptoms").fill("high fever and body ache")
        with page.expect_response(lambda response: response.url.endswith("/triage/follow-up")) as interview:
            page.locator("#submitBtn").click()
        assert interview.value.ok
        with page.expect_response(lambda response: urlparse(response.url).path.endswith("/triage/sessions")) as assessment:
            choose(page, 'input[data-question="dengue_warning_abdomen"][value="yes"]')
        assert assessment.value.json()["triage_level"] == "EMERGENCY"
        page.locator("#result .severity-banner.severity-5").wait_for()

        uploads = []

        def screen_fixture(route):
            uploads.append(route.request.url.rsplit("/", 1)[-1])
            assert "multipart/form-data" in route.request.headers["content-type"]
            route.fulfill(json={
                "band": "doctor_review", "advice": "Image review fixture",
                "advice_bn": "ছবি স্ক্রিনিং টেস্ট", "disclaimer": "Fixture",
                "findings": [{"name_en": "Fixture finding", "likelihood": 0.6}],
            })

        photo = {"name": "fixture.png", "mimeType": "image/png", "buffer": b"synthetic fixture"}
        # The interview has no skip button: each image is screened once its
        # question is answered.
        for kind, question, answer in (
            ("skin", "skin_change", "2"), ("xray", "symptom:shortness_of_breath", "no"),
            ("eye", "vision_change", "unknown"), ("oral", "oral_lesion", "unknown"),
        ):
            page.route(f"**/ai/{kind}-check/status", lambda route: route.fulfill(json={"available": True}))
            page.route(f"**/ai/{kind}-check", screen_fixture)
            page.goto(f"{BASE}/{kind}.html")
            page.wait_for_url(f"**/triage.html?image={kind}")
            assert page.locator("#imageKind").input_value() == kind
            assert page.locator("#imageKind option").count() == 5
            page.locator("#imageUpload").set_input_files(photo)
            page.locator("#imagePreview").wait_for()
            page.locator("#submitBtn").click()
            page.locator(f'[data-question="{question}"]').first.wait_for(state="attached")
            assert len(uploads) == ("skin", "xray", "eye", "oral").index(kind)
            if question.startswith("symptom:"):
                choose(page, f'input[data-question="{question}"][value="{answer}"]')
            else:
                page.locator(f'input[data-question="{question}"]').fill(answer)
                page.locator("#continueFollowUp").click()
            page.locator("#imageResult .card h3").wait_for()
            assert uploads[-1] == f"{kind}-check"

        # The photo and its category are separate inputs: changing the category
        # keeps the chosen photo and clears the previous category's result.
        page.locator("#imageKind").select_option("xray")
        assert page.locator("#imageUpload").input_value()
        assert not page.locator("#imageResult .card").count()
        page.locator("#symptoms").fill("vomiting")
        page.locator("#submitBtn").click()
        finish_interview(page)
        page.locator("#imageResult .card h3").wait_for()
        assert uploads[-1] == "xray-check"

        page.locator("#symptoms").fill("chest pain and difficulty breathing")
        page.locator("#submitBtn").click()
        page.locator("#result .severity-banner.severity-5").wait_for()
        assert not page.locator("#followUpCard").count()
        assert len(uploads) == 5

        page.goto(BASE + "/triage.html?image=1")
        page.locator("#imageKind").wait_for()
        page.locator("#symptoms").fill("chest pain and difficulty breathing")
        page.locator("#submitBtn").click()
        page.locator("#result .severity-banner.severity-5").wait_for()
        assert len(uploads) == 5

        def sign_in(name):
            page.goto(BASE + "/index.html")
            page.evaluate("""async name => {
              const {api} = await import('./assets/js/api.js');
              await api.login(name + '@qa.example', 'BrowserDemo123!');
            }""", name)

        sign_in("admin")
        page.goto(BASE + "/docs-admin.html")
        form = page.locator("#publicationForm")
        form.wait_for()
        page.locator("#addMember").click()
        page.locator('#memberFields [data-key="name"]').fill("QA Member")
        page.locator('#memberFields [data-key="role"]').fill("Demo reviewer")
        page.locator("#previewContent").click()
        page.locator("#preview").get_by_text("QA Member · Demo reviewer", exact=True).wait_for()
        page.locator('[data-key="architecture_steps"]').fill("Fixture input\nFixture verification")
        problem = page.locator('[data-key="problem"]')
        problem.fill("Fixture proof")
        problem.select_text()
        page.get_by_role("button", name="Bold for Problem", exact=True).click()
        assert problem.input_value() == "**Fixture proof**"
        page.locator('[data-section-id="product"] [draggable]').drag_to(
            page.locator('[data-section-id="problem"] [draggable]')
        )
        assert page.locator("#sectionOrder > li").first.get_attribute("data-section-id") == "product"
        page.get_by_role("button", name="Save private draft").click()
        page.locator("#publicationStatus").get_by_text("Private draft saved.", exact=False).wait_for()
        unpublished = context.request.get(BASE + "/api/v1/docs/public").json()
        assert "draft" not in unpublished
        assert unpublished["content"]["sections"].get("architecture_steps") != "Fixture input\nFixture verification"
        page.reload()
        page.locator("#publicationForm").wait_for()
        assert page.locator('[data-key="architecture_steps"]').input_value() == "Fixture input\nFixture verification"
        form.locator('[name="year"]').fill("2099")
        page.locator("#applyJudgingWindow").click()
        form.get_by_role("button", name="Save and publish").click()
        page.locator("#publicationStatus").get_by_text("Public access is closed.", exact=False).wait_for()
        for path in ("/docs", "/docs.html", "/api/v1/docs/public", "/api/v1/docs/status",
                     "/api/v1/docs/export", "/api/v1/docs/cases/routine"):
            response = context.request.get(BASE + path)
            assert response.status == 404, path
            assert response.headers["cache-control"] == "no-store", path
        form.locator('[name="starts_at"]').fill("")
        form.locator('[name="ends_at"]').fill("")
        form.get_by_role("button", name="Save and publish").click()
        page.locator("#publicationStatus").get_by_text("Public now.", exact=False).wait_for()
        page.goto(BASE + "/docs")
        page.locator("#teamGrid").get_by_text("QA Member", exact=True).wait_for()
        page.locator("#architecture svg[role='img']").wait_for()
        assert page.locator('#problem [data-content="problem"] strong').inner_text() == "Fixture proof"
        assert page.locator("main > section").first.get_attribute("id") == "product"
        page.get_by_role("searchbox", name="Topic in Bangla, Banglish or English").fill("pet betha")
        page.get_by_role("button", name="Find sources").click()
        page.locator("#referenceResults").get_by_role("link", name="NHS guidance on abdominal pain").wait_for()
        sign_in("patient")

        page.goto(BASE + "/account.html")
        page.locator("#careAccess button[data-doctor]").wait_for()
        consent_button = page.locator("#careAccess button[data-doctor]").first
        if consent_button.get_attribute("data-granted") == "true":
            consent_button.click()
            page.wait_for_function("document.querySelector('#careAccess button')?.dataset.granted === 'false'")
        consent_button.click()
        page.wait_for_function("document.querySelector('#careAccess button')?.dataset.granted === 'true'")
        page.locator("#verifyEmail").click()
        page.wait_for_function("document.getElementById('verifyStatus').textContent.length > 0")

        page.goto(BASE + "/labs.html")
        page.locator("button[data-id='qa-cbc']").wait_for()
        page.locator("button[data-id='qa-cbc']").click()
        page.wait_for_url("**/records.html")
        page.locator("#labsTab").click()
        page.get_by_text("Complete Blood Count", exact=True).first.wait_for()
        page.locator("button[data-consent]").first.click()
        page.locator("button[data-pay-lab]").first.click()
        page.locator("#labPaymentSimulator button[data-status='COMPLETED']").click()
        page.wait_for_function("document.getElementById('labPaymentSimulator').textContent === 'DEMO: COMPLETED'")

        sign_in("operator")
        page.goto(BASE + "/provider.html")
        page.locator("#provider option[value='qa-lab']").wait_for(state="attached")
        page.locator("#provider").select_option("qa-lab")
        page.locator("button[data-result]").first.wait_for()
        page.locator("button[data-result]").first.click()
        page.locator("#summary").fill("QA result: normal blood count")
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("#publishResult").click()
        page.get_by_text("QA result: normal blood count", exact=True).first.wait_for()

        sign_in("patient")
        page.goto(BASE + "/records.html")
        page.locator("#labsTab").click()
        page.get_by_text("QA result: normal blood count", exact=True).first.wait_for()
        # No private API responses may enter the worker's unscoped cache.
        page.evaluate("navigator.serviceWorker.ready")
        count = page.evaluate("""async () => {
          let count = 0;
          for (const name of await caches.keys()) {
            for (const req of await (await caches.open(name)).keys()) {
              if (new URL(req.url).pathname.includes('/api/v1/')) count++;
            }
          }
          return count;
        }""")
        assert count == 0, "Private responses leaked to the worker cache"
        page.evaluate("""async () => {
          const {queue, session} = await import('./assets/js/api.js');
          await queue.add({ path: '/users/me', method: 'PATCH', body: {full_name: 'secret-marker'} }, session.token);
        }""")
        raw_storage = page.evaluate("JSON.stringify({...localStorage})")
        assert "secret-marker" not in raw_storage, "Queue is stored as plaintext"
        context.set_offline(True)
        page.evaluate("""async () => {
          const {api} = await import('./assets/js/api.js'); await api.logout();
        }""")
        context.set_offline(False)
        sign_in("other")
        identity = page.evaluate("""async () => {
          const {api, queue, flushQueue} = await import('./assets/js/api.js');
          await flushQueue(); return {me: await api.get('/auth/me'), size: queue.size};
        }""")
        assert identity["size"] == 0
        assert identity["me"]["full_name"] != "secret-marker", "Previous account's write replayed"

        # A failed identity lookup must not leave a usable token paired with
        # the preceding account's locally cached profile.
        rejected = page.evaluate("""async () => {
          const {api, session} = await import('./assets/js/api.js');
          const originalFetch = window.fetch;
          window.fetch = (url, ...args) => String(url).endsWith('/auth/me')
            ? Promise.reject(new TypeError('Simulated identity network failure'))
            : originalFetch(url, ...args);
          try { await api.login('patient@qa.example', 'BrowserDemo123!'); return false; }
          catch { return !session.token && !session.user; }
          finally { window.fetch = originalFetch; }
        }""")
        assert rejected, "Failed login identity lookup retained a prior identity"

        sign_in("doctor")
        for path in ["doctor.html", "doctor-schedule.html", "consultations.html"]:
            page.goto(BASE + "/" + path)
            page.locator("main").wait_for()
        sign_in("admin")
        page.goto(BASE + "/admin.html")
        page.locator("#loadOutbox").click()
        page.locator("#outbox a").first.wait_for()
        verify_link = page.locator("#outbox a").first.get_attribute("href")
        page.goto(BASE + "/" + verify_link)
        page.locator("#submit").click()
        page.wait_for_function("document.getElementById('result').textContent === 'Email verified.'")
        for path in ["labs.html", "provider.html", "account-action.html"]:
            page.goto(BASE + "/" + path)
            overflow = page.evaluate("document.documentElement.scrollWidth > innerWidth + 1")
            assert not overflow, f"Mobile horizontal overflow: {path}"
        # Translation toggle remains usable on a desktop viewport too.
        page.set_viewport_size({"width": 1440, "height": 900})
        page.goto(BASE + "/account.html")
        page.locator("#langBtn").click()
        page.locator("#profileName").wait_for()
        Path(".tmp").mkdir(exist_ok=True)
        page.screenshot(path=".tmp/browser-smoke.png", full_page=True)
        assert not errors, "Browser script errors: " + repr(errors)
        browser.close()
    print("Browser checks passed: judging cases, publication controls, login, adaptive triage, consent, labs, "
          "operator report, email verification, "
          "encrypted queue, cross-account isolation, portals, mobile layout and language toggle.")


if __name__ == "__main__":
    run()
