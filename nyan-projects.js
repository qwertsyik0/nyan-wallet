(() => {
  "use strict";
  if (window.__nyanProjectsPage) return;
  window.__nyanProjectsPage = true;
  const projects = [
    ["shop","Nyan Shop","Магазин","Магазин Telegram-аккаунтов, премиума и звёзд.","Основной магазин сети Нян. Здесь представлены товары для Telegram и публикуются новости об акциях и предложениях.",false],
    ["wallet","Nyan Wallet","Кошелёк","Кошелёк с нянкоинами, переводами и заданиями.","В кошельке можно смотреть баланс и историю операций, переводить нянкоины, выполнять ежедневные задания и открывать достижения.",false],
    ["quest","Nyan Quest","Квесты","Сюжетные квесты и ролевые приключения.","Участники создают персонажей и проходят истории вместе с ведущим. Решения игроков влияют на развитие событий и финал квеста.",false],
    ["world","Nyan World","Политическая игра","Политическая игра о странах и выборах.","Участники представляют страны, обсуждают решения, участвуют в выборах и развивают события игрового мира.",false],
    ["raid","Nyan Raid","Рейды","Проект командных испытаний.","Архив закрытого проекта Nyan Raid. В этом каталоге сохранена информация о проекте.",true],
    ["hub","Nyan Hub","Общение","Пространство для общения участников сети.","Закрытый проект сети Нян, посвящённый общению участников.",true],
    ["games","Nyan Games","Игры","Игровой проект сети Нян.","Архив закрытого проекта Nyan Games, посвящённого играм и игровым событиям.",true]
  ];
  let page = null, previousFocus;
  const tg = window.Telegram?.WebApp;
  const arrow = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M15 5l-7 7 7 7" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  function card([id,name,type,short,detail,archived]) {
    return `<details class="nyp-card ${archived ? "nyp-archived" : ""}">
      <summary><img src="./assets/nyan-projects/${id}.webp" width="64" height="64" alt="" ${id === "shop" ? "" : 'loading="lazy"'} decoding="async">
      <span class="nyp-copy"><strong>${name}</strong><span>${short}</span></span><span class="nyp-chevron" aria-hidden="true"></span></summary>
      <div class="nyp-detail"><div class="nyp-tags"><span>${type}</span><span class="nyp-status">${archived ? "Архив" : "Работает"}</span></div><p>${detail}</p></div>
    </details>`;
  }
  function remove() {
    if (!page) return;
    page.remove(); page = null;
    tg?.BackButton?.hide?.();
    if (previousFocus?.isConnected) previousFocus.focus({preventScroll:true});
  }
  function close() {
    if (!page) return;
    if (history.state?.nyanProjects) history.back(); else remove();
  }
  function open() {
    if (page) return;
    previousFocus = document.activeElement;
    page = document.createElement("main");
    page.className = "nyp-view";
    page.setAttribute("aria-label","Проекты сетки Нян");
    page.innerHTML = `<div class="nyp-wrap">
      <header class="nyp-header"><button type="button" class="nyp-back" aria-label="Назад">${arrow}</button><div><h1>Проекты сетки Нян</h1><p>Вся наша сеть в одном месте</p></div></header>
      <section class="nyp-intro"><strong>7 проектов</strong><span>Информация о проектах и их истории. Нажми на карточку, чтобы узнать больше.</span></section>
      <section class="nyp-section"><h2>Работающие проекты <small>4</small></h2>${projects.filter(p => !p[5]).map(card).join("")}</section>
      <section class="nyp-section"><h2>Архив проектов <small>3</small></h2>${projects.filter(p => p[5]).map(card).join("")}</section>
    </div>`;
    document.body.appendChild(page);
    history.pushState({nyanProjects:true}, "", location.href);
    tg?.BackButton?.show?.();
    page.querySelector(".nyp-back").onclick = close;
    page.querySelector(".nyp-back").focus({preventScroll:true});
  }
  function mount() {
    const more = document.querySelector(".nyan-home-more");
    if (!more || more.querySelector(".nyp-menu-button")) return;
    const b = document.createElement("button");
    b.type = "button"; b.className = "nyan-home-more-button nyp-menu-button";
    const label = document.createElement("span");
    label.className = "nyan-home-more-label"; label.textContent = "Проекты сетки Нян";
    b.appendChild(label); b.addEventListener("click", open);
    const earn = more.querySelector('[data-home-secondary="earn"]');
    if (earn) earn.after(b); else more.appendChild(b);
  }
  let scheduled = false;
  function schedule() {
    if (scheduled) return;
    scheduled = true;
    requestAnimationFrame(() => { scheduled = false; mount(); });
  }
  function init() {
    mount();
    const wallet = document.getElementById("wallet-view");
    if (wallet) new MutationObserver(schedule).observe(wallet, {childList:true,subtree:true});
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, {once:true}); else init();
  window.addEventListener("popstate", () => { if (page && !history.state?.nyanProjects) remove(); });
  document.addEventListener("keydown", e => { if (e.key === "Escape" && page) { e.preventDefault(); close(); } });
  tg?.BackButton?.onClick?.(() => { if (page && history.state?.nyanProjects) close(); });
})();
