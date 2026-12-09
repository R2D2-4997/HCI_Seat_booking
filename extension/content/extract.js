// ============================================================
// Extraction des sièges depuis la page web
// Responsable : Personne 1
// ============================================================

// 3. MASQUAGE TEMPORAIRE POPUPS
function hideOverlaysTemporarily() {
  const hiddenElements = [];
  const candidates = querySelectorAllDeep("div, section, aside, iframe, header");

  candidates.forEach(el => {
    const style = window.getComputedStyle(el);
    const className = (el.className || "").toString().toLowerCase();

    if (
      (style.position === "fixed" || style.position === "sticky") &&
      !el.id.includes("tactile-seat") &&
      (parseInt(style.zIndex, 10) > 100 || className.includes("cookie") || className.includes("modal") || className.includes("popup"))
    ) {
      const originalDisplay = el.style.display;
      el.style.display = "none";
      hiddenElements.push({ element: el, originalDisplay });
    }
  });

  return hiddenElements;
}

function restoreOverlays(hiddenElements) {
  hiddenElements.forEach(item => {
    item.element.style.display = item.originalDisplay;
  });
}

// 5. EXTRACTION DYNAMIQUE DOM
function analyzeSeatmapDOM() {
  // label: seats built as <label for="seatid-1A"> + hidden <input id="seatid-1A">
  // (Transavia). The label is the visible, clickable seat; the input holds its state.
  const candidates = querySelectorAllDeep("button, label, [aria-label], [data-seat], [data-test-id], g, rect, div, span, path, text");
  const detectedSeats = [];
  // \b on both sides: "7 December" or "32kg" must not be read as seats 7D / 32K
  // (that created fake rows up to 32 on the Dot Pad).
  const seatRegex = /\b(?:seat|siège|rangée|row|좌석)?\s*(\d{1,2})\s*([A-K])\b/i;

  candidates.forEach(el => {
    const rect = el.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0 || rect.width > 200 || rect.height > 200) return;

    const aria = el.getAttribute("aria-label") || "";
    const id = el.id || "";
    const dataSeat = el.getAttribute("data-seat") || el.getAttribute("data-test-id") || "";
    const title = el.getAttribute("title") || "";
    const text = el.textContent ? el.textContent.trim() : "";
    // Form control linked to a label (often visually hidden, so not a
    // candidate itself): its id names the seat, its state gives the status.
    const isLabel = el.tagName === "LABEL";
    const control = isLabel ? (el.control || document.getElementById(el.htmlFor)) : null;
    // The label's "for" names the seat even when the site created no input
    // for it (Transavia: seats that can never be booked, rows 30-31).
    const controlId = isLabel ? el.htmlFor || "" : "";
    // A seat label pointing to no input cannot be booked.
    const noControl = isLabel && el.htmlFor && !control;
    const controlClass = control ? (control.className || "").toString() : "";
    const classStr = `${el.className || ""} ${controlClass}`.toLowerCase();

    // Separators around ids like "seatid-1A" so that \b finds the seat number.
    const fullStr = `${aria} ${id} ${controlId} ${dataSeat} ${title} ${text}`.replace(/[-_]/g, " ");
    const match = fullStr.match(seatRegex);

    if (match) {
      const rowNum = parseInt(match[1], 10);
      const letter = match[2].toUpperCase();
      const seatId = `${rowNum}${letter}`;

      let status = "available";
      const lower = fullStr.toLowerCase();

      if (
        el.hasAttribute("disabled") ||
        el.getAttribute("aria-disabled") === "true" ||
        (control && (control.disabled || control.getAttribute("aria-disabled") === "true")) ||
        noControl ||
        lower.includes("occupied") || lower.includes("occupé") || lower.includes("선택불가") ||
        lower.includes("unavailable") || lower.includes("indisponible") ||
        classStr.includes("disabled") || classStr.includes("occupied")
      ) {
        status = "occupied";
      }

      const priceAttr = el.getAttribute("data-price") || "";
      const priceSource = `${priceAttr} ${aria} ${title} ${text}`;
      const priceMatch = priceSource.match(/(?:KRW|USD|EUR|GBP|CHF|\$|€|£|₩)\s*[\d,.]+|[\d,.]+\s*(?:KRW|USD|EUR|GBP|CHF|\$|€|£|₩)/i);
      const extractedPrice = priceMatch ? priceMatch[0].trim() : "";

      if (!detectedSeats.some(s => s.id === seatId)) {
        detectedSeats.push({
          id: seatId,
          row: rowNum,
          letter: letter,
          status: status,
          price: extractedPrice,
          element: el,
          rect: rect
        });
      }
    }
  });

  const canvas = querySelectorAllDeep("canvas")[0];
  if (canvas) {
    liveSession.canvasElem = canvas;
  }

  return detectedSeats;
}

function findSeatmapElement() {
  const svgs = querySelectorAllDeep("svg, canvas, div[class*='seat'], div[class*='cabin']");
  let best = null;
  let maxA = 0;
  svgs.forEach(el => {
    const r = el.getBoundingClientRect();
    const a = r.width * r.height;
    if (a > maxA && r.height > 100) { maxA = a; best = el; }
  });
  return best || document.body;
}
