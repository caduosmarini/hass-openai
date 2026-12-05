/**
 * Settings live in the Home Assistant theme and stay scoped to a selected agent.
 * Tabs expose editable fields and read-only previews. Saving only sends changed
 * settings and the revision from which the draft was derived.
 */

const TABS = [
  ["shortcuts", "Atalhos"],
  ["prompts", "Prompts"],
  ["inventory", "Inventário e tokens"],
  ["relay", "Relay Realtime"],
];
const RELAY_MODELS = [
  "gpt-realtime-2.1-mini", "gpt-realtime-2.1", "gpt-realtime-2", "gpt-realtime-1.5",
];
const RELAY_VOICES = [
  "alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse", "marin", "cedar",
];
const TRANSCRIBERS = [
  "gpt-transcribe", "gpt-realtime-whisper", "gpt-live-transcribe",
  "gpt-4o-transcribe", "gpt-4o-mini-transcribe",
];
const INHERIT = ["inherit", "Usar configuração do Echo"];
const DRAFTS = new WeakMap();

const STYLE = `
  :host {
    --ink: var(--primary-text-color, #18242a);
    --muted: var(--secondary-text-color, #4d5e65);
    --background: var(--primary-background-color, #f5f7f8);
    --surface: var(--card-background-color, #fff);
    --rule: var(--divider-color, #dce3e6);
    --accent: var(--primary-color, #1975ab);
    --on-accent: var(--text-primary-color, #fff);
    --field-line: var(--input-idle-line-color, #74838a);
    --error: var(--error-color, #b32927);
    display: block;
    min-height: 100%;
    color: var(--ink);
    background: var(--background);
    font: 400 14px/1.55 var(--primary-font-family, Roboto, Arial, sans-serif);
    color-scheme: light;
  }
  :host([dark]) { color-scheme: dark; }
  *, *::before, *::after { box-sizing: border-box; }
  h1, h2, h3, p, dl, dd { margin: 0; }
  h1 { font-size: 20px; font-weight: 600; letter-spacing: -.018em; }
  h2 { font-size: 18px; font-weight: 600; }
  h3 { font-size: 15px; font-weight: 600; }
  p { max-width: 70ch; }
  .header {
    display: flex; align-items: center; gap: 12px; min-height: 56px;
    padding: 8px 24px; border-bottom: 1px solid var(--rule); background: var(--surface);
  }
  .shell { max-width: 1040px; margin: auto; padding: 24px 24px 12px; }
  .scope { max-width: 510px; margin-bottom: 14px; }
  .tabs {
    display: flex; flex-wrap: wrap; gap: 3px 16px; border-bottom: 1px solid var(--rule);
    margin-bottom: 20px;
  }
  .tab {
    border: 0; border-bottom: 3px solid transparent; background: transparent;
    border-radius: 0; color: var(--muted); padding: 10px 4px 8px;
  }
  .tab[aria-selected=true] { color: var(--ink); border-bottom-color: var(--accent); }
  .surface {
    border-radius: var(--ha-card-border-radius, 12px); border: 1px solid var(--rule);
    background: var(--surface); overflow-wrap: anywhere;
  }
  .region { display: grid; gap: 16px; padding: 20px; min-width: 0; }
  .region + .region { border-top: 1px solid var(--rule); }
  .region p, small { color: var(--muted); }
  .region h2 + p { margin-top: 4px; }
  .row {
    display: grid; gap: 12px; border-top: 1px solid var(--rule);
    padding-top: 14px; min-width: 0;
  }
  .row-list { display: grid; gap: 12px; }
  .grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 18px; }
  .bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .spread { justify-content: space-between; }
  input, select, textarea, button { font: inherit; }
  input:not([type=checkbox]), select, textarea {
    display: block; width: 100%; min-width: 0; color: var(--ink);
    background: var(--surface); border: 1px solid var(--field-line);
    border-radius: 5px; padding: 9px 10px; min-height: 42px;
  }
  textarea { resize: vertical; min-height: 85px; }
  textarea.prompt {
    min-height: 190px; font-family: ui-monospace, Consolas, monospace; font-size: 13px;
  }
  button {
    color: var(--ink); background: var(--surface); border: 1px solid var(--field-line);
    border-radius: 6px; cursor: pointer; font-weight: 600; min-height: 40px;
    padding: 6px 13px;
  }
  button.primary { background: var(--accent); border-color: var(--accent); color: var(--on-accent); }
  button:hover:not(:disabled) { filter: brightness(.94); }
  button:disabled, fieldset:disabled { opacity: .58; cursor: default; }
  :focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
  label.field, .field { display: grid; gap: 4px; min-width: 0; }
  .field > span { font-weight: 600; }
  .toggle { display: flex; align-items: start; gap: 9px; width: fit-content; }
  .toggle input { width: 18px; height: 18px; margin: 2px 0; accent-color: var(--accent); flex: none; }
  .picker { display: grid; gap: 5px; }
  .picker button { min-height: 34px; padding: 3px 8px; font-weight: 400; overflow-wrap: anywhere; text-align: left; }
  .picker button:not(:disabled):hover { border-color: var(--error); }
  fieldset { border: 0; padding: 0; margin: 0; min-inline-size: 0; }
  .feedback { margin: 0 0 12px; min-height: 0; }
  .failure { color: var(--error); border: 1px solid currentColor; border-radius: 6px; padding: 9px 12px; }
  .feedback:empty, .result:empty { display: none; }
  .result { border-top: 1px solid var(--rule); padding-top: 12px; }
  .result ul { margin: 6px 0 12px; padding-inline-start: 20px; }
  .numbers { display: grid; grid-template-columns: 1fr auto; gap: 7px 16px; max-width: 52ch; }
  .numbers dd { text-align: right; font-variant-numeric: tabular-nums; }
  .numbers .total { font-weight: 650; }
  .footer {
    position: sticky; bottom: 0; display: flex; gap: 10px; justify-content: space-between;
    align-items: center; padding: 12px 0; background: var(--background);
  }
  .footer .status { color: var(--muted); }
  .loading { border-radius: 6px; height: 22px; background: var(--rule); width: min(100%, 30ch); }
  @media (max-width: 620px) {
    .shell { padding: 14px 12px 8px; }
    .header { padding: 7px 12px; }
    .grid { grid-template-columns: 1fr; }
    .region { padding: 15px; }
    .tabs { gap: 0 12px; }
    .footer { flex-wrap: wrap; }
  }
`;

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (value !== null && value !== undefined && value !== false) {
      node.setAttribute(name, value === true ? "" : String(value));
    }
  }
  node.append(...children.flat().filter((value) => value !== null && value !== undefined));
  return node;
}

function field(label, control, help) {
  return el("label", {class: "field"}, el("span", {}, label), control,
    help ? el("small", {}, help) : null);
}

function region(title, help, ...content) {
  return el("section", {class: "region"},
    el("div", {}, el("h2", {}, title), help ? el("p", {}, help) : null),
    ...content);
}

function toggle(label, checked, change, help) {
  const input = el("input", {type: "checkbox", onchange: (event) => change(event.target.checked)});
  input.checked = Boolean(checked);
  return el("label", {class: "toggle"}, input,
    el("div", {}, label, help ? el("div", {}, el("small", {}, help)) : null));
}

function editText(label, value, change, {multiline, className, help, ...props} = {}) {
  const input = el(multiline ? "textarea" : "input", {
    class: className, oninput: (event) => change(event.target.value), ...props,
  });
  input.value = value ?? "";
  return field(label, input, help);
}

function selectControl(value, choices, change, {placeholder, keepMissing = true, ...props} = {}) {
  const select = el("select", {onchange: (event) => change(event.target.value), ...props});
  const current = value ?? "";
  if (placeholder) select.append(el("option", {value: ""}, placeholder));
  choices.forEach((item) => {
    const [id, label] = Array.isArray(item) ? item : [item, item];
    select.append(el("option", {value: id}, label));
  });
  if (current && keepMissing && !Array.from(select.options).some((option) => option.value === current)) {
    select.append(el("option", {value: current}, current));
  }
  select.value = current;
  return select;
}

function pick(label, value, choices, change, placeholder = "Selecione") {
  return field(label, selectControl(value, choices, change, {placeholder}));
}

function pickMany(label, values, choices, change) {
  const group = el("div", {class: "picker"});
  const render = (selected) => {
    const selectedSet = new Set(selected);
    const deck = el("div", {class: "bar"});
    selected.forEach((id) => {
      const name = choices.find(([key]) => key === id)?.[1] ?? id;
      deck.append(el("button", {
        type: "button",
        "aria-label": "Remover " + name + " de " + label,
        onclick: () => {
          const next = selected.filter((value) => value !== id);
          change(next);
          render(next);
          group.querySelector("select")?.focus();
        },
      }, name + " ×"));
    });
    const control = selectControl("", choices.filter(([id]) => !selectedSet.has(id)), (id) => {
      if (!id) return;
      const next = [...selected, id];
      change(next);
      render(next);
      group.querySelector("select")?.focus();
    }, {placeholder: "Adicionar"});
    group.replaceChildren(field(label, control), deck);
  };
  render(values ?? []);
  return group;
}

function namedChoices(items, byArea) {
  return items.map((item) => {
    const area = byArea?.get(item.area_id);
    return [item.id, area ? item.name + " · " + area : (item.name ?? item.id)];
  }).sort((left, right) => left[1].localeCompare(right[1], "pt-BR"));
}

function formError(error, backup) {
  return typeof error?.message === "string" && error.message ? error.message : backup;
}

class HassOpenAIPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: "open"});
    const style = el("style");
    style.textContent = STYLE;
    this._menu = el("ha-menu-button");
    this._header = el("header", {class: "header"}, this._menu, el("h1", {}, "OpenAI Personalizado"));
    this._scope = el("div", {class: "scope"});
    this._tabs = el("nav", {class: "tabs", role: "tablist", "aria-label": "Configuração"});
    this._feedback = el("div", {class: "feedback", role: "status", "aria-live": "polite"});
    this._content = el("fieldset", {id: "panel-content", class: "surface", role: "tabpanel"});
    this._footer = el("div", {class: "footer"});
    const shell = el("main", {class: "shell"}, this._scope, this._tabs,
      this._feedback, this._content, this._footer);
    this.shadowRoot.append(style, this._header, shell);
    this._tab = "shortcuts";
    this._profiles = [];
    this._previewSerial = 0;
    this._beforeUnload = (event) => {
      if (this._drafts && [...this._drafts.values()].some((item) => Object.keys(this._patch(item)).length)) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
  }

  set hass(hass) {
    this._hass = hass;
    this._menu.hass = hass;
    this.toggleAttribute("dark", Boolean(hass?.themes?.darkMode));
    const connection = hass?.connection ?? hass;
    if (this.isConnected && connection && connection !== this._connection) {
      this._connection = connection;
      if (!DRAFTS.has(this._connection)) DRAFTS.set(this._connection, new Map());
      this._drafts = DRAFTS.get(this._connection);
      void this._load();
    }
  }

  set narrow(value) {
    this._menu.narrow = value;
  }

  connectedCallback() {
    window.addEventListener("beforeunload", this._beforeUnload);
    if (this._hass) {
      if (this._connection) void this._load();
      else this.hass = this._hass;
    }
  }

  disconnectedCallback() {
    window.removeEventListener("beforeunload", this._beforeUnload);
  }

  _patch(item = this._draft) {
    if (!item) return {};
    return Object.fromEntries(Object.entries(item.fields).filter(([key, value]) =>
      JSON.stringify(value) !== JSON.stringify(item.original[key])));
  }

  _message(message, failure = false) {
    if (message) this._feedback.replaceChildren(el("p", {class: failure ? "failure" : ""}, message));
    else this._feedback.replaceChildren();
  }

  async _load() {
    const connection = this._connection;
    this._scope.replaceChildren();
    this._tabs.replaceChildren();
    this._footer.replaceChildren();
    this._message("Carregando configurações…");
    this._content.replaceChildren(el("div", {class: "region", "aria-busy": "true"},
      el("div", {class: "loading"}), el("div", {class: "loading"})));
    try {
      const result = await this._hass.callWS({type: "hass_openai/panel/get"});
      if (connection !== this._connection) return;
      this._profiles = (result.entries ?? []).flatMap((entry) =>
        (entry.subentries ?? []).map((item) => ({
          ...item, entryId: entry.id, entryTitle: entry.title,
        })));
      this._areaChoices = namedChoices(result.areas ?? []);
      this._deviceChoices = namedChoices(result.devices ?? [], new Map(this._areaChoices));
      this._entities = result.entities ?? [];
      const profile = this._profiles.find((item) => item.id === this._profile?.id)
        ?? this._profiles.find((item) => item.type === "conversation") ?? this._profiles[0];
      this._message("");
      if (profile) this._selectProfile(profile);
      else {
        this._profile = null;
        this._content.replaceChildren(region("Configure uma conta",
          "Adicione um agente de conversa ou Relay Realtime em Dispositivos e serviços."));
      }
    } catch (error) {
      if (connection !== this._connection) return;
      this._message(formError(error, "Não foi possível carregar as configurações."), true);
      this._content.replaceChildren(el("div", {class: "region"},
        el("button", {type: "button", onclick: () => this._load()}, "Tentar novamente")));
    }
  }

  _eligibleForTab(profile, tab) {
    return (tab !== "shortcuts" || profile.type === "conversation")
      && (tab !== "relay" || profile.type === "realtime_relay");
  }

  _selectProfile(profile, tab = this._tab) {
    if (!profile || this._saving) return;
    this._profile = profile;
    this._tab = this._eligibleForTab(profile, tab) ? tab : "prompts";
    const previousDraft = this._drafts.get(profile.id);
    if (!previousDraft || !Object.keys(this._patch(previousDraft)).length) {
      this._drafts.set(profile.id, {
        original: structuredClone(profile.settings ?? {}),
        fields: structuredClone(profile.settings ?? {}),
        revision: profile.revision,
      });
    }
    this._draft = this._drafts.get(profile.id);
    this._previewDevice = undefined;
    this._testText = "";
    this._message("");
    this._render();
  }

  _showTab(tab) {
    const profile = this._eligibleForTab(this._profile, tab) ? this._profile
      : this._profiles.find((item) => this._eligibleForTab(item, tab));
    if (profile) this._selectProfile(profile, tab);
    else {
      this._tab = tab;
      this._render();
    }
    this._tabs.querySelector("[aria-selected=true]")?.focus();
  }

  _render() {
    ++this._previewSerial;
    this._previewArea = null;
    const profile = this._profile;
    const choices = this._profiles.map((item) => [
      item.id,
      item.title + " · " + (item.type === "conversation" ? "Conversa" : "Relay Realtime")
        + (this._profiles.some((other) => other.entryId !== item.entryId) ? " · " + item.entryTitle : ""),
    ]);
    this._scope.replaceChildren(field("Configuração selecionada",
      selectControl(profile.id, choices, (id) =>
        this._selectProfile(this._profiles.find((item) => item.id === id)))));
    this._tabs.replaceChildren(...TABS.map(([key, label], index) => el("button", {
      type: "button", class: "tab", role: "tab", id: "tab-" + key,
      "aria-selected": String(key === this._tab), "aria-controls": "panel-content",
      tabindex: key === this._tab ? 0 : -1,
      onclick: () => this._showTab(key),
      onkeydown: (event) => {
        const offset = {ArrowRight: 1, ArrowLeft: -1}[event.key];
        const target = event.key === "Home" ? 0 : event.key === "End" ? TABS.length - 1
          : offset ? (index + offset + TABS.length) % TABS.length : null;
        if (target !== null) {
          event.preventDefault();
          this._showTab(TABS[target][0]);
        }
      },
    }, label)));
    this._content.setAttribute("aria-labelledby", "tab-" + this._tab);
    this._content.replaceChildren(...this._tabContent());
    this._renderFooter();
  }

  _tabContent() {
    if (!this._eligibleForTab(this._profile, this._tab)) {
      return [region(this._tab === "relay" ? "Nenhum Relay Realtime configurado" : "Nenhum agente de conversa configurado",
        "Adicione a configuração em Dispositivos e serviços.")];
    }
    if (this._tab === "shortcuts") return this._shortcuts();
    if (this._tab === "prompts") return this._prompts();
    if (this._tab === "inventory") return this._inventory();
    return this._relay();
  }

  _update(key, value) {
    this._draft.fields[key] = value;
    this._invalidatePreview();
    this._renderFooter();
  }

  _invalidatePreview() {
    ++this._previewSerial;
    if (this._previewArea?.childElementCount) {
      this._previewArea.replaceChildren(el("p", {}, "Atualize a prévia para usar os novos valores."));
    }
  }

  _renderFooter() {
    const dirty = Boolean(Object.keys(this._patch()).length);
    this._footer.replaceChildren(
      el("span", {class: "status", "aria-live": "polite"},
        this._saving ? "Salvando…" : dirty ? "Alterações não salvas" : ""),
      el("div", {class: "bar"},
        el("button", {type: "button", disabled: !dirty || this._saving,
          onclick: () => {
            this._drafts.delete(this._profile.id);
            this._selectProfile(this._profile);
          },
        }, "Descartar alterações"),
        el("button", {type: "button", class: "primary", disabled: !dirty || this._saving,
          onclick: () => this._save(),
        }, "Salvar alterações")));
  }

  async _save() {
    const settings = this._patch();
    if (!Object.keys(settings).length || this._saving) return;
    const profile = this._profile;
    this._saving = true;
    this._content.disabled = true;
    this._renderFooter();
    this._message("");
    try {
      const saved = await this._hass.callWS({
        type: "hass_openai/panel/save",
        entry_id: profile.entryId, subentry_id: profile.id,
        revision: this._draft.revision, settings,
      });
      const updated = {...profile, ...saved};
      this._profiles = this._profiles.map((item) => item.id === profile.id ? updated : item);
      this._drafts.delete(profile.id);
      this._saving = false;
      this._selectProfile(updated);
      this._message("Configuração salva.");
    } catch (error) {
      const conflict = ["conflict", "revision_conflict"].includes(error?.code);
      this._message(conflict
        ? "A configuração mudou desde que foi aberta. As suas alterações continuam no rascunho."
        : formError(error, "Não foi possível salvar. As alterações continuam no rascunho."), true);
      if (conflict || error?.code === "not_found") {
        this._feedback.append(el("button", {type: "button", onclick: () => {
          if (window.confirm("Descartar este rascunho e recarregar a configuração salva?")) {
            this._drafts.delete(profile.id);
            void this._load();
          }
        }}, "Recarregar configuração"));
      }
    } finally {
      this._saving = false;
      this._content.disabled = false;
      this._renderFooter();
    }
  }

  _rows(section, key, initial, renderRow, addLabel) {
    const container = el("div", {class: "row-list"});
    const current = () => this._draft.fields[section]?.[key] ?? [];
    const update = (rows) => this._update(section, {...this._draft.fields[section], [key]: rows});
    const render = () => {
      const list = current().map((value, index) => {
        const title = el("h3", {}, value.name || (initial.title ?? "Regra"));
        const change = (fieldName, newValue) => {
          const rows = current().slice();
          const updated = {...rows[index]};
          if (newValue === undefined) delete updated[fieldName];
          else updated[fieldName] = newValue;
          rows[index] = updated;
          update(rows);
          if (fieldName === "name") title.textContent = newValue || initial.title || "Regra";
        };
        const remove = el("button", {type: "button", onclick: () => {
          update(current().filter((_, other) => other !== index));
          render();
          container.querySelector("[data-add]")?.focus();
        }}, "Remover");
        return el("article", {class: "row"},
          el("div", {class: "bar spread"}, title, remove),
          renderRow(value, change));
      });
      const add = el("button", {type: "button", "data-add": "", onclick: () => {
        update([...current(), {...initial.fields}]);
        render();
        container.querySelector("article:last-of-type input, article:last-of-type select, article:last-of-type textarea")?.focus();
      }}, addLabel);
      container.replaceChildren(...list, el("div", {class: "bar"}, add));
    };
    render();
    return container;
  }

  _shortcutRow(row, change, scene) {
    const entities = this._entities.filter((item) => item.id.startsWith(scene ? "input_select." : "sensor."));
    const entity = this._entities.find((item) => item.id === row.entity_id);
    const option = scene ? el("div") : null;
    const updateOption = (choices, value) => {
      option.replaceChildren(choices?.length
        ? pick("Opção do auxiliar", value, choices, (next) => change("option", next))
        : editText("Opção do auxiliar", value, (next) => change("option", next)));
    };
    if (scene) updateOption(entity?.options, row.option);
    const destination = pick(scene ? "Auxiliar de seleção" : "Sensor de temperatura", row.entity_id,
      namedChoices(entities), (id) => {
        change("entity_id", id);
        if (scene) {
          change("option", "");
          updateOption(entities.find((item) => item.id === id)?.options, "");
        }
      });
    return el("div", {class: "grid"},
      editText("Nome do atalho", row.name, (value) => change("name", value)),
      destination, option,
      editText("Quando usar", row.instructions, (value) => change("instructions", value), {
        multiline: true,
      }),
      editText("Frases exatas, uma por linha", row.sentences, (value) => change("sentences", value), {
        multiline: true,
      }),
      pickMany("Cômodos de origem", row.source_areas, this._areaChoices, (value) => change("source_areas", value)),
      pickMany("Dispositivos de origem", row.source_devices, this._deviceChoices, (value) => change("source_devices", value)));
  }

  _shortcuts() {
    const key = "conversation_shortcuts";
    const settings = this._draft.fields[key] ?? {};
    const set = (fieldName, value) => this._update(key, {...this._draft.fields[key], [fieldName]: value});
    return [
      region("Atalhos de conversa",
        "Frases exatas podem rodar localmente. Outras formas de pedir podem ser classificadas pelo OpenAI Decisions. Se nenhum atalho se aplicar, o agente responde normalmente.",
        toggle("Ativar atalhos", settings.enabled, (value) => set("enabled", value)),
        toggle("Responder perguntas sobre a hora local", settings.local_time ?? true, (value) => set("local_time", value))),
      region("Temperatura",
        "Escolha um sensor exposto ao Assist. Se definir cômodos ou dispositivos de origem, basta um dos filtros corresponder.",
        this._rows(key, "temperature_shortcuts", {title: "Atalho de temperatura", fields: {}},
          (row, change) => this._shortcutRow(row, change, false), "Adicionar atalho de temperatura")),
      region("Cenas",
        "Escolha um auxiliar exposto ao Assist e a opção que ele deve receber.",
        toggle("Controle de dispositivos", this._draft.fields.device_control,
          (value) => this._update("device_control", value), "Permite que o agente execute atalhos de cena e scripts."),
        this._rows(key, "scene_shortcuts", {title: "Atalho de cena", fields: {}},
          (row, change) => this._shortcutRow(row, change, true), "Adicionar atalho de cena")),
      this._decisionRoutes(),
      this._previewSection(true),
    ];
  }

  _decisionRouteRow(row, change) {
    const scripts = namedChoices(this._entities.filter((item) => item.id.startsWith("script.")));
    const actionFields = el("div", {class: "row-list"});
    let entityId = row.entity_id;
    let reply = row.reply;
    const renderAction = (action) => {
      actionFields.replaceChildren();
      if (action === "script") actionFields.append(
        field("Script", selectControl(entityId, scripts, (value) => {
          entityId = value || undefined;
          change("entity_id", entityId);
        }, {placeholder: "Selecione um script", required: true}),
        "Ative Controle de dispositivos acima e exponha o script ao Assist."));
      if (action === "script" || action === "reply") actionFields.append(
        editText(action === "script" ? "Resposta após executar (opcional)" : "Resposta fixa", reply,
          (value) => {
            reply = value || undefined;
            change("reply", reply);
          }, {multiline: true, required: action === "reply"}));
    };
    const changeAction = (action) => {
      change("action", action);
      if (action !== "script") {
        entityId = undefined;
        change("entity_id", undefined);
      }
      if (action === "llm") {
        reply = undefined;
        change("reply", undefined);
      }
      renderAction(action);
    };
    renderAction(row.action);
    return el("div", {class: "grid"},
      editText("Nome da opção", row.name, (value) => change("name", value), {required: true}),
      field("Ação", selectControl(row.action, [
        ["script", "Executar um script"], ["reply", "Responder com texto fixo"],
        ["llm", "Encaminhar ao modelo principal"],
      ], changeAction, {required: true})),
      editText("Quando escolher esta opção", row.instructions, (value) => change("instructions", value),
        {multiline: true, required: true}),
      actionFields,
      pickMany("Cômodos de origem", row.source_areas, this._areaChoices, (value) => change("source_areas", value)),
      pickMany("Dispositivos de origem", row.source_devices, this._deviceChoices, (value) => change("source_devices", value)));
  }

  _decisionRoutes() {
    const key = "conversation_routes";
    const options = this._draft.fields[key] ?? {};
    const set = (name, value) => this._update(key, {...this._draft.fields[key], [name]: value});
    return region("Decisões com ações",
      "O OpenAI Decisions escolhe uma opção para o pedido. Quando nenhuma opção se aplica, o modelo principal responde.",
      toggle("Ativar decisões com ações", options.enabled, (value) => set("enabled", value)),
      editText("Pergunta do classificador", options.instructions, (value) => set("instructions", value), {
        multiline: true, help: "Descreva o que o classificador deve identificar no pedido.",
      }),
      toggle("Incluir contexto da conversa", options.include_context ?? true, (value) => set("include_context", value),
        "Envia ao classificador as instruções renderizadas e as mensagens de texto mantidas na conversa, além do pedido atual."),
      this._rows(key, "options", {title: "Opção da decisão", fields: {action: "reply"}},
        (row, change) => this._decisionRouteRow(row, change), "Adicionar opção"));
  }

  _prompts() {
    const relay = this._profile.type === "realtime_relay";
    const rules = (type, label, choices) => this._rows(type + "_instructions", "rules",
      {title: "Regra", fields: {}}, (row, change) => el("div", {class: "grid"},
        pick(label, row.target, choices, (value) => change("target", value)),
        editText("Instruções", row.instructions, (value) => change("instructions", value), {multiline: true})), "Adicionar regra");
    const panels = [
      region("Instruções gerais", relay
        ? "São aplicadas quando o Echo abre uma sessão. O campo aceita templates Jinja."
        : "São aplicadas aos pedidos deste agente. O campo aceita templates Jinja.",
      editText("Prompt", this._draft.fields.prompt, (value) => this._update("prompt", value),
        {multiline: true, className: "prompt", spellcheck: "false"})),
      region("Por cômodo", "Acrescenta instruções de acordo com o cômodo do dispositivo de origem.",
        rules("area", "Cômodo", this._areaChoices)),
      region("Por dispositivo", "Acrescenta instruções do dispositivo depois das regras do cômodo.",
        rules("device", "Dispositivo", this._deviceChoices)),
    ];
    if (!relay) {
      const key = "conversation_decisions";
      panels.push(region("Avaliar antes de responder", "Use cada resultado no prompt como decisao.nome_da_variavel.",
        toggle("Avaliar cada mensagem", this._draft.fields[key]?.enabled,
          (value) => this._update(key, {...this._draft.fields[key], enabled: value})),
        this._rows(key, "questions", {title: "Pergunta", fields: {}}, (row, change) => el("div", {class: "grid"},
          editText("Nome da variável", row.name, (value) => change("name", value)),
          editText("Pergunta", row.instructions, (value) => change("instructions", value), {multiline: true}),
          editText("Opções, nome e descrição por linha", row.choices, (value) => change("choices", value), {
            multiline: true, placeholder: "opcao: descrição",
          })), "Adicionar pergunta")));
    }
    return panels;
  }

  _inventory() {
    return [region("Inventário do Assist",
      "Inclui no contexto do modelo os IDs, nomes, apelidos e estados das entidades expostas ao Assist, agrupados por cômodo.",
      toggle("Incluir inventário", this._draft.fields.preload_assist_entities,
        (value) => this._update("preload_assist_entities", value))),
    this._previewSection(false)];
  }

  _previewSection(shortcuts) {
    const relay = this._profile.type === "realtime_relay";
    const device = this._previewDevice ?? (relay ? this._draft.fields.device_id : "") ?? "";
    const result = el("div", {class: "result", "aria-live": "polite"});
    this._previewArea = result;
    return region(shortcuts ? "Testar uma frase" : "Estimativa de tokens",
      shortcuts ? "Veja os atalhos compatíveis com a origem e quais frases correspondem exatamente. O teste é local e somente leitura."
        : "A prévia usa o rascunho e estima um token a cada quatro caracteres. Ferramentas e mensagens da conversa podem aumentar o total.",
      el("div", {class: "grid"},
        pick("Dispositivo de origem para a prévia", device, this._deviceChoices,
          (value) => { this._previewDevice = value; this._invalidatePreview(); }, "Sem dispositivo"),
        shortcuts ? editText("Frase para teste", this._testText, (value) => {
          this._testText = value;
          this._invalidatePreview();
        }) : null),
      el("div", {class: "bar"}, el("button", {
        type: "button", onclick: () => this._preview(shortcuts),
      }, shortcuts ? "Testar frase" : "Calcular prévia")), result);
  }

  async _preview(shortcuts) {
    const profile = this._profile;
    const serial = ++this._previewSerial;
    const request = {
      type: "hass_openai/panel/preview",
      entry_id: profile.entryId, subentry_id: profile.id, settings: this._patch(),
      device_id: this._previewDevice !== undefined
        ? (this._previewDevice || null)
        : (profile.type === "realtime_relay" ? (this._draft.fields.device_id || null) : null),
    };
    if (shortcuts) request.text = this._testText;
    this._previewArea.replaceChildren(el("p", {}, "Calculando prévia…"));
    try {
      const response = await this._hass.callWS(request);
      if (serial !== this._previewSerial) return;
      this._previewArea.replaceChildren(shortcuts ? this._previewMatches(response) : this._previewTokens(response));
    } catch (error) {
      if (serial === this._previewSerial) this._previewArea.replaceChildren(
        el("p", {class: "failure"}, formError(error, "Não foi possível calcular a prévia.")));
    }
  }

  _previewMatches(response) {
    const matches = (title, routes) => el("div", {}, el("h3", {}, title), routes.length
      ? el("ul", {}, routes.map((item) => el("li", {},
        item.name, item.entity_id ? " · " + item.entity_id : "", item.option ? " → " + item.option : "")))
      : el("p", {}, "Nenhum."));
    const exact = response.exact_shortcuts ?? [];
    return el("div", {}, matches("Frases exatas",
      response.local_time_match ? [{name: "Hora local"}, ...exact] : exact),
      matches("Atalhos disponíveis para essa origem", response.eligible_shortcuts ?? []));
  }

  _previewTokens(data) {
    const rows = [["Usados na estimativa inicial", data.startup_tokens],
      ["Instruções", data.instruction_tokens], ["Inventário do Assist", data.assist_tokens]];
    if (this._profile.type === "realtime_relay") rows.push(
      ["Prompt do Echo na última sessão", data.echo_prompt_tokens],
      ["Ferramentas do Echo na última sessão", data.echo_tool_tokens]);
    return el("dl", {class: "numbers"}, rows.flatMap(([label, value], index) => [
      el("dt", {class: index === 0 ? "total" : ""}, label),
      el("dd", {class: index === 0 ? "total" : ""}, typeof value === "number"
        ? new Intl.NumberFormat("pt-BR").format(value) : (value ?? "—")),
    ]));
  }

  _relay() {
    const fields = this._draft.fields;
    const relayPath = this._profile.relay_path;
    const path = el("input", {readonly: true, "aria-label": "Caminho do relay"});
    path.value = relayPath ?? "";
    const copy = el("button", {type: "button", disabled: !relayPath, onclick: async () => {
      try {
        await navigator.clipboard.writeText(relayPath);
        this._message("Caminho copiado.");
      } catch {
        path.focus();
        path.select();
        this._message("O caminho está selecionado para copiar.");
      }
    }}, "Copiar caminho");
    const settings = fields.session_options ?? {};
    const set = (key, value) => this._update("session_options", {...this._draft.fields.session_options, [key]: value});
    const override = (label, key, choices) => field(label, selectControl(
      settings[key] ?? "inherit", [INHERIT, ...choices], (value) => set(key, value)));
    const list = el("datalist", {id: "realtime-models"},
      RELAY_MODELS.map((model) => el("option", {value: model})));
    return [
      region("Conexão do Echo", "No Echo, use o endereço wss do Home Assistant seguido do caminho abaixo.",
        el("div", {class: "grid"},
          field("Caminho do relay", path),
          pick("Dispositivo associado", fields.device_id, this._deviceChoices,
            (value) => this._update("device_id", value || null), "Sem dispositivo")),
        el("div", {class: "bar"}, copy),
        pick("Verbosidade", fields.verbosity ?? "instructions", [
          ["instructions", "Seguir as instruções"], ["low", "Curta"],
          ["medium", "Equilibrada"], ["high", "Detalhada"],
        ], (value) => this._update("verbosity", value))),
      region("Sessão de voz", "As configurações entram em vigor na próxima sessão.",
        el("div", {class: "grid"},
          editText("Modelo Realtime", settings.chat_model === "inherit" ? "" : settings.chat_model,
            (value) => set("chat_model", value || "inherit"),
            {list: "realtime-models", placeholder: "Usar configuração do Echo"}), list,
          override("Voz", "voice", RELAY_VOICES),
          editText("Velocidade da fala", settings.speed, (value) => set("speed", value === "" ? null : Number(value)),
            {type: "number", min: ".25", max: "1.5", step: ".01", placeholder: "Usar configuração do Echo"}),
          override("Esforço de raciocínio", "reasoning_effort", [
            ["minimal", "Mínimo"], ["low", "Baixo"], ["medium", "Médio"], ["high", "Alto"],
            ["xhigh", "Muito alto"],
          ]),
          override("Redução de ruído", "noise_reduction", [["off", "Desativada"],
            ["near_field", "Microfone próximo"], ["far_field", "Microfone distante"]]),
          override("Modelo de transcrição", "transcription_model", TRANSCRIBERS),
          editText("Idioma da transcrição", settings.transcription_language,
            (value) => set("transcription_language", value || null), {placeholder: "Ex.: pt-BR"}),
          editText("Palavras-chave da transcrição, uma por linha", settings.transcription_keywords,
            (value) => set("transcription_keywords", value || null), {multiline: true}))),
    ];
  }
}

if (!customElements.get("hass-openai-panel")) {
  customElements.define("hass-openai-panel", HassOpenAIPanel);
}
