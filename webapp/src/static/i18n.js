// English and Romanian for scripts. English text is the key (src/i18n/__init__.py); the catalog for the page's
// language is window.CURODAV_I18N, loaded from static/i18n/<lang>.js before this. No catalog = English.
(function () {
  const lang = () => (document.documentElement.lang === "ro" ? "ro" : "en");
  const cat = () => window.CURODAV_I18N || {};
  const fill = (text, vars) => (vars ? text.replace(/%\((\w+)\)s/g, (m, k) => (k in vars ? String(vars[k]) : m)) : text);
  window.t = function (text, vars) {
    if (typeof text !== "string" || !text) return text;
    let value = Object.prototype.hasOwnProperty.call(cat(), text) ? cat()[text] : text;
    if (Array.isArray(value)) value = value[0];
    return fill(value || text, vars);
  };
  // Romanian: 1 / 0, 2-19 (and 101-119...) / 20 and more take "de".
  const pluralIndex = (n) => {
    if (lang() !== "ro") return n === 1 ? 0 : 1;
    if (n === 1) return 0;
    const r = n % 100;
    return n === 0 || (r >= 1 && r <= 19) ? 1 : 2;
  };
  window.tn = function (singular, plural, n, vars) {
    const value = cat()[singular];
    let text = Array.isArray(value) && value.length ? value[Math.min(pluralIndex(n), value.length - 1)] : n === 1 ? singular : plural;
    return fill(text, Object.assign({ num: n }, vars || {}));
  };
  window.ccLang = lang;
  // Intl knows both languages: dates and numbers in the page's language.
  // Region format (Settings > General > Language) can differ from the interface language.
  const region = () => ((document.body && document.body.dataset.region) || lang()) === "ro" ? "ro" : "en";
  window.ccRegion = region;
  window.ccLocale = () => (region() === "ro" ? "ro-RO" : "en-GB");
})();
