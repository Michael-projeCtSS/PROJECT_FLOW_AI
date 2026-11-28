/* Applies the saved theme before first paint (external file: CSP forbids inline scripts). */
(function () {
  try {
    var saved = localStorage.getItem('pf-theme');
    if (saved === 'dark' || saved === 'light') document.documentElement.setAttribute('data-theme', saved);
  } catch (e) { /* storage unavailable: keep the default light theme */ }
})();
