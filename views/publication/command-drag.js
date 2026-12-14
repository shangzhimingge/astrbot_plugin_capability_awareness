// One active gesture. Keep the form intact until drop so inputs, focus and
// pointer capture survive scrolling through long command lists.
let active = null;

export function cancelCommandDrag() {
  active?.abort();
}

export function startCommandDrag(event, list, siblings, from, name, move) {
  if (event.button !== 0 || !event.isPrimary || active || siblings.length < 2) return;
  event.preventDefault();
  const grip = event.currentTarget;
  const pointer = event.pointerId;
  const gesture = new AbortController();
  const {signal} = gesture;
  active = gesture;
  grip.setPointerCapture(pointer);

  const byId = new Map(Array.from(list.querySelectorAll("[data-sort-id]"), el => [el.dataset.sortId, el]));
  const cards = siblings.map(item => byId.get(item.id ?? item.source));
  const last = siblings.at(-1);
  const tail = byId.get(last.aliases?.at(-1)?.id ?? last.id ?? last.source);
  const badge = document.createElement("div");
  badge.className = "command-drag-badge";
  const startY = event.clientY;
  let y = startY, frame = 0, to = from, marker, centers;
  let inside = false;

  function clearMarker() {
    marker?.classList.remove("insert-before", "insert-after");
    marker = null;
  }

  function update(scroll = false) {
    frame = 0;
    if (!inside) return;
    const rect = list.getBoundingClientRect();
    const top = Math.max(0, rect.top);
    const bottom = Math.min(window.innerHeight, rect.bottom);
    const edge = Math.min(56, (bottom - top) / 4);
    const distance = y < top + edge ? y - top - edge : Math.max(0, y - bottom + edge);
    const oldScroll = list.scrollTop;
    // Stop scrolling at the ends of this sibling group, not at another plugin field.
    const canScroll = distance < 0 ? cards[0].getBoundingClientRect().top < top
                                   : tail.getBoundingClientRect().bottom > bottom;
    if (distance && canScroll) {
      if (scroll) list.scrollTop += Math.sign(distance) * Math.min(20, Math.ceil(Math.abs(distance) / 3));
      if (!scroll || oldScroll !== list.scrollTop) frame = requestAnimationFrame(() => update(true));
    }
    const offset = y - rect.top + list.scrollTop;
    let slot = centers.findIndex(center => offset < center);
    if (slot < 0) slot = cards.length;
    to = slot > from ? slot - 1 : slot;
    clearMarker();
    if (to !== from) {
      marker = cards[slot] || tail;
      marker.classList.add(cards[slot] ? "insert-before" : "insert-after");
    }
    badge.textContent = (to + 1) + " / " + cards.length + " · " + name;
    badge.style.top = Math.max(top, Math.min(y - 40, bottom - 36)) + "px";
  }

  function point(e) {
    if (e.pointerId !== pointer) return;
    y = e.clientY;
    const rect = list.getBoundingClientRect();
    if (!centers) {
      if (Math.abs(y - startY) < 5) return;
      centers = cards.map(card => {
        const box = card.getBoundingClientRect();
        return box.top + box.height / 2 - rect.top + list.scrollTop;
      });
      cards[from].classList.add("drag-source");
      badge.style.left = rect.left + 8 + "px";
      badge.style.maxWidth = rect.width - 16 + "px";
      document.body.append(badge);
    }
    inside = e.clientX >= rect.left && e.clientX <= rect.right && y >= rect.top - 20 && y <= rect.bottom + 20;
    badge.hidden = !inside;
    if (!inside) clearMarker();
    if (!frame) update();
  }

  signal.addEventListener("abort", () => {
    active = null;
    cancelAnimationFrame(frame);
    clearMarker();
    cards[from].classList.remove("drag-source");
    badge.remove();
    if (grip.hasPointerCapture(pointer)) grip.releasePointerCapture(pointer);
  });
  grip.addEventListener("pointermove", point, {signal});
  grip.addEventListener("pointerup", e => {
    if (e.pointerId !== pointer) return;
    cancelAnimationFrame(frame);
    frame = 0;
    point(e);
    gesture.abort();
    if (inside && to !== from) move(to);
  }, {signal});
  for (const type of ["pointercancel", "lostpointercapture"]) {
    grip.addEventListener(type, e => {
      if (e.pointerId === pointer) gesture.abort();
    }, {signal});
  }
  window.addEventListener("blur", cancelCommandDrag, {signal});
  window.addEventListener("keydown", e => {
    if (e.key === "Escape") gesture.abort();
  }, {signal});
}
