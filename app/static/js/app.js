/* SkyConnect — small progressive enhancements. Everything works without JS. */
(function () {
  "use strict";
  
  // Clock (24h, local)
  function tick() {
    var d = new Date();
    var t = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
    document.querySelectorAll("[data-clock]").forEach(function (el) { el.textContent = t; });
  }
  tick();
  setInterval(tick, 10000);

  // Timeline positions (set via JS so the CSP can forbid inline styles)
  document.querySelectorAll("[data-timeline] [data-l]").forEach(function (el) {
    var l = parseFloat(el.dataset.l);
    el.style.left = l + "%";
    if (el.dataset.r !== undefined) {
      el.style.width = Math.max(0, parseFloat(el.dataset.r) - l) + "%";
    }
  });
  // The band and now-line sit over the track column only.
  var tl = document.querySelector("[data-timeline]");
  if (tl) {
    var nameCol = tl.querySelector(".tl-axis-name");
    var place = function () {
      var off = nameCol.getBoundingClientRect().width;
      var track = tl.getBoundingClientRect().width - off;
      tl.querySelectorAll(":scope > .tl-band, :scope > .tl-now").forEach(function (el) {
        var l = parseFloat(el.dataset.l);
        el.style.left = (off + track * l / 100) + "px";
        if (el.dataset.r !== undefined) el.style.width = (track * (parseFloat(el.dataset.r) - l) / 100) + "px";
      });
    };
    place();
    window.addEventListener("resize", place);
  }

  // Demo account fill on the sign-in page
  document.querySelectorAll(".fill").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var email = document.getElementById("email");
      var pw = document.getElementById("password");
      email.value = btn.dataset.email;
      pw.value = btn.dataset.pw;
      pw.focus();
    });
  });

  // Rebooking confirm bar text
  var form = document.querySelector("[data-rebook]");
  if (form) {
    if (!CSS.supports("selector(:has(a))")) document.documentElement.classList.add("no-has");
    var summary = form.querySelector("[data-confirm-summary]");
    form.addEventListener("change", function (e) {
      if (e.target.name === "flight_id") summary.textContent = e.target.dataset.summary;
    });
    form.addEventListener("submit", function (e) {
      if (!form.querySelector("input[name=flight_id]:checked")) {
        e.preventDefault();
        summary.textContent = "Choose a flight first";
        return;
      }
      var b = form.querySelector("button[type=submit]");
      if (b.dataset.busy) { e.preventDefault(); return; }   // stop a double submit
      b.dataset.busy = "1";
      b.textContent = "Confirming…"; b.classList.add("is-busy");
    });
  }

  // Esc closes the flight sheet
  var sheet = document.querySelector("[data-sheet]");
  if (sheet) {
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") window.location.href = sheet.querySelector(".sheet-close").href;
    });
  }
})();
