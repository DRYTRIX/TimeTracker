/**
 * Text helpers for display. Server data occasionally contains pre-escaped
 * HTML entities (e.g. "&amp;" stored literally), so display strings are
 * decoded once before rendering; anything written via innerHTML is escaped
 * afterwards to stay XSS-safe.
 */

const ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", '#39': "'", '#x27': "'", '#34': '"', nbsp: '\u00a0' };

/** Decode the entities that the server's escaping produces ("&amp;" → "&"), once. */
export function decodeEntities(text) {
  return String(text ?? '').replace(/&(amp|lt|gt|quot|apos|nbsp|#39|#x27|#34);/g, (_, name) => ENTITIES[name]);
}

/** Escape a string for safe insertion via innerHTML. */
export function escapeHtml(text) {
  const div = document.createElement('div');
  div.textContent = String(text ?? '');
  return div.innerHTML;
}

/** decode → escape, for innerHTML targets. */
export function displayHtml(text) {
  return escapeHtml(decodeEntities(text));
}
