(() => {
  const API = "/api/nyan-daily";
  let view, timer, state, busy = false, previousFocus;
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const icon = n => `<img class="nd-icon" src="./assets/daily-v3/${n}.png" alt="">`;
  async function request(path, data) {
    const init = window.Telegram?.WebApp?.initData || "";
    const r = await fetch(API + path, {
      method: data ? "POST" : "GET",
      headers: {"X-Telegram-Init-Data":init, ...(data ? {"Content-Type":"application/json"} : {})},
      ...(data ? {body:JSON.stringify(data)} : {}), cache:"no-store"
    });
    const body = await r.json();
    if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Ошибка загрузки");
    return body;
  }
  function close(fromHistory = false) {
    if (!view) return;
    view.remove(); view = null; clearInterval(timer);
    if (!fromHistory && history.state?.nyanDaily) history.back();
    if (!document.querySelector(".neh-view")) window.Telegram?.WebApp?.BackButton?.hide?.();
    previousFocus?.focus();
  }
  function tick() {
    const el = view?.querySelector(".nd-timer");
    if (!el || !state) return;
    const seconds = Math.max(0, Math.floor((Date.parse(state.next_reset) - Date.now())/1000));
    const pad = n => String(n).padStart(2,"0");
    el.textContent = `${pad(Math.floor(seconds/3600))}:${pad(Math.floor(seconds/60)%60)}:${pad(seconds%60)}`;
    if (!seconds) { clearInterval(timer); refresh(); }
  }
  function render() {
    const count = state.tasks.filter(t => t.claimed).length;
    view.innerHTML = `<div class="nd-wrap">
      <header class="nd-header"><button type="button" class="nd-back" aria-label="Назад"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M15 5l-7 7 7 7" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
        <img src="./assets/daily-v3/daily.svg" width="48" height="48" alt="">
        <div><h1>Nyan Daily</h1><p>Ежедневные задания</p></div></header>
      <section class="nd-panel"><div class="nd-line"><strong>Сегодня</strong><b>${count} из 4</b></div>
        <div class="nd-track"><span style="width:${count*25}%"></span></div>
        <p>До обновления <b class="nd-timer"></b> · МСК</p></section>
      <section class="nd-panel nd-streak">${icon(6)}<div><strong>Серия · ${state.streak} дн.</strong>
        <p>Бонусы за 3, 7, 14 и 30 дней: +5, +15, +30 и +60</p></div></section>
      <div class="nd-tasks">${state.tasks.map(t => `<section class="nd-panel nd-task">
        <div class="nd-line">${icon(t.icon)}<div class="nd-copy"><strong>${esc(t.title)}</strong><p>${esc(t.description)}</p></div><b>+${t.reward}</b></div>
        ${t.question && !t.claimed ? `<p class="nd-question">${esc(t.question)}</p>
        <div class="nd-options">${t.choices.map((c,i) => `<button data-key="${t.key}" data-answer="${i}">${esc(c)}</button>`).join("")}</div>` : ""}
        ${t.claimed ? '<p class="nd-done">Получено</p>' : t.question ? "" :
        `<button class="nd-claim" data-key="${t.key}">Забрать награду</button>`}</section>`).join("")}</div>
      <section class="nd-panel"><strong>Бонус за все задания · +3</strong>
      <button class="nd-claim" data-key="complete" ${!state.complete || state.bonus ? "disabled" : ""}>${state.bonus ? "Получено" : "Забрать бонус"}</button></section>
      <button class="nd-secret" data-key="secret" aria-label="Секрет дня" title="Секрет дня" ${state.secret ? "disabled" : ""}>${icon(5)} ${state.secret ? "Секрет найден" : ""}</button>
      <p class="nd-message" role="status" aria-live="polite"></p></div>`;
    view.querySelector(".nd-back").onclick = () => close();
    tick();
  }
  function message(s) {
    const el = view?.querySelector(".nd-message");
    if (el) el.textContent = s;
  }
  async function refresh() {
    try { state = await request(""); if (view) render(); }
    catch(e) { if (view) message(e.message); }
  }
  async function open(section) {
    if (view) return;
    previousFocus = document.activeElement;
    view = document.createElement("main"); view.className = "nd-view";
    view.innerHTML = '<div class="nd-wrap"><button type="button" class="nd-back" aria-label="Назад"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M15 5l-7 7 7 7" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg></button><p class="nd-message">Загрузка…</p></div>';
    document.body.appendChild(view);
    view.querySelector(".nd-back").onclick = () => close();
    history.pushState({nyanDaily:true}, "", location.href);
    window.Telegram?.WebApp?.BackButton?.show?.();
    view.addEventListener("click", async e => {
      const b = e.target.closest("button[data-key]");
      if (!b || busy || b.disabled) return;
      busy = true;
      try {
        const result = await request("/claim", {key:b.dataset.key, answer:b.dataset.answer === undefined ? null : Number(b.dataset.answer)});
        const balance = document.getElementById("balance");
        if (balance && balance.textContent.trim() !== "∞") balance.textContent = String(result.balance);
        await refresh(); message(`Получено +${result.reward} нянкоинов`);
      } catch(err) { message(err.message); }
      finally { busy = false; }
    });
    await refresh();
    if (view) {
      timer = setInterval(tick, 1000);
      if (section === "streak") view.querySelector(".nd-streak")?.scrollIntoView({block:"start"});
      if (section === "secret") view.querySelector(".nd-secret")?.scrollIntoView({block:"center"});
    }
  }
  window.addEventListener("nyan:daily-open", e => { void open(e.detail?.section); });
  document.addEventListener("click", e => {
    if (e.target instanceof Element && e.target.closest('.nyan-home-today-card[data-home-target="earn-button"]')) {
      e.preventDefault(); e.stopImmediatePropagation(); void open();
    }
  }, true);
  window.addEventListener("popstate", () => { if (view && !history.state?.nyanDaily) close(true); });
  window.Telegram?.WebApp?.BackButton?.onClick?.(() => {
    if (view && !document.querySelector(".neh-view") && history.state?.nyanDaily) history.back();
  });
})();
