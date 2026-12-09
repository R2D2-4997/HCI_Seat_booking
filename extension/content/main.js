// ============================================================
// Chef d'orchestre : extraction -> backend -> session
// Responsable : COMMUN — modifier en se concertant
// ============================================================

// 9. DÉCLENCHEMENT DYNAMIQUE AVEC HYBRIDE DOM + IA VISION FALLBACK
// forceImage (test, Alt+Shift+S): skip the DOM and analyse a screenshot.
async function startAutoCapture(forceImage = false) {
  const t = I18N[currentLang];
  speak(t.analyzing);

  const rawSeats = forceImage ? [] : analyzeSeatmapDOM();
  const layout = buildDynamicLayout(rawSeats);

  // A few stray matches in the page text are not a seat map: in that case
  // the screenshot analysis is used instead of a tiny fake map.
  const looksLikeSeatmap = layout && rawSeats.length >= 6 && layout.rows >= 2 && layout.cols >= 2;

  if (looksLikeSeatmap && layout.seatElements) {
    liveSession.seatElements = layout.seatElements;

    try {
      const data = await processSeatmap({
        dynamic_layout: {
          rows: layout.rows,
          cols: layout.cols,
          matrix: layout.matrix,
          seatsMetadata: layout.seatsMetadata
        }
      });
      activateSession(data.matrix, data.seats_metadata || data.seats, data.rows, data.cols);
    } catch (err) {
      activateSession(layout.matrix, layout.seatsMetadata, layout.rows, layout.cols);
    }
    return { status: "SUCCESS" };
  }

  const targetElem = findSeatmapElement();
  const hiddenOverlays = hideOverlaysTemporarily();

  // Whole seat map, scrolled and stitched when it is taller than the screen.
  let capture = null;
  try {
    capture = await captureFullSeatmap(targetElem);
  } catch (e) {
    console.warn("TactileSeat: full capture failed", e);
  }
  restoreOverlays(hiddenOverlays);

  if (!capture) {
    speak(t.errCapture);
    return { status: "ERROR" };
  }

  let data;
  try {
    data = await processSeatmap({ image_base64: capture.dataUrl });
  } catch (e) {
    // No answer at all: the Python server is not running.
    speak(t.errBackend);
    return { status: "ERROR" };
  }

  if (!data || !Array.isArray(data.matrix) || data.matrix.length === 0) {
    // The server answered, but could not read a seat map in the screenshot.
    speak(t.errAnalysis);
    return { status: "ERROR" };
  }

  // Seats located in the screenshot can be clicked on the website, even
  // when they are not DOM elements (canvas or image seat maps).
  const seats = data.seats_metadata || data.seats || {};
  liveSession.seatElements = {};
  Object.entries(seats).forEach(([key, info]) => {
    if (info && Array.isArray(info.box)) {
      liveSession.seatElements[key] = makeSeatTarget(info.box, capture.geometry);
    }
  });

  activateSession(data.matrix, seats, data.rows, data.cols);
  return { status: "STARTED" };
}

function activateSession(matrix, seats, rows, cols) {
  const t = I18N[currentLang];
  liveSession.matrix = matrix;
  liveSession.seats = seats;
  liveSession.maxRows = rows;
  liveSession.maxCols = cols;
  liveSession.cursor = { r: 0, c: 0 };
  liveSession.active = true;

  window.focus();
  renderCurrentPosition();
  speak(t.ready);
}

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  // La page Dot Pad vient de se connecter : on lui renvoie l'état courant.
  if (request.action === "DOTPAD_REQUEST_FRAME") {
    updateDotPadDisplay();
    sendResponse({ status: "OK" });
    return true;
  }

  // Boutons physiques du Dot Pad (section précédente / suivante).
  if (request.action === "DOTPAD_KEY") {
    moveBySection(request.direction, request.sectionRows);
    sendResponse({ status: "OK" });
    return true;
  }

  if (request.action === "CAPTURE_MAP") {
    startAutoCapture().then(res => sendResponse(res));
    return true;
  }

  if (request.action === "START_LIVE_SESSION") {
    activateSession(
      request.data.matrix,
      request.data.seats_metadata || request.data.seats,
      request.data.rows,
      request.data.cols
    );
    sendResponse({ status: "LIVE_STARTED" });
    return true;
  }

  return true;
});