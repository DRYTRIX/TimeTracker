/**
 * Shared HTML escaping for untrusted strings interpolated into markup.
 */
(function (global) {
    function escapeHtml(value) {
        return String(value == null ? '' : value)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    global.escapeHtml = escapeHtml;
})(typeof window !== 'undefined' ? window : this);
