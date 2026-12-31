(() => {
  "use strict";
  let page = null, afterClose = null, focusBefore = null;
  const tg = window.Telegram?.WebApp;
  const cards = [
    ["daily","📅","Ежедневные задания","Выполняй задания и забирай нянкоины каждый день."],
    ["streak","🔥","Серия активности","Заходи каждый день и получай бонусы за серию."],
    ["referral","👥","Пригласи друга","Поделись реферальным кодом и получай бонусы за приглашения."],
    ["promo","🎟️","Промокоды","Активируй доступный промокод и узнай размер награды."],
    ["achievements","🏅","Достижения","Открывай достижения и проверяй доступные награды."],
    ["giveaways","🎁","Розыгрыши","Смотри свои участия и результаты розыгрышей."],
    ["secret","🔍","Секрет дня","Найди ежедневный секрет в разделе заданий."]
  ];
  const backIcon = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M15 5l-7 7 7 7" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  function remove() {
    if (!page) return;
    page.remove(); page = null;
    tg?.BackButton?.hide?.();
    if (focusBefore?.isConnected) focusBefore.focus();
  }
  function close(action) {
    if (!page) return;
    afterClose = action || null;
    if (history.state?.nyanEarnHub) history.back();
    else { remove(); const run = afterClose; afterClose = null; run?.(); }
  }
  function clickId(id) {
    const button = document.getElementById(id);
    if (!button || button.disabled) return false;
    button.click(); return true;
  }
  function waitFor(selector, fn, tries = 30) {
    const el = document.querySelector(selector);
    if (el) { fn(el); return; }
    if (tries > 0) setTimeout(() => waitFor(selector, fn, tries - 1), 100);
  }
  function navigate(key) {
    if (["daily","streak","secret"].includes(key)) {
      window.dispatchEvent(new CustomEvent("nyan:daily-open", {detail:{section:key}}));
      return;
    }
    close(() => {
      if (key === "referral" || key === "achievements") {
        if (!clickId("adv-profile-button")) return;
        if (key === "referral") waitFor("#adv-referral-box", el => el.closest("section")?.scrollIntoView({block:"start"}));
        else waitFor("#ach-open-hall", el => el.click());
      } else if (key === "promo") {
        if (typeof openEarnView === "function") {
          openEarnView();
          waitFor("#promo-code", el => { el.closest("section")?.scrollIntoView({block:"center"}); el.focus({preventScroll:true}); });
        }
      } else if (key === "giveaways") clickId("nyg-my-button");
    });
  }
  function open() {
    if (page) return;
    focusBefore = document.activeElement;
    page = document.createElement("main");
    page.className = "neh-view";
    page.setAttribute("aria-label", "Заработать");
    page.innerHTML = `<div class="neh-wrap">
      <header class="neh-header">
        <button class="neh-back" type="button" aria-label="Назад">${backIcon}</button>
        <div><h1>Заработать</h1><p>Способы получить нянкоины</p></div>
      </header>
      <section class="neh-intro"><span aria-hidden="true">🐾</span><div><strong>Твой заработок</strong><p>Выбери способ и узнай, как пополнить баланс.</p></div></section>
      <h2>Способы заработка</h2>
      <div class="neh-list">${cards.map(([key,icon,title,desc]) => `<button class="neh-card" type="button" data-earn="${key}">
        <span class="neh-icon" aria-hidden="true">${icon}</span><span class="neh-copy"><strong>${title}</strong><small>${desc}</small></span><span class="neh-arrow" aria-hidden="true">›</span>
      </button>`).join("")}</div>
      <p class="neh-foot">Интерактивы доступны в разделе «Проекты сетки Нян».</p>
    </div>`;
    document.body.appendChild(page);
    history.pushState({nyanEarnHub:true}, "", location.href);
    tg?.BackButton?.show?.();
    page.querySelector(".neh-back").addEventListener("click", () => close());
    page.querySelectorAll("[data-earn]").forEach(b => b.addEventListener("click", () => navigate(b.dataset.earn)));
    page.querySelector(".neh-back").focus({preventScroll:true});
  }
  document.addEventListener("click", e => {
    if (!(e.target instanceof Element)) return;
    if (e.target.closest('#earn-button, .nyan-home-more-button[data-home-target="earn-button"]')) {
      e.preventDefault(); e.stopImmediatePropagation(); open();
    }
  }, true);
  window.addEventListener("popstate", () => {
    if (!page || history.state?.nyanEarnHub || history.state?.nyanDaily) return;
    const run = afterClose; afterClose = null; remove(); run?.();
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && page && !history.state?.nyanDaily) { e.preventDefault(); close(); }
  });
  tg?.BackButton?.onClick?.(() => {
    if (!page) return;
    if (history.state?.nyanDaily || history.state?.nyanEarnHub) history.back();
  });
})();
