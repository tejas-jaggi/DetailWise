import json
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase

from bookings.models import Booking, Service
from bookings.tests.test_time_validation import at_central, frozen
from guidance.llm import LLMUnavailable
from guidance.rate_limit import RateLimitUnavailable
from guidance.suggestions import get_candidates
from guidance.tests.fixtures import forecast_payload
from guidance.weather import WeatherUnavailable


URL = "/guidance/suggest/"
FRIDAY = "2026-11-20"
SATURDAY = "2026-11-21"


def window(day=SATURDAY, start="09:15", end="09:30"):
    return {"date": day, "start": start, "end": end}


class SuggestionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = get_user_model().objects.create_user("suggestion-customer")
        cls.staff = get_user_model().objects.create_user("suggestion-staff", is_staff=True)
        cls.services = {service.slug: service.pk for service in Service.objects.all()}

    def setUp(self):
        self.client.force_login(self.customer)
        self.moment = frozen(at_central(2026, 11, 20, 8, 0))
        self.moment.start()
        self.addCleanup(self.moment.stop)
        data = forecast_payload(start=date.fromisoformat(FRIDAY), hourly={
            "precipitation_probability": {
                f"{FRIDAY}T10:00": 70, f"{SATURDAY}T10:00": 15,
                f"{SATURDAY}T11:00": 25, f"{SATURDAY}T12:00": 62,
            },
        })
        data["daily"]["precipitation_probability_max"][:2] = [85, 85]
        self.snapshot = self.enterContext(patch("guidance.weather.fetch_forecast", return_value=data))
        self.model = self.enterContext(patch("guidance.llm.request_comparison", create=True))
        self.model.side_effect = LLMUnavailable("timeout")

    def request(self, windows, preference="", service="exterior-wash"):
        return self.client.post(URL, {
            "service": self.services[service], "windows": json.dumps(windows), "preference": preference,
        })

    def test_exterior_and_mixed_rank_start_hour_from_one_snapshot(self):
        for service in ("exterior-wash", "full-detail"):
            with self.subTest(service=service):
                self.snapshot.reset_mock()
                self.model.reset_mock()
                response = self.request([window(FRIDAY), window()], service=service)
                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(body["source"], "fallback")
                first, second = body["suggestions"]
                self.assertEqual(first["window"], window())
                self.assertEqual(first["facts"]["time"], "09:15")
                self.assertEqual(first["facts"]["appt_rain_interval"], ["09:00", "10:00"])
                self.assertEqual(first["facts"]["appt_rain_chance_pct"], 15)
                self.assertEqual(second["facts"]["appt_rain_chance_pct"], 70)
                self.assertIn("exterior work", first["reason"])
                self.assertIn("rain remains a concern", second["reason"])
                self.snapshot.assert_called_once()
                self.model.assert_called_once()
        self.assertEqual(Booking.objects.count(), 0)

    def test_interior_default_keeps_rainy_earliest_but_can_avoid_rain(self):
        windows = [window(FRIDAY), window()]
        result = self.request(windows, service="interior-clean").json()["suggestions"][0]
        self.assertEqual(result["facts"]["date"], FRIDAY)
        self.assertIn("less impact on interior work", result["reason"])
        result = self.request(windows, "avoid_rain", "interior-clean").json()["suggestions"][0]
        self.assertEqual(result["facts"]["date"], SATURDAY)

    def test_earlier_start_prefers_earliest_in_best_band(self):
        saturday_rain = self.snapshot.return_value["hourly"]["precipitation_probability"]
        saturday_rain[10] = 18
        first = self.request([window(FRIDAY), window()], "earlier").json()["suggestions"][0]
        self.assertEqual(first["facts"]["date"], FRIDAY)
        self.assertIn("similar", first["reason"])

    def test_interior_earlier_prefers_time_even_when_the_first_start_is_rainy(self):
        self.model.side_effect = lambda _facts, sentences: {"comparison": sentences[0]}
        body = self.request([window(FRIDAY), window()], "earlier", "interior-clean").json()
        first = body["suggestions"][0]
        self.assertEqual(first["facts"]["date"], FRIDAY)
        self.assertEqual(first["facts"]["appt_rain_chance_pct"], 70)
        self.assertIn("interior work", first["reason"])
        self.assertIn("interior work", body["comparison"])

    def test_interior_can_use_hourly_weather_when_rain_is_missing(self):
        self.snapshot.return_value["hourly"]["precipitation_probability"][10] = None
        windows = [window(FRIDAY), window()]
        for preference in ("", "earlier"):
            with self.subTest(preference=preference):
                cards = self.request(windows, preference, "interior-clean").json()["suggestions"]
                self.assertEqual(cards[0]["facts"]["date"], FRIDAY)
                self.assertIsNone(cards[0]["facts"]["appt_rain_chance_pct"])
        for preference in ("avoid_rain", "next_two_hours"):
            with self.subTest(preference=preference):
                cards = self.request(windows, preference, "interior-clean").json()["suggestions"]
                self.assertEqual([card["facts"]["date"] for card in cards], [SATURDAY])
        for field in ("temperature_2m", "wind_speed_10m"):
            self.snapshot.return_value["hourly"][field][9] = None
        body = self.request([window(FRIDAY)], service="interior-clean").json()
        self.assertEqual(body["status"], "weather_unavailable")

    def test_two_hours_requires_all_overlapping_intervals(self):
        windows = [window(start="09:00", end="09:30")]
        before = self.request(windows, "next_two_hours").json()["suggestions"][0]
        self.assertEqual(before["facts"]["time"], "09:00")
        self.assertEqual(before["two_hour_rain_chance_pct"], 25)
        later = self.request([window()], "next_two_hours").json()["suggestions"][0]
        self.assertEqual(later["two_hour_rain_chance_pct"], 62)
        self.snapshot.return_value["hourly"]["precipitation_probability"][24 + 12] = None
        remaining = self.request(windows, "next_two_hours").json()["suggestions"]
        self.assertEqual([item["facts"]["time"] for item in remaining], ["09:00"])
        self.assertEqual(self.request([window()], "next_two_hours").json()["status"], "weather_unavailable")

    def test_overlapping_windows_exclude_end_and_nearby_alternates(self):
        result = self.request([
            window(start="09:00", end="09:45"), window(start="09:15", end="10:00"),
        ]).json()["suggestions"]
        self.assertEqual([item["facts"]["time"] for item in result], ["09:00"])
        self.model.assert_not_called()
        last = self.request([window(start="11:45", end="12:00")]).json()["suggestions"]
        self.assertEqual([item["facts"]["time"] for item in last], ["11:45"])

    def test_suggestions_include_opening_and_last_start(self):
        response = self.request([
            window(start="08:00", end="08:15"), window(start="19:00", end="19:15"),
        ])
        self.assertEqual(response.status_code, 200)
        self.assertCountEqual([card["facts"]["time"] for card in response.json()["suggestions"]],
                              ["08:00", "19:00"])

    def test_suggestion_ranges_cannot_extend_outside_business_hours(self):
        for outside in (window(start="07:45"), window(start="19:15", end="19:30"),
                        window(end="24:00")):
            with self.subTest(window=outside):
                self.assertEqual(self.request([outside]).status_code, 400)
        self.snapshot.assert_not_called()

    def test_past_starts_are_skipped(self):
        result = self.request([window(FRIDAY, "08:00", "08:30")]).json()["suggestions"]
        self.assertEqual([item["facts"]["time"] for item in result], ["08:15"])

    def test_candidate_ranking_skips_nonexistent_starts(self):
        day = date(2027, 3, 14)
        self.snapshot.return_value = forecast_payload(start=day)
        service = Service.objects.get(slug="exterior-wash")
        result = get_candidates(service, [window(day, "02:00", "03:15")], "",
                                at_central(2027, 3, 13, 8, 0))
        self.assertEqual([item.facts.time.isoformat(timespec="minutes") for item in result], ["03:00"])

    def test_two_hour_comparison_omits_ambiguous_transition_intervals(self):
        service = Service.objects.get(slug="exterior-wash")
        for transition in ("2026-11-01", "2027-03-14"):
            with self.subTest(transition=transition):
                day = date.fromisoformat(transition)
                self.snapshot.return_value = forecast_payload(start=day)
                result = get_candidates(service, [window(day, "00:15", "00:30")], "next_two_hours",
                                        at_central(day.year, day.month, day.day, 0, 0))
                self.assertEqual(result, [])

    def test_inputs_and_customer_post_access(self):
        self.assertEqual(self.client.get(URL).status_code, 405)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.customer)
        self.assertEqual(csrf_client.post(URL).status_code, 403)
        for windows in ([], [window()] * 3, [window("2026-11-27")],
                        [window(start="09:17")], [window(start="09:15:01")],
                        [window(end="09:15")], [{}]):
            self.assertEqual(self.request(windows).status_code, 400)
        self.assertEqual(self.request([window()], "invalid").status_code, 400)
        self.client.force_login(self.staff)
        self.assertEqual(self.request([window()]).status_code, 403)
        self.client.logout()
        self.assertEqual(self.request([window()]).status_code, 401)
        self.snapshot.assert_not_called()

    def test_model_reply_and_quota_failures_leave_standard_suggestions(self):
        windows = [window(FRIDAY), window()]
        self.model.side_effect = None
        self.model.return_value = {"comparison": "The second time is guaranteed to stay dry."}
        self.assertEqual(self.request(windows).json()["source"], "fallback")
        self.model.side_effect = lambda _facts, sentences: {"comparison": sentences[0]}
        response = self.request(windows).json()
        self.assertEqual(response["source"], "ai")
        self.assertIn("lower", response["comparison"])
        self.model.reset_mock()
        with patch("guidance.views.reserve_explanation", return_value=30):
            self.assertEqual(self.request(windows).json()["source"], "fallback")
        with patch("guidance.views.reserve_explanation", side_effect=RateLimitUnavailable):
            self.assertEqual(self.request(windows).json()["source"], "fallback")
        self.model.assert_not_called()
        self.snapshot.side_effect = WeatherUnavailable
        self.assertEqual(self.request(windows).json()["status"], "weather_unavailable")
        self.model.assert_not_called()
