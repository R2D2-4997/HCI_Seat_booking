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

  if (layout && layout.rows > 0 && layout.seatElements) {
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
  let imageBase64 = null;
  try {
    imageBase64 = await captureFullSeatmap(targetElem);
  } catch (e) {
    console.warn("TactileSeat: full capture failed", e);
  }
  restoreOverlays(hiddenOverlays);

  if (!imageBase64) {
    speak(t.errCapture);
    return { status: "ERROR" };
  }

  try {
    const data = await processSeatmap({ image_base64: imageBase64 });
    activateSession(data.matrix, data.seats_metadata || data.seats, data.rows, data.cols);
  } catch (e) {
    speak(t.errBackend);
  }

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