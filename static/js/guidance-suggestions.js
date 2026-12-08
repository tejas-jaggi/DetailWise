/* Availability controls and results for the booking-page suggestion panel. */
(function () {
  "use strict";

  const presets = [
    { kind: "morning", label: "Morning · 9 AM–noon", start: "09:00", end: "12:00", last: "11:45" },
    { kind: "afternoon", label: "Afternoon · 1–5 PM", start: "13:00", end: "17:00", last: "16:45" },
  ];
  const centralClock = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Chicago", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });

  function element(tag, text, className) {
    const item = document.createElement(tag);
    if (text) item.textContent = text;
    if (className) item.className = className;
    return item;
  }

  function button(text, action, style = "ghost") {
    const item = element("button", text, `btn btn--${style}`);
    item.type = "button";
    item.addEventListener("click", action);
    return item;
  }

  function centralNow() {
    const parts = Object.fromEntries(centralClock.formatToParts(new Date()).map(part => [part.type, part.value]));
    return { date: `${parts.year}-${parts.month}-${parts.day}`, time: `${parts.hour}:${parts.minute}` };
  }

  window.DetailWiseSuggestions = function (fields, applyCandidate) {
    const G = window.DetailWiseGuidance;
    const panel = document.getElementById("time-suggestions");
    const days = document.getElementById("suggestion-days");
    const rangeControls = document.getElementById("suggestion-ranges");
    const addRange = document.getElementById("add-suggestion-range");
    const preference = document.getElementById("suggestion-preference");
    const preferenceSummary = document.getElementById("suggestion-preference-summary");
    const suggest = document.getElementById("suggest-time");
    const status = document.getElementById("suggestion-status");
    const results = document.getElementById("suggestion-results");
    const quarterHours = Array.from(fields.time.options).filter(option => /^\d\d:(00|15|30|45)$/.test(option.value));

    const windows = [null];
    let active = 0;
    let today;
    let rows = [];
    let pending = null;
    let bookingKey = selectionKey();

    function selectionKey() {
      return JSON.stringify([fields.service.value, fields.date.value, fields.time.value]);
    }

    function valid(window) {
      return Boolean(window && window.start && window.end && window.start < window.end);
    }

    function updateButtons() {
      addRange.hidden = windows.length === 2;
      addRange.disabled = !valid(windows[0]);
      suggest.disabled = Boolean(pending) || !fields.service.value || !windows.every(valid);
    }

    function invalidate() {
      if (pending) pending.abort();
      pending = null;
      results.replaceChildren();
      status.textContent = "";
      updateButtons();
    }

    function timeRange(window) {
      const end = window.end === "24:00" ? "Midnight" : G.formatTime(window.end);
      return `${G.formatTime(window.start)}–${end}`;
    }

    function choose(window) {
      windows[active] = window;
      invalidate();
      renderWindows();
    }

    function buildDay(date) {
      const row = element("div", null, "suggestion-day");
      const actions = element("div", null, "suggestion-actions");
      const custom = element("div");
      row.setAttribute("role", "group");
      row.setAttribute("aria-label", G.formatDate(date));
      const buttons = presets.map(preset => button(preset.label, () => {
        choose({ date, start: preset.start, end: preset.end, kind: preset.kind });
      }));
      const customButton = button("Custom", () => {
        const selected = windows[active];
        if (selected?.date === date && selected.kind === "custom") return;
        choose({ date, start: "", end: "", kind: "custom" });
        custom.querySelector("select").focus();
      });
      actions.append(...buttons, customButton);
      row.append(element("p", G.formatDate(date), "suggestion-day__date"), actions, custom);
      return { date, row, buttons, customButton, custom };
    }

    function customEditor(window) {
      const editor = element("div", null, "suggestion-range");
      for (const [field, name] of [["start", "Earliest start"], ["end", "End (exclusive)"]]) {
        const label = element("label", name);
        const select = element("select");
        select.add(new Option("Choose a time", ""));
        for (const option of quarterHours) {
          if (field !== "end" || option.value !== "00:00") select.add(option.cloneNode(true));
        }
        if (field === "end") select.add(new Option("Midnight", "24:00"));
        select.value = window[field];
        select.addEventListener("change", () => {
          window[field] = select.value;
          invalidate();
          renderRangeControls();
          if (window.start && window.end && !valid(window)) status.textContent = "Choose an end after the start.";
        });
        label.append(select);
        editor.append(label);
      }
      return editor;
    }

    function renderRangeControls() {
      rangeControls.replaceChildren();
      if (windows.length < 2) return;
      windows.forEach((window, index) => {
        const summary = valid(window) ? ` · ${G.formatDate(window.date)} · ${timeRange(window)}` : "";
        const editRange = button(`Range ${index + 1}${summary}`, () => {
          active = index;
          renderWindows();
          rangeControls.children[index].focus();
        });
        editRange.setAttribute("aria-pressed", String(active === index));
        rangeControls.append(editRange);
      });
      rangeControls.append(button("Remove second range", () => {
        windows.pop();
        active = 0;
        invalidate();
        renderWindows();
        addRange.focus();
      }));
    }

    function renderWindows() {
      renderRangeControls();
      const window = windows[active];
      for (const row of rows) {
        const selected = window?.date === row.date ? window.kind : "";
        row.buttons.forEach((item, index) => {
          item.setAttribute("aria-pressed", String(selected === presets[index].kind));
        });
        row.customButton.setAttribute("aria-pressed", String(selected === "custom"));
        row.custom.replaceChildren(...(selected === "custom" ? [customEditor(window)] : []));
      }
      updateButtons();
    }

    function highlightBookingDate() {
      rows.forEach(row => row.row.toggleAttribute("data-booking-date", row.date === fields.date.value));
    }

    function refreshClock() {
      const now = centralNow();
      if (today !== now.date) {
        today = now.date;
        rows = Array.from({ length: 7 }, (_, offset) => {
          const date = new Date(`${today}T00:00:00Z`);
          date.setUTCDate(date.getUTCDate() + offset);
          return buildDay(date.toISOString().slice(0, 10));
        });
        days.replaceChildren(...rows.map(row => row.row));
        highlightBookingDate();
        windows.forEach((window, index) => {
          if (window && window.date < today) {
            windows[index] = null;
            invalidate();
          }
        });
        renderWindows();
      }
      rows[0].buttons.forEach((item, index) => { item.disabled = now.time >= presets[index].last; });
      results.querySelectorAll("[data-starts-at]").forEach(updateExpiry);
    }

    function updateExpiry(action) {
      if (Date.parse(action.dataset.startsAt) > Date.now()) return;
      action.disabled = true;
      action.textContent = "Start time passed";
    }

    function renderCard(candidate) {
      const { facts, window } = candidate;
      const card = element("article", null, "forecast-card suggestion-card");
      const description = element("dl", null, "forecast-card__rows");
      const weather = [G.appointmentRainRow(facts)];
      if (candidate.two_hour_rain_chance_pct !== null) weather.push({
        label: "Highest hourly rain chance in the two hours after start",
        value: candidate.two_hour_rain_chance_pct + "%",
      });
      if (facts.appt_temp_f !== null) weather.push({ label: "Start-hour temperature", value: facts.appt_temp_f + "°F" });
      if (facts.appt_wind_mph !== null) weather.push({ label: "Start-hour wind", value: facts.appt_wind_mph + " mph" });
      for (const item of weather.filter(Boolean)) {
        const row = element("div", null, "forecast-card__row");
        row.append(element("dt", item.label), element("dd", item.value));
        description.append(row);
      }
      const apply = button("Use This Time", () => {
        updateExpiry(apply);
        if (apply.disabled) {
          status.textContent = "That start time has passed. Request new suggestions or choose a time manually.";
          return;
        }
        applyCandidate(candidate);
        bookingKey = selectionKey();
        highlightBookingDate();
        status.textContent = `${G.forecastHeading(facts)} applied to your booking.`;
      }, "primary");
      apply.dataset.startsAt = candidate.starts_at;
      updateExpiry(apply);
      card.append(
        element("h3", `Suggested start · ${G.formatTime(facts.time)}`, "forecast-card__title"),
        element("p", `${G.formatDate(facts.date)} · Your range ${timeRange(window)}`, "weather-panel__sub"),
        description,
        element("p", candidate.reason),
        apply,
      );
      return card;
    }

    async function compare() {
      if (suggest.disabled) return;
      const controller = new AbortController();
      pending = controller;
      results.replaceChildren();
      status.textContent = "Comparing your available starts…";
      updateButtons();
      const timer = setTimeout(() => controller.abort(), G.TIMING.explainAbortMs + G.TIMING.forecastAbortMs);
      try {
        const response = await fetch(panel.dataset.suggestUrl, {
          method: "POST",
          credentials: "same-origin",
          signal: controller.signal,
          headers: { Accept: "application/json", "X-CSRFToken": panel.dataset.csrfToken },
          body: new URLSearchParams({
            service: fields.service.value,
            preference: preference.value,
            windows: JSON.stringify(windows.map(({ date, start, end }) => ({ date, start, end }))),
          }),
        });
        const body = await response.json().catch(() => null);
        if (pending !== controller) return;
        if (response.status === 401) status.textContent = G.MESSAGES.authRequired;
        else if (response.status === 403) status.textContent = G.MESSAGES.sessionExpired;
        else if (body?.status === "invalid") status.textContent = G.firstError(body.errors);
        else if (body?.status === "weather_unavailable") status.textContent = body.message;
        else if (response.ok && body?.status === "available") {
          status.textContent = "Suggestions ready.";
          const source = body.source === "ai" ? "AI comparison" : "Standard suggestions";
          results.append(element("p", source, "suggestion-source"), ...body.suggestions.map(renderCard));
          if (body.comparison) results.append(element("p", body.comparison));
          results.append(element("p", "Suggestions are based on weather, not confirmed shop availability.", "weather-panel__note"));
        } else throw new Error("Unexpected suggestion response");
      } catch {
        if (pending === controller) status.textContent = "Suggestions are unavailable right now. You can still choose a time manually.";
      } finally {
        clearTimeout(timer);
        if (pending === controller) {
          pending = null;
          updateButtons();
        }
      }
    }

    function bookingChanged() {
      const key = selectionKey();
      if (bookingKey === key) return;
      bookingKey = key;
      highlightBookingDate();
      invalidate();
    }

    addRange.addEventListener("click", () => {
      windows.push(null);
      active = 1;
      invalidate();
      renderWindows();
      rangeControls.children[1].focus();
    });
    preference.addEventListener("change", () => {
      preferenceSummary.textContent = `Preference · ${preference.selectedOptions[0].textContent}`;
      invalidate();
    });
    Object.values(fields).forEach(field => {
      field.addEventListener("input", bookingChanged);
      field.addEventListener("change", bookingChanged);
    });
    suggest.addEventListener("click", compare);
    refreshClock();
    setInterval(refreshClock, 15000);
    panel.hidden = false;
  };
})();
