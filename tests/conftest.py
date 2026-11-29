"""Фикстуры автотестов (общие для API и E2E): авторизация, фабрики, Playwright-хелперы."""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Iterator

import pytest
import requests

from helpers import (
    ADMIN_EMAIL,
    API_BASE_URL,
    MAILPIT_URL,
    RESPONDENT_EMAIL,
    SEED_EMPLOYEES,
    WEB_BASE_URL,
    ApiClient,
    MailpitClient,
    choice_question_payload,
    message_text,
    now_utc,
    question_payload,
    survey_payload,
    unique_suffix,
)

if TYPE_CHECKING:
    from playwright.sync_api import Page


# ---------------------------------------------------------------------------
# Конфигурация pytest
# ---------------------------------------------------------------------------

def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--api-base", default=API_BASE_URL, help="базовый URL backend API")
    parser.addoption("--mailpit-base", default=MAILPIT_URL, help="базовый URL Mailpit API")


def pytest_collection_modifyitems(config, items):
    """E2E-тесты скипаются, если playwright не установлен.

    Без этого pytest падал бы на collection при попытке импортировать
    playwright-хелперы, и API-only прогон становился бы невозможен.
    """
    try:
        import playwright  # noqa: F401
    except ImportError:
        skip_e2e = pytest.mark.skip(reason="playwright не установлен (pip install playwright)")
        for item in items:
            if "e2e" in item.keywords:
                item.add_marker(skip_e2e)


# ---------------------------------------------------------------------------
# API: базовые URL и клиенты
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def api_base_url(request: pytest.FixtureRequest) -> str:
    return request.config.getoption("--api-base").rstrip("/")


@pytest.fixture(scope="session")
def mailpit_url(request: pytest.FixtureRequest) -> str:
    return request.config.getoption("--mailpit-base").rstrip("/")


@pytest.fixture(scope="session")
def mailpit(mailpit_url: str) -> MailpitClient:
    return MailpitClient(mailpit_url)


@pytest.fixture(scope="session")
def backend_available(api_base_url: str) -> None:
    """Понятная ошибка вместо десятка падений, если бэкенд не поднят."""
    try:
        requests.get(f"{api_base_url}/swagger/v1/swagger.json", timeout=5)
    except requests.RequestException as exc:
        pytest.exit(f"backend недоступен по адресу {api_base_url}: {exc}", returncode=3)


@pytest.fixture
def api(api_base_url: str, backend_available: None) -> ApiClient:
    """Анонимный клиент (без токена)."""
    client = ApiClient(api_base_url)
    yield client
    client.close()


# ---------------------------------------------------------------------------
# API: авторизация через Mailpit
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def login(api_base_url: str, backend_available: None, mailpit: MailpitClient) -> Callable[[str], str]:
    """Возвращает функцию login(email) -> JWT. Токены кэшируются на сессию."""
    cache: dict[str, str] = {}

    def _login(email: str) -> str:
        if email in cache:
            return cache[email]
        marker = now_utc()
        anonymous = ApiClient(api_base_url)
        try:
            send = anonymous.post("/api/auth/send-code", json={"email": email})
            assert send.status_code == 200, f"не запросили код для {email}: {send.text[:200]}"
            code = mailpit.wait_for_login_code(email, since=marker)
            verify = anonymous.post("/api/auth/verify", json={"email": email, "code": code})
            assert verify.status_code == 200, f"не прошёл verify для {email}: {verify.text[:200]}"
            token = verify.json()["token"]
            cache[email] = token
            return token
        finally:
            anonymous.close()

    return _login


@pytest.fixture(scope="session")
def admin_token(login: Callable[[str], str]) -> str:
    return login(ADMIN_EMAIL)


@pytest.fixture(scope="session")
def respondent_token(login: Callable[[str], str]) -> str:
    return login(RESPONDENT_EMAIL)


@pytest.fixture(scope="session")
def admin_api(api_base_url: str, admin_token: str) -> ApiClient:
    client = ApiClient(api_base_url, token=admin_token)
    yield client
    client.close()


@pytest.fixture(scope="session")
def respondent_api(api_base_url: str, respondent_token: str) -> ApiClient:
    client = ApiClient(api_base_url, token=respondent_token)
    yield client
    client.close()


@pytest.fixture(scope="session")
def ivanova_api(api_base_url: str, login: Callable[[str], str]) -> ApiClient:
    client = ApiClient(api_base_url, token=login(SEED_EMPLOYEES["ivanova"]["email"]))
    yield client
    client.close()


@pytest.fixture(scope="session")
def ivanov_api(api_base_url: str, login: Callable[[str], str]) -> ApiClient:
    client = ApiClient(api_base_url, token=login(SEED_EMPLOYEES["ivanov"]["email"]))
    yield client
    client.close()


# ---------------------------------------------------------------------------
# API: фабрики сущностей
# ---------------------------------------------------------------------------

@dataclass
class SurveySetup:
    """Готовый к прохождению опрос: вопросы + матрица + токены доступа."""

    survey_id: int
    title: str
    questions: list[dict] = field(default_factory=list)
    assignments: list[dict] = field(default_factory=list)

    @property
    def choice_question(self) -> dict:
        return next(q for q in self.questions if q["type"] == "SingleChoice")

    @property
    def text_question(self) -> dict:
        return next(q for q in self.questions if q["type"] == "Text")

    def token_for(self, evaluator_id: int) -> str:
        return next(a["token"] for a in self.assignments if a["evaluatorId"] == evaluator_id)

    @property
    def token(self) -> str:
        return self.assignments[0]["token"]

    def answers(self, **overrides: Any) -> list[dict]:
        choice = self.choice_question
        text = self.text_question
        return [
            {"questionId": choice["id"], "selectedOption": overrides.get(
                "selectedOption", choice["options"][0])},
            {"questionId": text["id"], "textAnswer": overrides.get(
                "textAnswer", "Автоматический комментарий")},
        ]


class SurveyFactory:
    """Создаёт тестовые сущности и удаляет их после теста."""

    def __init__(self, client: ApiClient):
        self.client = client
        self.created_surveys: list[int] = []
        self.created_templates: list[int] = []
        self.created_question_templates: list[int] = []
        self.created_respondent_templates: list[int] = []
        self.created_employees: list[int] = []

    def draft(self, **overrides: Any) -> dict:
        overrides.setdefault("title", f"Автотест {unique_suffix()}")
        response = self.client.post("/api/surveys", json=survey_payload(**overrides))
        assert response.status_code == 201, f"опрос не создан: {response.status_code} {response.text}"
        survey = response.json()
        self.created_surveys.append(survey["id"])
        return survey

    def add_question(self, survey_id: int, **overrides: Any) -> dict:
        payload: dict | None = overrides.pop("payload", None)
        payload = payload or question_payload(**overrides)
        response = self.client.post(f"/api/questions/surveys/{survey_id}", json=payload)
        assert response.status_code == 200, f"вопрос не добавлен: {response.status_code} {response.text}"
        return response.json()

    def questions(self, survey_id: int) -> list[dict]:
        response = self.client.get(f"/api/questions/surveys/{survey_id}")
        assert response.status_code == 200, f"список вопросов не получен: {response.text}"
        return response.json()

    def add_matrix_item(self, survey_id: int, evaluator_id: int, target_id: int) -> dict:
        response = self.client.post(
            f"/api/surveys/{survey_id}/matrix",
            json={"evaluatorId": evaluator_id, "targetId": target_id},
        )
        assert response.status_code == 200, f"строка матрицы не добавлена: {response.text}"
        return response.json()

    def publish(self, survey_id: int) -> dict:
        response = self.client.post(f"/api/surveys/{survey_id}/publish")
        assert response.status_code == 200, f"публикация не удалась: {response.status_code} {response.text}"
        return response.json()

    def complete(self, survey_id: int) -> dict:
        response = self.client.post(f"/api/surveys/{survey_id}/complete")
        assert response.status_code == 200, f"завершение не удалось: {response.status_code} {response.text}"
        return response.json()

    def ready_survey(
        self,
        evaluator_ids: tuple[int, ...] = (SEED_EMPLOYEES["petrov"]["id"],),
        target_id: int = SEED_EMPLOYEES["ivanov"]["id"],
        publish: bool = True,
        **survey_overrides: Any,
    ) -> SurveySetup:
        survey = self.draft(**survey_overrides)
        survey_id = survey["id"]
        self.add_question(survey_id, **choice_question_payload(required=True, order=1))
        self.add_question(survey_id, text="Свободный комментарий", type="Text",
                          required=False, order=2)
        questions = self.questions(survey_id)
        assignments = [self.add_matrix_item(survey_id, evaluator_id, target_id)
                       for evaluator_id in evaluator_ids]
        if publish:
            survey = self.publish(survey_id)
        return SurveySetup(
            survey_id=survey_id,
            title=survey["title"],
            questions=questions,
            assignments=assignments,
        )

    def survey_template(self, **overrides: Any) -> dict:
        payload: dict[str, Any] = {
            "name": f"Автотест шаблон {unique_suffix()}",
            "description": "Шаблон для автотеста",
            "questions": [
                {"text": "Вопрос из шаблона", "type": "SingleChoice", "required": True,
                 "order": 1, "options": ["Да", "Нет"]},
            ],
        }
        payload.update(overrides)
        response = self.client.post("/api/SurveyTemplates", json=payload)
        assert response.status_code == 201, f"шаблон опроса не создан: {response.status_code} {response.text}"
        template = response.json()
        self.created_templates.append(template["id"])
        return template

    def question_template(self, **overrides: Any) -> dict:
        payload: dict[str, Any] = {
            "name": f"Автотест вопрос {unique_suffix()}",
            "text": "Текст вопроса из шаблона",
            "type": "Text",
            "options": None,
        }
        payload.update(overrides)
        response = self.client.post("/api/questions/templates", json=payload)
        assert response.status_code == 200, f"шаблон вопроса не создан: {response.status_code} {response.text}"
        template = response.json()
        self.created_question_templates.append(template["id"])
        return template

    def respondent_template(self, **overrides: Any) -> dict:
        payload: dict[str, Any] = {
            "name": f"Автотест респонденты {unique_suffix()}",
            "description": "Шаблон респондентов для автотеста",
            "items": [{"employeeId": SEED_EMPLOYEES["petrov"]["id"]},
                      {"employeeId": SEED_EMPLOYEES["ivanova"]["id"]}],
            "targetEmployeeIds": [SEED_EMPLOYEES["ivanov"]["id"]],
        }
        payload.update(overrides)
        response = self.client.post("/api/respondent-templates", json=payload)
        assert response.status_code == 200, f"шаблон респондентов не создан: {response.text}"
        template = response.json()
        self.created_respondent_templates.append(template["id"])
        return template

    def employee(self, **overrides: Any) -> dict:
        payload: dict[str, Any] = {
            "fullName": f"Сотрудник Автотест {unique_suffix()}",
            "email": f"autotest.{unique_suffix()}@example.com",
            "roles": ["Respondent"],
        }
        payload.update(overrides)
        response = self.client.post("/api/employees", json=payload)
        assert response.status_code == 201, f"сотрудник не создан: {response.status_code} {response.text}"
        employee = response.json()
        self.created_employees.append(employee["id"])
        return employee

    def cleanup(self) -> None:
        for survey_id in self.created_surveys:
            response = self.client.delete(f"/api/surveys/{survey_id}")
            if response.status_code not in (204, 404):
                print(f"[cleanup] опрос {survey_id} не удалён: "
                      f"{response.status_code} {message_text(response)[:120]}")
        for template_id in self.created_templates:
            self.client.delete(f"/api/SurveyTemplates/{template_id}")
        for template_id in self.created_question_templates:
            self.client.delete(f"/api/questions/templates/{template_id}")
        for template_id in self.created_respondent_templates:
            self.client.delete(f"/api/respondent-templates/{template_id}")
        for employee_id in self.created_employees:
            self.client.delete(f"/admin-panel/employees/delete/{employee_id}")


@pytest.fixture
def surveys(admin_api: ApiClient) -> SurveyFactory:
    factory = SurveyFactory(admin_api)
    yield factory
    factory.cleanup()


@pytest.fixture
def ready_survey(surveys: SurveyFactory) -> SurveySetup:
    return surveys.ready_survey()


# ---------------------------------------------------------------------------
# Playwright-хелперы (только для E2E)
# ---------------------------------------------------------------------------

DISABLE_ANIMATIONS_INIT = """
(() => {
    const style = document.createElement('style');
    style.setAttribute('data-test', 'disable-animations');
    style.textContent = `
        *, *::before, *::after {
            animation-duration: 0s !important;
            animation-delay: 0s !important;
            animation-iteration-count: 1 !important;
            transition-duration: 0s !important;
            transition-delay: 0s !important;
            scroll-behavior: auto !important;
        }
    `;
    document.documentElement.appendChild(style);
})();
"""


def stabilize_page(page: "Page") -> None:
    """Гасит CSS-анимации и транзишены до первого рендера страницы.

    Без этого Playwright ловит 'element is not stable' на опциях react-select:
    форма матрицы анимируется (animate-fadeInUp), меню следует за триггером,
    bbox опции всё время меняется. Вызывать сразу после new_page().
    """
    page.add_init_script(DISABLE_ANIMATIONS_INIT)


def jwt_claims(token: str) -> dict:
    """Декодирует payload JWT без проверки подписи (только для тестов)."""
    _, payload, _ = token.split(".")
    padded = payload + "=" * (-len(payload) % 4)
    return json.loads(base64.urlsafe_b64decode(padded))


def switch_to_list_view(page: "Page") -> None:
    """Переключает матрицу в режим списка (toggle role='switch')."""
    from playwright.sync_api import expect  # ленивый импорт

    toggle = page.locator("button[role='switch']").first
    if toggle.get_attribute("aria-checked") == "true":
        toggle.click()
    # ждём, пока в DOM появится форма списка (combobox'ы)
    expect(page.get_by_placeholder("Выберите сотрудника").first).to_be_visible(timeout=10_000)


def matrix_list_mode(page: "Page") -> None:
    """Синоним switch_to_list_view — оставлен для читаемости тестов матрицы."""
    switch_to_list_view(page)


def pick_employee(page: "Page", name: str, index: int) -> None:
    """Выбирает сотрудника в react-select по имени.

    index — 1-based номер combobox'а на странице (1 = «Кого оценивают»,
    2 = «Кто оценивает» в режиме списка матрицы).

    Клик по опции откладывается до стабилизации её bbox между двумя
    animation frames: react-select перерисовывает список после ввода,
    и без этого Playwright ретраит клик 30 секунд и падает.
    """
    from playwright.sync_api import expect  # ленивый импорт

    combobox = page.get_by_role("combobox").nth(index - 1)
    combobox.click()

    option = page.get_by_role("option", name=name, exact=True)
    option.wait_for(state="visible", timeout=10_000)

    page.wait_for_function(
        """(name) => {
            const el = [...document.querySelectorAll('[role=option]')]
                .find(o => o.getAttribute('aria-label') === name);
            if (!el) return false;
            const r1 = el.getBoundingClientRect();
            return new Promise(resolve => requestAnimationFrame(() => {
                const r2 = el.getBoundingClientRect();
                resolve(
                    r1.top === r2.top && r1.left === r2.left &&
                    r1.width === r2.width && r1.height === r2.height
                );
            }));
        }""",
        arg=name,
        timeout=10_000,
    )
    option.click()

@pytest.fixture
def admin_page(browser, admin_token) -> Iterator["Page"]:
    """Авторизованный админ в отдельном контексте с погашенными анимациями."""
    context = browser.new_context(reduced_motion="reduce")
    page = context.new_page()
    stabilize_page(page)
    page.goto(f"{WEB_BASE_URL}/login")
    page.evaluate(
        """([token, name, email]) => {
            localStorage.setItem('authToken', token);
            localStorage.setItem('userName', name);
            localStorage.setItem('userEmail', email);
            localStorage.setItem('isAdmin', 'true');
        }""",
        [admin_token, SEED_EMPLOYEES["sysadmin"]["fullName"], ADMIN_EMAIL],
    )
    page.goto(f"{WEB_BASE_URL}/")
    yield page
    context.close()


@pytest.fixture
def future_dates():
    """Пара дат для <input type='datetime-local'> — обе в будущем."""
    from datetime import timedelta
    start = now_utc() + timedelta(days=1)
    end = start + timedelta(days=30)
    return (
        start.strftime("%Y-%m-%dT%H:%M"),
        end.strftime("%Y-%m-%dT%H:%M"),
    )


@pytest.fixture
def created_survey_ids(admin_api):
    """Список id для автоочистки опросов, созданных через UI."""
    ids: list[int] = []
    yield ids
    for sid in ids:
        try:
            admin_api.delete(f"/api/surveys/{sid}")
        except Exception:
            pass


@pytest.fixture
def unique_title():
    def _make(prefix: str) -> str:
        return f"{prefix} {unique_suffix()}"
    return _make


@pytest.fixture
def toast(admin_page):
    """Ждёт появления тоста с указанным текстом в админской сессии."""
    from playwright.sync_api import expect
    def _wait(text: str, timeout: int = 10_000) -> None:
        expect(admin_page.get_by_text(text, exact=False).first).to_be_visible(timeout=timeout)
    return _wait