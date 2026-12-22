// Blog pages: language switch, image lightbox, contents highlighting.
(function () {
  var root = document.documentElement;
  var titles = {};
  try { titles = JSON.parse(root.getAttribute('data-titles') || '{}'); } catch (e) {}

  function setLang(lang, remember) {
    if (lang !== 'en' && lang !== 'zh') return;
    root.setAttribute('data-lang', lang);
    root.setAttribute('lang', lang === 'zh' ? 'zh-CN' : 'en');
    if (titles[lang]) document.title = titles[lang];
    document.querySelectorAll('.lang-switch button').forEach(function (b) {
      b.setAttribute('aria-pressed', String(b.getAttribute('data-set-lang') === lang));
    });
    if (remember) {
      try { localStorage.setItem('blog-lang', lang); } catch (e) {}
      var url = new URL(window.location.href);
      url.searchParams.set('lang', lang);
      history.replaceState(null, '', url.pathname + url.search + url.hash);
    }
    observeHeadings();
  }

  document.querySelectorAll('.lang-switch button').forEach(function (b) {
    b.addEventListener('click', function () { setLang(b.getAttribute('data-set-lang'), true); });
  });

  // Lightbox for figures
  var box = document.querySelector('.lightbox');
  if (box) {
    var boxImg = box.querySelector('img');
    document.addEventListener('click', function (e) {
      var a = e.target.closest && e.target.closest('a.zoom');
      if (!a) return;
      e.preventDefault();
      boxImg.src = a.getAttribute('href');
      box.hidden = false;
    });
    box.addEventListener('click', function () { box.hidden = true; boxImg.removeAttribute('src'); });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && !box.hidden) { box.hidden = true; boxImg.removeAttribute('src'); }
    });
  }

  // Highlight the current section in the side contents
  var observer = null;
  function observeHeadings() {
    if (!('IntersectionObserver' in window)) return;
    if (observer) observer.disconnect();
    var lang = root.getAttribute('data-lang');
    var links = document.querySelectorAll('.toc-side[data-l="' + lang + '"] a');
    if (!links.length) return;
    var byId = {};
    links.forEach(function (a) { byId[a.getAttribute('href').slice(1)] = a; });
    var heads = document.querySelectorAll('article[data-l="' + lang + '"] h2[id], article[data-l="' + lang + '"] h3[id]');
    observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (!en.isIntersecting) return;
        links.forEach(function (a) { a.classList.remove('active'); });
        var a = byId[en.target.id];
        if (a) a.classList.add('active');
      });
    }, { rootMargin: '-80px 0px -70% 0px' });
    heads.forEach(function (h) { observer.observe(h); });
  }

  setLang(root.getAttribute('data-lang'), false);
})();
