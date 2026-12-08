/* Availability controls and results for the booking-page suggestion panel. */
(function () {
  "use strict";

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
    const datePicker = document.getElementById("suggestion-date");
    const presetControls = document.getElementById("suggestion-windows");
    const custom = document.getElementById("suggestion-custom");
    const rangeControls = document.getElementById("suggestion-ranges");
    const addRange = document.getElementById("add-suggestion-range");
    const preference = document.getElementById("suggestion-preference");
    const preferenceSummary = document.getElementById("suggestion-preference-summary");
    const suggest = document.getElementById("suggest-time");
    const status = document.getElementById("suggestion-status");
    const results = document.getElementById("suggestion-results");
    const { firstStart, lastStart, windowEnd } = fields.time.dataset;
    const presets = [
      { kind: "morning", label: `Morning · ${G.formatTime(firstStart)}–noon`,
        start: firstStart, end: "12:00", last: "11:45" },
      { kind: "afternoon", label: `Afternoon · 1:00 PM–${G.formatTime(lastStart)}`,
        start: "13:00", end: windowEnd, last: lastStart },
    ];
    const startOptions = Array.from(fields.time.options).filter(option => (
      option.value >= firstStart && option.value <= lastStart && /^\d\d:(00|15|30|45)$/.test(option.value)
    ));
    // Show the latest selectable start while sending the exclusive interval end.
    const endOptions = startOptions.map((option, index) => (
      new Option(option.text, startOptions[index + 1]?.value ?? windowEnd)
    ));

    const windows = [null];
    let active = 0;
    let today;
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
      const latest = endOptions.find(option => option.value === window.end);
      return `${G.formatTime(window.start)}–${latest.text}`;
    }

    function choose(window) {
      windows[active] = window;
      invalidate();
      renderWindows();
    }

    const presetButtons = presets.map(preset => button(preset.label, () => {
      choose({ date: datePicker.value, start: preset.start, end: preset.end, kind: preset.kind });
    }));
    const customButton = button("Custom", () => {
      if (windows[active]?.kind === "custom") return;
      choose({ date: datePicker.value, start: "", end: "", kind: "custom" });
      custom.querySelector("select").focus();
    });
    presetControls.append(...presetButtons, customButton);

    function customEditor(window) {
      const editor = element("div", null, "suggestion-range");
      for (const [field, name] of [["start", "Earliest start"], ["end", "Latest start"]]) {
        const label = element("label", name);
        const select = element("select");
        select.add(new Option("Choose a time", ""));
        for (const option of field === "start" ? startOptions : endOptions) {
          select.add(option.cloneNode(true));
        }
        select.value = window[field];
        select.addEventListener("change", () => {
          window[field] = select.value;
          invalidate();
          renderRangeControls();
          if (window.start && window.end && !valid(window)) {
            status.textContent = "Choose a latest start at or after the earliest start.";
          }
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
          datePicker.value = window?.date ?? datePicker.value;
          renderWindows();
          rangeControls.children[index].focus();
        });
        editRange.setAttribute("aria-pressed", String(active === index));
        rangeControls.append(editRange);
      });
      rangeControls.append(button("Remove second range", () => {
        windows.pop();
        active = 0;
        datePicker.value = windows[0]?.date ?? datePicker.value;
        invalidate();
        renderWindows();
        addRange.focus();
      }));
    }

    function renderWindows() {
      renderRangeControls();
      const window = windows[active];
      const isCustom = window?.kind === "custom";
      presetButtons.forEach((item, index) => {
        item.setAttribute("aria-pressed", String(window?.kind === presets[index].kind));
      });
      customButton.setAttribute("aria-pressed", String(isCustom));
      custom.replaceChildren(...(isCustom ? [customEditor(window)] : []));
      updatePresetAvailability(centralNow());
      updateButtons();
    }

    function updatePresetAvailability(now) {
      presetButtons.forEach((item, index) => {
        item.disabled = datePicker.value === now.date && now.time >= presets[index].last;
      });
    }

    function refreshClock() {
      const now = centralNow();
      if (today !== now.date) {
        const selectedDate = datePicker.value || fields.date.value;
        today = now.date;
        const dates = Array.from({ length: 7 }, (_, offset) => {
          const date = new Date(`${today}T00:00:00Z`);
          date.setUTCDate(date.getUTCDate() + offset);
          return date.toISOString().slice(0, 10);
        });
        datePicker.replaceChildren(...dates.map(date => new Option(G.formatDate(date), date)));
        datePicker.value = dates.includes(selectedDate) ? selectedDate : today;
        windows.forEach((window, index) => {
          if (window && window.date < today) {
            windows[index] = null;
            invalidate();
          }
        });
        renderWindows();
      }
      updatePresetAvailability(now);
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
      const dot = element("span", null, "weather-panel__dot");
      dot.setAttribute("aria-hidden", "true");
      status.replaceChildren(dot, "Comparing available times… AI can take 5–15 seconds or longer.");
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
      invalidate();
    }

    datePicker.addEventListener("change", () => {
      windows[active] = null;
      invalidate();
      renderWindows();
    });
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
