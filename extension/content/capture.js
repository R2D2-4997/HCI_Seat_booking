// ============================================================
// Capture of the whole seat map, even when it is taller than the screen
// Responsable : Personne 2 (backend / vision)
// ============================================================

// Chrome only captures the visible part of the tab. The seat map is
// scrolled step by step, each step is captured, and the pieces are stitched
// into one tall image before being sent to the backend.

const CAPTURE_MAX_STEPS = 8;          // safety limit for very long pages
const CAPTURE_DELAY_MS = 600;         // Chrome allows about 2 captures per second

function waitMs(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

function takeScreenshot() {
  return new Promise(resolve => {
    chrome.runtime.sendMessage({ action: "TAKE_SCREENSHOT" }, response => {
      resolve(response && response.imageBase64 ? response.imageBase64 : null);
    });
  });
}

function loadImage(dataUrl) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = reject;
    img.src = dataUrl;
  });
}

// Nearest ancestor that scrolls vertically, or null for the page itself.
function findScrollContainer(element) {
  for (let el = element; el && el !== document.body && el !== document.documentElement; el = el.parentElement) {
    const style = window.getComputedStyle(el);
    if (/(auto|scroll)/.test(style.overflowY) && el.scrollHeight > el.clientHeight + 10) {
      return el;
    }
  }
  return null;
}

// Part of the scroll area that is not covered by fixed bars (header at the
// top, booking summary at the bottom): only this band is kept from each capture.
function visibleBand(view) {
  let top = view.top;
  let bottom = view.top + view.height;

  querySelectorAllDeep("body *").forEach(el => {
    const style = window.getComputedStyle(el);
    if (style.position !== "fixed" && style.position !== "sticky") return;
    if (style.display === "none" || style.visibility === "hidden") return;
    if (el.id && el.id.includes("tactile-seat")) return;

    const r = el.getBoundingClientRect();
    if (r.width < view.width * 0.5 || r.height === 0 || r.height > view.height * 0.4) return;
    if (r.bottom <= view.top || r.top >= view.top + view.height) return;

    if (r.top <= view.top + view.height * 0.3) top = Math.max(top, r.bottom);
    else if (r.bottom >= view.top + view.height * 0.7) bottom = Math.min(bottom, r.top);
  });

  return { top, bottom };
}

// Returns { dataUrl, geometry } covering the whole seat map, or null on failure.
// `geometry` converts a point of the image back to the page (see makeSeatTarget).
async function captureFullSeatmap(target) {
  const scroller = findScrollContainer(target);
  const getScroll = () => (scroller ? scroller.scrollTop : window.scrollY);
  const setScroll = y => (scroller ? (scroller.scrollTop = y) : window.scrollTo(0, y));
  const maxScroll = scroller
    ? scroller.scrollHeight - scroller.clientHeight
    : document.documentElement.scrollHeight - window.innerHeight;

  // Visible area of the scroll container, in viewport coordinates.
  const box = scroller ? scroller.getBoundingClientRect() : null;
  const view = box
    ? {
        left: Math.max(0, box.left),
        top: Math.max(0, box.top),
        width: Math.min(window.innerWidth, box.right) - Math.max(0, box.left),
        height: Math.min(window.innerHeight, box.bottom) - Math.max(0, box.top)
      }
    : { left: 0, top: 0, width: window.innerWidth, height: window.innerHeight };

  const band = visibleBand(view);
  const bandHeight = band.bottom - band.top;
  const originalScroll = getScroll();

  // Vertical extent of the seat map, in scroll coordinates.
  const rect = target.getBoundingClientRect();
  const mapTop = rect.top - band.top + originalScroll;
  const mapBottom = mapTop + rect.height;

  const clamp = y => Math.max(0, Math.min(maxScroll, Math.round(y)));
  const shots = [];
  let y = clamp(mapTop);

  for (let step = 0; step < CAPTURE_MAX_STEPS; step++) {
    setScroll(y);
    await waitMs(CAPTURE_DELAY_MS);

    const actual = getScroll();
    const dataUrl = await takeScreenshot();
    if (!dataUrl) break;
    shots.push({ dataUrl, scroll: actual });

    // Stop when the seat map bottom is visible or the page cannot scroll further.
    if (actual + bandHeight >= mapBottom || actual >= maxScroll) break;
    y = clamp(actual + bandHeight);
    if (y === actual) break;
  }

  setScroll(originalScroll);

  if (shots.length === 0) return null;

  // Stitch the bands at their exact scroll offsets (one band is simply cropped).
  const images = await Promise.all(shots.map(s => loadImage(s.dataUrl)));
  const ratio = images[0].width / window.innerWidth;   // device pixel ratio of the capture
  const first = shots[0].scroll;
  const last = shots[shots.length - 1].scroll;

  const canvas = document.createElement("canvas");
  canvas.width = Math.round(view.width * ratio);
  canvas.height = Math.round((last - first + bandHeight) * ratio);
  const ctx = canvas.getContext("2d");

  shots.forEach((shot, i) => {
    ctx.drawImage(
      images[i],
      view.left * ratio, band.top * ratio, view.width * ratio, bandHeight * ratio,
      0, (shot.scroll - first) * ratio, view.width * ratio, bandHeight * ratio
    );
  });

  const scrollerBox = scroller ? scroller.getBoundingClientRect() : null;

  return {
    dataUrl: canvas.toDataURL("image/png"),
    geometry: {
      scroller,
      first,                 // scroll position of the first band
      bandTop: band.top,     // viewport y of the band top, at capture time
      viewLeft: view.left,   // viewport x of the image left edge, at capture time
      ratio,                 // image pixels per CSS pixel
      scrollX: window.scrollX,
      scrollerLeft: scrollerBox ? scrollerBox.left : 0,
      scrollerTop: scrollerBox ? scrollerBox.top : 0
    }
  };
}

// A stand-in for a seat element, built from the seat rectangle the backend
// found in the screenshot ([x, y, w, h] in image pixels). It gives the
// seat's current position on screen, so the cursor overlay, the automatic
// scrolling and the click on the website work as with a real DOM element.
function makeSeatTarget(box, g) {
  const [x, y, w, h] = box;

  return {
    isVirtualSeat: true,

    getBoundingClientRect() {
      let dx = -(window.scrollX - g.scrollX);
      let dy = 0;
      if (g.scroller) {
        // The scroll container itself may have moved with the page.
        const now = g.scroller.getBoundingClientRect();
        dx = now.left - g.scrollerLeft;
        dy = now.top - g.scrollerTop;
      }
      const scroll = g.scroller ? g.scroller.scrollTop : window.scrollY;
      return new DOMRect(
        g.viewLeft + x / g.ratio + dx,
        g.bandTop + g.first + y / g.ratio - scroll + dy,
        w / g.ratio,
        h / g.ratio
      );
    },

    // Brings the seat to the middle of its scroll area.
    scrollIntoView() {
      const rect = this.getBoundingClientRect();
      const offset = rect.top + rect.height / 2 - window.innerHeight / 2;
      if (g.scroller) g.scroller.scrollTop += offset;
      else window.scrollBy(0, offset);
    }
  };
}
