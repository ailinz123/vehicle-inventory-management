// Server-rendered forms work without JavaScript; focus the error summary on rejection.
const errorSummary = document.querySelector('.error-summary');
if (errorSummary) errorSummary.focus();

// Keep controls and focus stable while refreshing permission-scoped facet counts.
const inventoryForm = document.querySelector('#inventory-filters');
if (inventoryForm) {
  let pending, debounce, revision = 0;
  const feedback = document.querySelector('#facet-feedback');
  async function refreshFacets() {
    const current = ++revision;
    pending?.abort();
    pending = new AbortController();
    feedback.textContent = 'Updating filter options...';
    const params = new URLSearchParams(new FormData(inventoryForm));
    try {
      const response = await fetch(`${location.pathname}?${params}`, {signal: pending.signal});
      if (current !== revision) return;
      const parsed = new DOMParser().parseFromString(await response.text(), 'text/html');
      if (current !== revision) return;
      const next = parsed.querySelector('#inventory-filters');
      if (!next || !response.ok) {
        feedback.textContent = 'Check your filters and choose Apply filters to see details.';
        return;
      }
      inventoryForm.querySelectorAll('.error-summary, .field-error').forEach(node => node.remove());
      inventoryForm.querySelectorAll('[aria-invalid]').forEach(node => {
        node.removeAttribute('aria-invalid');
        node.removeAttribute('aria-describedby');
      });
      inventoryForm.querySelectorAll('select').forEach(select => {
        const fresh = next.querySelector(`#${select.id}`);
        select.replaceChildren(...Array.from(fresh.options).map(o => o.cloneNode(true)));
      });
      inventoryForm.querySelectorAll('input[name="option"]').forEach(input => {
        const fresh = Array.from(next.querySelectorAll('input[name="option"]')).find(e => e.value === input.value);
        if (fresh) {
          input.disabled = fresh.disabled;
          const label = input.closest('label');
          Array.from(label.childNodes).filter(n => n.nodeType === Node.TEXT_NODE).forEach(n => n.remove());
          label.append(document.createTextNode(fresh.closest('label').textContent));
        }
      });
      feedback.textContent = 'Options updated. Choose Apply filters to update results. Selected values can still be cleared.';
    } catch (error) {
      if (error.name !== 'AbortError') feedback.textContent = 'Filter update unavailable. Use Apply filters to retry.';
    }
  }
  inventoryForm.addEventListener('input', () => {
    ++revision;
    pending?.abort();
    clearTimeout(debounce);
    debounce = setTimeout(refreshFacets, 300);
  });
}

// Only real-time mode ticks locally; the backend remains authoritative.
const remaining = document.querySelector('#remaining-time');
if (remaining && remaining.dataset.running === 'true') {
  const initial = Number(remaining.dataset.seconds);
  const started = performance.now();
  const timer = setInterval(() => {
    const seconds = Math.max(0, initial - Math.floor((performance.now() - started) / 1000));
    remaining.textContent = `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;
    if (seconds === 0) { clearInterval(timer); window.location.reload(); }
  }, 1000);
}
