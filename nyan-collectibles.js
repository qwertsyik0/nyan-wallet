(() => {
  "use strict";
  const tg = window.Telegram?.WebApp;
  const base = typeof API_BASE !== "undefined" ? API_BASE : "https://nyan-wallet-bridge.qwertsyik.workers.dev";
  const image = new URL("./assets/collectibles/nyan-bear.gif?v=beta1", document.baseURI).href;
  let state, dialog, panel, selected = null, busy = false, pending = null;
  if (!tg?.initData) return;

  async function api(path, body) {
    // SprintHost exposes the same API through its WSGI entry point.
    const endpoint = new URL(base);
    const prefix = endpoint.hostname === "nyanwallet.ru" ? "/nyan_api.wsgi" : "";
    const response = await fetch(base + prefix + "/api/collectibles/" + path, {
      cache: "no-store",
      method: body ? "POST" : "GET",
      headers: {"X-Telegram-Init-Data": tg.initData, ...(body ? {"Content-Type":"application/json"} : {})},
      ...(body ? {body: JSON.stringify(body)} : {})
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (response.status === 404 && data.detail === "Not Found")
        throw new Error("Маршрут подарков ещё не обновлён на сервере");
      throw new Error(typeof data.detail === "string" ? data.detail : "Ошибка запроса");
    }
    return data;
  }

  function element(tag, text, cls) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }
  function button(label, fn) {
    const b = element("button", label, "nc-button");
    b.type = "button";
    b.addEventListener("click", fn);
    return b;
  }
  function picture() {
    const img = element("img", undefined, "nc-image");
    img.src = image;
    img.alt = "Нянмишка";
    return img;
  }
  function operationId() {
    if (crypto.randomUUID) return crypto.randomUUID();
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    const hex = Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
    return [hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join("-");
  }
  function serial(n) { return "#" + String(n).padStart(3, "0"); }

  function setup() {
    if (dialog) return;
    const css = document.createElement("link");
    css.rel = "stylesheet";
    css.href = "./nyan-collectibles.css?v=beta3";
    document.head.appendChild(css);
    dialog = element("dialog", undefined, "nc-dialog");
    const header = element("header", undefined, "nc-header");
    header.append(element("strong", "Подарки"), button("Закрыть", () => dialog.close()));
    panel = element("div", undefined, "nc-panel");
    dialog.append(header, panel);
    document.body.appendChild(dialog);
  }
  async function open() {
    setup();
    if (!dialog.open) dialog.showModal();
    panel.replaceChildren(element("p", "Загрузка…"));
    try {
      state = await api("state");
      render();
    } catch (e) { panel.replaceChildren(element("p", e.message)); }
  }
  function render() {
    panel.replaceChildren();
    const tabs = element("div", undefined, "nc-tabs");
    tabs.append(button("Коллекция", () => {selected = null; render();}),
      button("Инвентарь (" + state.items.length + ")", () => {selected = "inventory"; render();}));
    panel.append(tabs);
    if (selected === "inventory") {
      if (!state.items.length) panel.append(element("p", "В инвентаре пока пусто."));
      for (const item of state.items) {
        const card = element("section", undefined, "nc-card");
        card.append(picture(), element("strong", "Нянмишка " + serial(item.serial)),
          button("Подарить", () => transferForm(item.serial)));
        panel.append(card);
      }
    } else {
      const card = element("section", undefined, "nc-card");
      card.append(picture(), element("strong", "Нянмишка"),
        element("p", "Осталось " + state.remaining + " из " + state.limit));
      const buy = button(state.is_owner ? "Получить · владелец" : "Купить · " + state.price + " нянкоинов", () => {
        if (confirm(state.is_owner ? "Получить Нянмишку без списания?" : "Купить Нянмишку за " + state.price + " нянкоинов?")) submit("buy", {});
      });
      buy.disabled = state.remaining <= 0;
      card.append(buy);
      panel.append(card);
    }
    panel.append(element("p", "", "nc-status"));
  }
  function transferForm(n) {
    panel.replaceChildren(element("h3", "Подарить Нянмишку " + serial(n)));
    const form = element("form", undefined, "nc-form");
    const recipient = element("input");
    recipient.placeholder = "Telegram ID или @username";
    recipient.required = true;
    recipient.maxLength = 65;
    const message = element("input");
    message.placeholder = "Сообщение (необязательно)";
    message.maxLength = 200;
    const send = element("button", "Передать", "nc-button");
    send.type = "submit";
    const privacy = element("label", undefined, "nc-privacy");
    const anonymous = element("input");
    anonymous.type = "checkbox";
    privacy.append(anonymous, element("span", "Подарить анонимно"));
    form.append(recipient, message, privacy, send, button("Назад", () => {selected = "inventory"; render();}));
    form.addEventListener("submit", e => {
      e.preventDefault();
      if (confirm("Передать подарок? Вернуть его сможет только получатель.")) {
        submit("transfer", {serial:n, recipient:recipient.value.trim(), message:message.value.trim(), anonymous:anonymous.checked});
      }
    });
    panel.append(form, element("p", "", "nc-status"));
  }
  async function submit(action, payload) {
    if (busy) return;
    busy = true;
    const signature = JSON.stringify([action, payload]);
    if (!pending || pending.signature !== signature) pending = {signature, id:operationId()};
    const status = panel.querySelector(".nc-status");
    if (status) status.textContent = "Обрабатываем…";
    try {
      const result = await api(action, {...payload, operation_id:pending.id});
      pending = null;
      state = await api("state");
      selected = "inventory";
      render();
      panel.querySelector(".nc-status").textContent = action === "buy"
        ? "Получен Нянмишка " + serial(result.serial) : "Подарок передан.";
    } catch (e) {
      if (status) status.textContent = e.message + ". Проверьте инвентарь перед повтором.";
    } finally { busy = false; }
  }
  function installButton() {
    const menu = document.querySelector(".nyan-home-more");
    if (!menu || menu.querySelector("#nc-open")) return false;
    const b = element("button", "Подарки", "nyan-home-more-button");
    b.id = "nc-open";
    b.type = "button";
    b.addEventListener("click", open);
    menu.append(b);
    return true;
  }
  api("state").then(result => {
    state = result;
    if (!installButton()) {
      const observer = new MutationObserver(() => {
        if (installButton() || document.getElementById("nc-open")) observer.disconnect();
      });
      observer.observe(document.body, {childList:true, subtree:true});
    }
  }).catch(() => {}); // No visible entry for users outside the beta.
})();
