(() => {
  "use strict";

  // ---------------------------------------------------------------------
  // Location autocomplete
  // ---------------------------------------------------------------------
  const form = document.getElementById("location-form");
  if (form) {
    const input = document.getElementById("location-input");
    const box = document.getElementById("suggestions");
    const note = document.getElementById("selected-note");
    const hidden = {
      display_name: document.getElementById("field-display"),
      city: document.getElementById("field-city"),
      state: document.getElementById("field-state"),
      country: document.getElementById("field-country"),
      lat: document.getElementById("field-lat"),
      lon: document.getElementById("field-lon"),
    };

    let timer = null;
    let controller = null;

    const hide = () => {
      box.hidden = true;
      box.innerHTML = "";
    };

    const choose = (item) => {
      input.value = item.display_name || "";
      Object.entries(hidden).forEach(([key, field]) => {
        if (field) field.value = item[key] || "";
      });
      if (note) {
        note.textContent = "Selected: " + (item.display_name || "");
      }
      hide();
    };

    const render = (items) => {
      box.innerHTML = "";
      if (!items.length) {
        hide();
        return;
      }
      items.forEach((item) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "suggestion";

        const strong = document.createElement("strong");
        strong.textContent = item.city
          ? `${item.city}${item.state ? ", " + item.state : ""}`
          : item.display_name;
        const span = document.createElement("span");
        span.textContent = item.display_name;

        button.append(strong, span);
        button.addEventListener("click", () => choose(item));
        box.appendChild(button);
      });
      box.hidden = false;
    };

    input.addEventListener("input", () => {
      // Typing invalidates any previously selected place; the server will
      // geocode the typed text if no suggestion is clicked.
      const original = input.dataset.original || "";
      if (input.value !== original) {
        Object.values(hidden).forEach((field) => {
          if (field) field.value = "";
        });
      }

      clearTimeout(timer);
      if (controller) controller.abort();
      const query = input.value.trim();
      if (query.length < 3) {
        hide();
        return;
      }
      timer = setTimeout(async () => {
        controller = new AbortController();
        try {
          const response = await fetch(
            "/api/locations?q=" + encodeURIComponent(query),
            { signal: controller.signal }
          );
          if (!response.ok) return;
          render(await response.json());
        } catch (error) {
          if (error.name !== "AbortError") hide();
        }
      }, 450);
    });

    document.addEventListener("click", (event) => {
      if (event.target !== input && !box.contains(event.target)) hide();
    });

    input.addEventListener("keydown", (event) => {
      if (event.key === "Escape") hide();
    });
  }

  // ---------------------------------------------------------------------
  // Refresh polling: reload the page when a background refresh finishes
  // ---------------------------------------------------------------------
  const poll = document.querySelector("[data-refresh-poll]");
  if (poll) {
    let attempts = 0;
    const tick = async () => {
      attempts += 1;
      if (attempts > 60) {
        poll.textContent = "This is taking longer than expected. Reload the page to check again.";
        return;
      }
      try {
        const response = await fetch("/api/status", { cache: "no-store" });
        if (response.ok) {
          const state = await response.json();
          if (!state.running) {
            window.location.reload();
            return;
          }
        }
      } catch (error) {
        // Network hiccup; keep trying.
      }
      setTimeout(tick, 2500);
    };
    setTimeout(tick, 1800);
  }
})();
