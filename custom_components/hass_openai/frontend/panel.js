/**
 * Settings live in the Home Assistant theme and stay scoped to a selected agent.
 * Tabs expose editable fields and read-only previews. Saving only sends changed
 * settings and the revision from which the draft was derived.
 */

const TABS = [
  ["models", "Modelos e provedores"],
  ["voice", "Perfis de voz"],
  ["shortcuts", "Rotas"],
  ["permissions", "Permissões"],
  ["prompts", "Prompts"],
  ["inventory", "Inventário e tokens"],
  ["history", "Histórico"],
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
const PROFILE_NAMES = {
  conversation: "Conversa",
  ai_task_data: "Tarefas de IA",
  ai_task_evaluate: "Avaliação",
  stt: "Transcrição",
  tts: "Síntese de voz",
  realtime_relay: "Relay Realtime",
};
const TEXT_MODELS = ["gpt-6-luna", "gpt-6.2-sol", "gpt-6.2-astra", "gpt-5.4-mini", "gpt-4o-mini"];
const DEEPSEEK_MODELS = ["deepseek-flash", "deepseek-v4-pro"];
const DEEPSEEK_TRANSCRIBER = "deepseek-asr";
const DEEPSEEK_VOICES = ["stella", "tide"];
const SPEECH_MODELS = ["gpt-4o-mini-tts", "tts-1", "tts-1-hd", "gpt-realtime-2.1-mini", "gpt-realtime-2.1"];
const DRAFTS = new WeakMap();
const HISTORY_DATE = new Intl.DateTimeFormat("pt-BR", {dateStyle: "short", timeStyle: "medium"});
const HISTORY_PERCENT = new Intl.NumberFormat("pt-BR", {style: "percent", maximumFractionDigits: 1});
const HISTORY_TIME = new Intl.NumberFormat("pt-BR");
const HISTORY_CALLS = {triage: "Triagem", action: "Escolha da ação", prompt: "Perguntas do prompt"};
const HISTORY_STAGES = {
  received: "Pedido recebido",
  speaker: "Identificação de voz",
  speaker_exception: "Exceção por voz disponível",
  exact: "Rotas por frase exata",
  decisions_call: "Chamada ao Decisions",
  triage: "Triagem do Decisions",
  decision: "Classificação do grupo",
  action: "Execução da ação",
  prompt_questions: "Perguntas do prompt",
  llm: "Modelo principal",
  finished: "Resposta",
  error: "Erro no processamento",
};
const HISTORY_OUTCOMES = {
  matched: "Correspondência encontrada",
  recognized: "Voz reconhecida",
  unknown: "Voz desconhecida",
  no_match: "Sem correspondência",
  miss: "Sem correspondência",
  no_options: "Sem opções elegíveis",
  disabled: "Desativado",
  invalid: "Configuração inválida",
  skipped: "Etapa pulada",
  selected: "Opção selecionada",
  fallback: "Seguiu para conversa",
  handled: "Executado",
  started: "Iniciado",
  completed: "Concluído",
  unanswered: "Sem resposta",
  timeout: "Tempo limite atingido",
  error: "Falhou",
  cancelled: "Cancelado",
  ok: "Concluído",
};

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
  .surface > :is(.region, .disclosure) + :is(.region, .disclosure) { border-top: 1px solid var(--rule); }
  .region p, small { color: var(--muted); }
  .region h2 + p { margin-top: 4px; }
  .disclosure > summary {
    display: flex; align-items: center; justify-content: space-between;
    gap: 14px; min-height: 52px; padding: 12px 20px; cursor: pointer;
    list-style: none; overflow-wrap: anywhere;
  }
  .disclosure > summary::-webkit-details-marker { display: none; }
  .disclosure > summary::after {
    content: ""; flex: none; width: 8px; height: 8px; margin-inline-end: 3px;
    border: solid var(--muted); border-width: 0 2px 2px 0; transform: rotate(45deg);
  }
  .disclosure[open] > summary::after { transform: rotate(225deg); }
  .disclosure > summary:hover { background: var(--background); }
  .disclosure > summary:focus-visible { outline-offset: -3px; }
  .disclosure > .region { padding-top: 0; }
  .row-disclosure { border-top: 1px solid var(--rule); min-width: 0; }
  .row-disclosure > summary { padding: 6px 9px; min-height: 42px; }
  .row-disclosure .row { border: 0; padding: 5px 9px 14px; }
  .row-disclosure .row > .bar { justify-content: flex-end; }
  .row-description { display: block; }
  .row-description:empty, .row-disclosure[open] > summary .row-description { display: none; }
  .row-list.boxed { gap: 8px; }
  .settings-box {
    border: 1px solid color-mix(in srgb, var(--rule), var(--ink) 16%); border-radius: 9px;
    background: var(--surface); min-width: 0;
  }
  .settings-box > summary { border-radius: 8px; padding: 9px 12px; min-height: 44px; }
  .settings-box[open] { border-color: color-mix(in srgb, var(--rule), var(--accent) 40%); }
  .settings-box[open] > summary {
    border-radius: 8px 8px 0 0; border-bottom: 1px solid var(--rule);
    background: color-mix(in srgb, var(--surface), var(--accent) 8%);
  }
  .settings-box > summary > div { flex: 1; min-width: 0; }
  .settings-box[open] > summary .row-description:not(:empty) { display: block; }
  .settings-box > .row { padding: 11px 12px 12px; }
  .settings-box > .row > .bar { justify-content: flex-end; }
  .settings-group {
    display: grid; gap: 8px; min-width: 0; padding: 10px;
    border: 1px solid var(--rule); border-radius: 8px; background: var(--background);
  }
  .phrase-suggestions { display: grid; gap: 6px; margin: 0; padding: 0; list-style: none; }
  .phrase-suggestions li { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .phrase-suggestions li button { flex: none; }
  .settings-box .shortcut-detail-body > small { display: block; margin-top: 8px; }
  .shortcut-fields { display: grid; gap: 12px; min-width: 0; }
  .shortcut-overview strong { display: block; }
  .shortcut-overview p { max-width: none; }
  .shortcut-details { display: grid; gap: 8px; }
  .shortcut-details summary { justify-content: flex-start; padding: 8px 9px; }
  .shortcut-detail-label { flex: 1; }
  .shortcut-detail-label small { display: block; }
  .shortcut-detail-value { max-width: 48%; text-align: end; }
  .shortcut-detail-body { padding: 4px 9px 12px; }
  .prompt-region h2 { color: var(--accent); }
  .row {
    display: grid; gap: 12px; border-top: 1px solid var(--rule);
    padding-top: 14px; min-width: 0;
  }
  .row-list { display: grid; gap: 12px; }
  .grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 18px; }
  .bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  input, select, textarea, button { font: inherit; }
  input:not([type=checkbox]), select, textarea {
    display: block; width: 100%; min-width: 0; color: var(--ink);
    background: var(--surface); border: 1px solid var(--field-line);
    border-radius: 5px; padding: 9px 10px; min-height: 42px;
  }
  textarea { resize: vertical; min-height: 85px; }
  textarea.voice-prompt { field-sizing: content; }
  .prompt-editor {
    --gutter: 46px;
    --editor-bg: var(--primary-background-color, #f5f7f8);
    --editor-heading: #075e69;
    --editor-marker: #087178;
    --editor-keyword: #823796;
    --editor-string: #3c631b;
    min-width: 0; background: var(--editor-bg);
    border: 1px solid var(--field-line); border-radius: 8px;
  }
  :host([dark]) .prompt-editor {
    --editor-heading: #78e5e5;
    --editor-marker: #62e8dc;
    --editor-keyword: #e0a9ef;
    --editor-string: #b1e984;
  }
  .prompt-toolbar {
    display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap;
    gap: 6px 12px; padding: 9px 14px; background: var(--surface);
    border-bottom: 1px solid var(--rule);
    border-radius: 7px 7px 0 0;
  }
  .prompt-toolbar > label { font-weight: 650; }
  .prompt-toolbar .toggle { align-items: center; }
  .prompt-language {
    border: 1px solid var(--rule); border-radius: 5px; padding: 0 8px;
    color: var(--editor-marker); font-weight: 600;
  }
  .prompt-editor:focus-within { border-color: var(--accent); }
  .prompt-body { position: relative; }
  .prompt-body .prompt-code, .prompt-body textarea.prompt-input {
    width: 100%; margin: 0;
    border: 0; border-radius: 0; padding: 12px 14px 12px calc(var(--gutter) + 12px);
    font: 400 12px/19px ui-monospace, Consolas, monospace;
    font-variant-ligatures: none; font-kerning: none; letter-spacing: 0; tab-size: 4;
    text-align: start; text-indent: 0; text-transform: none; word-spacing: 0;
    scrollbar-width: thin;
    white-space: pre-wrap; overflow-wrap: break-word; word-break: normal;
  }
  .prompt-body[data-nowrap] .prompt-code, .prompt-body[data-nowrap] textarea.prompt-input {
    white-space: pre; overflow-wrap: normal; overflow-x: auto;
  }
  .prompt-code {
    min-height: calc(4lh + 24px); overflow: hidden;
    pointer-events: none; counter-reset: prompt-line;
  }
  .prompt-line { position: relative; min-height: 1lh; counter-increment: prompt-line; }
  .prompt-line::before {
    content: counter(prompt-line);
    position: absolute; inset-block: 0; left: calc(-1 * (var(--gutter) + 12px));
    transform: translateX(var(--prompt-scroll-x, 0px)); z-index: 1;
    width: var(--gutter); padding-inline-end: 9px; text-align: right;
    color: var(--muted); border-inline-end: 1px solid var(--rule); background: var(--editor-bg);
  }
  .prompt-heading { color: var(--editor-heading); }
  .prompt-marker { color: var(--editor-marker); }
  .prompt-keyword { color: var(--editor-keyword); }
  .prompt-string { color: var(--editor-string); }
  .prompt-body textarea.prompt-input {
    position: absolute; inset: 0; height: 100%; min-height: 0; overflow: hidden;
    resize: none; background: transparent; color: transparent; caret-color: var(--ink);
  }
  .prompt-input::selection { color: var(--ink); background: var(--rule); }
  .prompt-body textarea.prompt-input:focus-visible { outline: 1px solid var(--accent); outline-offset: -1px; }
  .prompt-suggestions {
    position: absolute; z-index: 2; width: min(370px, 100%); max-height: min(235px, 42vh);
    overflow: auto; padding: 4px; border: 1px solid var(--field-line); border-radius: 8px;
    background: var(--surface); box-shadow: 0 5px 18px #0003;
  }
  .prompt-suggestion { padding: 5px 9px; border-radius: 4px; cursor: pointer; }
  .prompt-suggestion[aria-selected="true"], .prompt-suggestion:hover { background: var(--rule); }
  .prompt-suggestion code, .prompt-suggestion small {
    display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  @media (forced-colors: active) {
    .prompt-code { visibility: hidden; }
    .prompt-body textarea.prompt-input { color: CanvasText; }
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
  .field > span, .field > label { font-weight: 600; }
  .toggle { display: flex; align-items: start; gap: 9px; width: fit-content; }
  .toggle input { width: 18px; height: 18px; margin: 2px 0; accent-color: var(--accent); flex: none; }
  .picker { display: grid; gap: 5px; }
  .picker button { min-height: 34px; padding: 3px 8px; font-weight: 400; overflow-wrap: anywhere; text-align: left; }
  .picker button:not(:disabled):hover { border-color: var(--error); }
  .device-search { position: relative; min-width: 0; }
  .device-search input { text-overflow: ellipsis; }
  .device-options {
    position: absolute; z-index: 3; inset: calc(100% + 4px) 0 auto;
    max-height: min(20rem, 42vh); overflow: auto; overscroll-behavior: contain;
    padding: 4px; border: 1px solid var(--field-line); border-radius: 8px;
    background: var(--surface); box-shadow: 0 5px 16px #0003;
  }
  .device-search[data-above] .device-options { inset: auto 0 calc(100% + 4px); }
  .device-option, .device-no-results { padding: 8px 9px; overflow-wrap: anywhere; }
  .device-option { border-radius: 4px; cursor: pointer; }
  .device-option[aria-selected="true"], .device-option:hover { background: var(--rule); }
  .device-no-results { color: var(--muted); }
  fieldset { border: 0; padding: 0; margin: 0; min-inline-size: 0; }
  .feedback { margin: 0 0 12px; min-height: 0; }
  .failure { color: var(--error); border: 1px solid currentColor; border-radius: 6px; padding: 9px 12px; }
  .feedback:empty, .result:empty { display: none; }
  .result { border-top: 1px solid var(--rule); padding-top: 12px; }
  .result ul { margin: 6px 0 12px; padding-inline-start: 20px; }
  .numbers { display: grid; grid-template-columns: 1fr auto; gap: 7px 16px; max-width: 52ch; }
  .numbers dd { text-align: right; font-variant-numeric: tabular-nums; }
  .numbers .total { font-weight: 650; }
  .token-limit { margin-top: 12px; padding: 10px 12px; border: 1px solid var(--rule); border-radius: 8px; }
  .token-limit strong { display: block; margin-bottom: 2px; }
  .footer {
    position: sticky; bottom: 0; display: flex; gap: 10px; justify-content: space-between;
    align-items: center; padding: 12px 0; background: var(--background);
  }
  .surface[aria-labelledby="tab-prompts"] + .footer { position: static; }
  .footer .status { color: var(--muted); }
  .history-limit { width: min(100%, 300px); }
  .history-header { display: flex; gap: 12px; align-items: center; justify-content: space-between; flex-wrap: wrap; }
  .history-list { display: grid; gap: 8px; }
  .history-summary { min-width: 0; display: grid; gap: 2px; }
  .history-summary strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .history-list > details[open] .history-summary strong { white-space: pre-wrap; }
  .history-details { display: grid; gap: 12px; padding: 12px; }
  .history-answer { border: 1px solid var(--rule); border-radius: 8px; padding: 9px 12px; }
  .history-answer dd, .history-call-instructions { white-space: pre-wrap; }
  .history-answer dt { color: var(--muted); }
  .history-trace { border: 1px solid var(--rule); border-radius: 8px; min-width: 0; }
  .history-trace h3 { padding: 8px 12px; border-bottom: 1px solid var(--rule); }
  .history-columns, .history-steps > li {
    display: grid; grid-template-columns: 24px minmax(0, 1fr) 106px 106px;
    column-gap: 8px; padding: 8px 12px;
  }
  .history-columns { color: var(--muted); font-size: 12px; text-align: end; }
  .history-columns :first-child { grid-column: 1 / 3; text-align: start; }
  .history-steps { list-style: none; margin: 0; padding: 0; }
  .history-steps > li { border-top: 1px solid var(--rule); align-items: start; }
  .history-index {
    display: grid; place-items: center; width: 20px; height: 20px; margin-block-start: 1px;
    border: 1px solid var(--rule); border-radius: 50%; font-size: 12px;
  }
  .history-time { text-align: end; color: var(--muted); white-space: nowrap; font-variant-numeric: tabular-nums; }
  .history-time small:first-child { display: none; }
  .history-call { grid-column: 2 / -1; margin-top: 8px; }
  .history-call > summary { min-height: 36px; padding: 6px 10px; font-weight: 600; }
  .history-call-body { display: grid; gap: 10px; padding: 10px; }
  .history-question + .history-question { padding-top: 8px; border-top: 1px solid var(--rule); }
  .history-question > * + * { margin-top: 4px; }
  .history-options { list-style: none; margin-bottom: 0; padding: 0; }
  .history-options li { display: flex; justify-content: space-between; gap: 10px; padding: 4px 6px; }
  .history-options li.selected { background: color-mix(in srgb, var(--surface), var(--accent) 12%); border-radius: 5px; }
  .history-options .history-time { flex: none; }
  .loading { border-radius: 6px; height: 22px; background: var(--rule); width: min(100%, 30ch); }
  @media (max-width: 740px) {
    .shortcut-fields .grid { grid-template-columns: 1fr; }
  }
  @media (max-width: 620px) {
    .shell { padding: 14px 12px 8px; }
    .header { padding: 7px 12px; }
    .grid { grid-template-columns: 1fr; }
    .history-columns { display: none; }
    .history-steps > li { grid-template-columns: 24px minmax(0, 1fr) minmax(0, 1fr); row-gap: 4px; }
    .history-step-copy { grid-column: 2 / 4; }
    .history-steps > li > .history-time { text-align: start; }
    .history-steps > li > .history-time:nth-child(3) { grid-column: 2; }
    .history-time small:first-child { display: block; }
    .region { padding: 15px; }
    .surface > .disclosure > summary { padding-inline: 15px; }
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

async function voiceSampleBase64(blob) {
  const context = new AudioContext();
  let decoded;
  try {
    decoded = await context.decodeAudioData(await blob.arrayBuffer());
  } finally {
    await context.close();
  }
  const rate = 16000;
  const frames = Math.min(8 * rate, Math.floor(decoded.duration * rate));
  if (frames < rate) throw new Error("Grave pelo menos um segundo de fala.");
  const offline = new OfflineAudioContext(1, frames, rate);
  const source = offline.createBufferSource();
  source.buffer = decoded;
  source.connect(offline.destination);
  source.start();
  const samples = (await offline.startRendering()).getChannelData(0);
  const wave = new Uint8Array(44 + frames * 2);
  const header = new DataView(wave.buffer);
  const ascii = (offset, text) => wave.set(new TextEncoder().encode(text), offset);
  ascii(0, "RIFF");
  header.setUint32(4, wave.length - 8, true);
  ascii(8, "WAVEfmt ");
  header.setUint32(16, 16, true);
  header.setUint16(20, 1, true);
  header.setUint16(22, 1, true);
  header.setUint32(24, rate, true);
  header.setUint32(28, rate * 2, true);
  header.setUint16(32, 2, true);
  header.setUint16(34, 16, true);
  ascii(36, "data");
  header.setUint32(40, frames * 2, true);
  for (let i = 0; i < frames; i++) {
    const value = Math.max(-1, Math.min(1, samples[i]));
    header.setInt16(44 + i * 2, Math.round(value * (value < 0 ? 32768 : 32767)), true);
  }
  let bytes = "";
  for (let offset = 0; offset < wave.length; offset += 8192) {
    bytes += String.fromCharCode(...wave.subarray(offset, offset + 8192));
  }
  return btoa(bytes);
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

const PROMPT_PART = /(^[ \t]*#{1,6}[ \t]+[^\n]*)|(\{\{[\s\S]*?\}\}|\{%[\s\S]*?%\}|\{#[\s\S]*?#\})/gm;
const JINJA_TOKEN = /(\{\{|\}\}|\{%[-+]?|[-+]?%\}|\{#|#\})|('(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")|\b(and|else|elif|endfor|endif|endmacro|endset|for|if|in|is|macro|none|not|or|set|true|false)\b/g;

function highlightPrompt(target, value) {
  const content = document.createDocumentFragment();
  let line = el("div", {class: "prompt-line"});
  content.append(line);
  const append = (text, style) => {
    text.split("\n").forEach((part, index) => {
      if (index) {
        line = el("div", {class: "prompt-line"});
        content.append(line);
      }
      if (part) line.append(style ? el("span", {class: style}, part) : part);
    });
  };
  let end = 0;
  for (const part of value.matchAll(PROMPT_PART)) {
    append(value.slice(end, part.index));
    end = part.index + part[0].length;
    if (part[1]) {
      append(part[0], "prompt-heading");
      continue;
    }
    let cursor = 0;
    for (const token of part[0].matchAll(JINJA_TOKEN)) {
      append(part[0].slice(cursor, token.index));
      append(token[0], token[1] ? "prompt-marker" : token[2] ? "prompt-string" : "prompt-keyword");
      cursor = token.index + token[0].length;
    }
    append(part[0].slice(cursor));
  }
  append(value.slice(end));
  target.replaceChildren(content);
}

const PROMPT_FUNCTIONS = [
  ["states", "Estado de uma entidade"],
  ["state_attr", "Atributo de uma entidade"],
  ["is_state", "Verifica o estado"],
  ["is_state_attr", "Verifica um atributo"],
  ["has_value", "Verifica se o estado está disponível"],
  ["now", "Data e hora locais"],
  ["utcnow", "Data e hora em UTC"],
  ["today_at", "Horário de hoje"],
  ["as_timestamp", "Converte para timestamp"],
  ["as_datetime", "Converte para data e hora"],
  ["expand", "Expande grupos de entidades"],
  ["area_id", "ID do cômodo"],
  ["area_name", "Nome do cômodo"],
  ["area_entities", "Entidades de um cômodo"],
  ["device_id", "ID do dispositivo"],
  ["device_entities", "Entidades de um dispositivo"],
  ["label_entities", "Entidades com um rótulo"],
  ["integration_entities", "Entidades de uma integração"],
];
const PROMPT_FILTERS = [
  ["round", "Arredonda um número"],
  ["int", "Converte para inteiro"],
  ["float", "Converte para decimal"],
  ["default", "Usa um valor padrão"],
  ["lower", "Texto em minúsculas"],
  ["upper", "Texto em maiúsculas"],
  ["trim", "Remove espaços nas pontas"],
  ["replace", "Substitui texto"],
  ["list", "Converte para lista"],
  ["count", "Conta itens"],
  ["join", "Junta itens em um texto"],
  ["map", "Transforma cada item"],
  ["selectattr", "Seleciona itens por atributo"],
  ["rejectattr", "Exclui itens por atributo"],
  ["sort", "Ordena itens"],
];

function promptCompletion(input, manual) {
  if (input.selectionStart !== input.selectionEnd) return null;
  const end = input.selectionStart;
  const before = input.value.slice(0, end);
  const after = input.value.slice(end);
  const opening = Math.max(before.lastIndexOf("{{"), before.lastIndexOf("{%"));
  const expression = opening > Math.max(before.lastIndexOf("}}"), before.lastIndexOf("%}"),
    before.lastIndexOf("{#")) ? before.slice(opening + 2) : null;
  const strings = expression?.match(/"(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?/g);
  const last = strings?.at(-1);
  const quote = last && !/^(["'])(?:\\.|(?!\1)[^\\])*\1$/.test(last) ? last[0] : "";
  const token = before.match(/[\w.]+$/)?.[0] ?? "";
  const beforeToken = expression?.slice(0, expression.length - (quote ? last.length : token.length)) ?? "";
  const inEntityArgument = /\b(?:states|state_attr|is_state|is_state_attr|has_value|expand)\(\s*$/;
  if (quote || /^\w+\./.test(token) || inEntityArgument.test(beforeToken)
      || (manual && expression === null)) {
    const query = quote ? last.slice(1) : token.replace(/^states\./, "");
    if (!query && !token && !manual && !inEntityArgument.test(beforeToken)) return null;
    const suffix = after.match(query.includes(".") ? /^\w*/ : /^(?:\w*\.)?\w*/)[0];
    const start = end - query.length;
    const needsQuotes = !quote && inEntityArgument.test(before.slice(0, start));
    return {query, kind: "entity", start, end: end + suffix.length, needsQuotes};
  }
  const filter = /\|\s*$/.test(beforeToken);
  if (expression === null || (!manual && !token && !filter)) return null;
  return {
    query: token,
    kind: filter ? "filter" : "function",
    start: end - token.length,
    end: end + after.match(/^\w*/)[0].length,
  };
}

function promptCaretRect(code, before) {
  const lines = before.split("\n");
  const line = code.children[lines.length - 1];
  let offset = lines.at(-1).length;
  const walker = document.createTreeWalker(line, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (offset <= node.length) {
      const range = document.createRange();
      range.setStart(node, offset);
      range.collapse(true);
      return range.getBoundingClientRect();
    }
    offset -= node.length;
  }
  return line.getBoundingClientRect();
}

const searchText = (value) => value.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");

function promptAutocomplete(input, code, body, getStates) {
  const list = el("div", {id: "prompt-suggestions", class: "prompt-suggestions",
    role: "listbox", "aria-label": "Sugestões para o prompt", hidden: true});
  body.append(list);
  let completion;
  let options = [];
  let active = 0;
  let suggestionCaret = 0;
  const atSuggestionCaret = () =>
    input.selectionStart === suggestionCaret && input.selectionEnd === suggestionCaret;

  const close = () => {
    list.hidden = true;
    input.removeAttribute("aria-activedescendant");
  };
  const select = (index) => {
    list.children[active]?.setAttribute("aria-selected", "false");
    active = index;
    const row = list.children[active];
    row.setAttribute("aria-selected", "true");
    input.setAttribute("aria-activedescendant", row.id);
    const top = row.offsetTop;
    const bottom = top + row.offsetHeight;
    if (top < list.scrollTop) list.scrollTop = top;
    else if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight;
  };
  const commit = (index) => {
    if (!atSuggestionCaret()) {
      close();
      return;
    }
    const {name} = options[index];
    const {start, end, kind, needsQuotes} = completion;
    const addParens = kind === "function" && !/^\s*\(/.test(input.value.slice(end));
    const text = addParens ? name + "()" : needsQuotes ? "'" + name + "'" : name;
    input.setRangeText(text, start, end);
    const caret = start + text.length - Number(addParens);
    input.setSelectionRange(caret, caret);
    input.dispatchEvent(new Event("input", {bubbles: true}));
    close();
  };
  const position = () => {
    if (list.hidden) return;
    const caret = promptCaretRect(code, input.value.slice(0, input.selectionStart));
    const bounds = body.getBoundingClientRect();
    const left = Math.max(0, Math.min(caret.left - bounds.left, bounds.width - list.offsetWidth));
    const height = list.offsetHeight;
    const above = caret.bottom + height > window.innerHeight && caret.top >= height;
    list.style.left = left + "px";
    list.style.top = ((above ? caret.top - height : caret.bottom) - bounds.top) + "px";
  };
  const refresh = (manual = false) => {
    completion = promptCompletion(input, manual);
    if (!completion) return close();
    suggestionCaret = input.selectionStart;
    const {kind, query} = completion;
    const key = searchText(query);
    const matches = (value) => searchText(value).includes(key);
    const candidates = kind === "entity"
      ? Object.entries(getStates()).map(([id, state]) => [id, state.attributes?.friendly_name ?? id])
      : kind === "filter" ? PROMPT_FILTERS : PROMPT_FUNCTIONS;
    options = candidates.filter(([name, detail]) => matches(name) || (kind === "entity" && matches(detail)))
      .sort(([a], [b]) => Number(b.startsWith(key)) - Number(a.startsWith(key)))
      .slice(0, 6).map(([name, detail]) => ({name, detail}));
    if (!options.length) return close();
    list.replaceChildren(...options.map(({name, detail}, index) =>
      el("div", {class: "prompt-suggestion", id: "prompt-suggestion-" + index, role: "option",
        "aria-selected": index === 0 ? "true" : "false",
        onpointerdown: (event) => event.preventDefault(), onclick: () => commit(index)},
      el("code", {}, kind === "function" ? name + "()" : name), el("small", {}, detail))));
    active = 0;
    list.hidden = false;
    list.scrollTop = 0;
    input.setAttribute("aria-activedescendant", list.children[0].id);
    position();
  };
  input.addEventListener("input", (event) => { if (!event.isComposing) refresh(); });
  input.addEventListener("compositionend", () => refresh());
  input.addEventListener("click", close);
  input.addEventListener("blur", close);
  input.addEventListener("selectionchange", () => {
    if (!atSuggestionCaret()) close();
  });
  input.addEventListener("scroll", position);
  input.addEventListener("keydown", (event) => {
    if (event.isComposing) return;
    if (event.ctrlKey && event.code === "Space") {
      event.preventDefault();
      refresh(true);
      return;
    }
    if (list.hidden) return;
    if (!atSuggestionCaret() || event.shiftKey || event.altKey || event.ctrlKey || event.metaKey) {
      close();
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const offset = event.key === "ArrowDown" ? 1 : -1;
      select((active + offset + options.length) % options.length);
    } else if (event.key === "Escape" || event.key === "Enter" || event.key === "Tab") {
      event.preventDefault();
      if (event.key === "Escape") close();
      else commit(active);
    } else if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
      close();
    }
  });
  return close;
}

function promptEditor(value, change, wrapped, changeWrap, getStates) {
  const code = el("div", {class: "prompt-code", "aria-hidden": "true"});
  const input = el("textarea", {
    class: "prompt-input", id: "prompt-input", spellcheck: "false",
    autocapitalize: "off", autocomplete: "off", "aria-autocomplete": "list",
    "aria-controls": "prompt-suggestions",
  });
  const body = el("div", {class: "prompt-body"}, code, input);
  const syncScroll = () => {
    code.scrollTop = input.scrollTop;
    code.scrollLeft = input.scrollLeft;
    code.style.setProperty("--prompt-scroll-x", `${code.scrollLeft}px`);
  };
  const setWrap = (enabled) => {
    input.wrap = enabled ? "soft" : "off";
    body.toggleAttribute("data-nowrap", !enabled);
    syncScroll();
  };
  input.value = value ?? "";
  highlightPrompt(code, input.value);
  setWrap(wrapped);
  input.addEventListener("scroll", syncScroll);
  input.addEventListener("input", () => {
    highlightPrompt(code, input.value);
    syncScroll();
    change(input.value);
  });
  const closeSuggestions = promptAutocomplete(input, code, body, getStates);
  return el("div", {class: "prompt-editor"},
    el("div", {class: "prompt-toolbar"}, el("label", {for: input.id}, "Prompt"),
      el("div", {class: "bar"}, toggle("Quebrar linhas", wrapped, (enabled) => {
        closeSuggestions();
        setWrap(enabled);
        changeWrap(enabled);
      }), el("span", {class: "prompt-language"}, "Jinja"))),
    body);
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

let deviceSearchId = 0;

function deviceSearch(value, choices, change,
  {placeholder, clearLabel, allowEmpty = true, entitySearch = false}) {
  const id = "device-options-" + ++deviceSearchId;
  const input = el("input", {
    id: id + "-input", type: "text", role: "combobox", placeholder, autocomplete: "off",
    "aria-autocomplete": "list", "aria-expanded": "false", "aria-controls": id,
  });
  const list = el("div", {class: "device-options", hidden: true});
  const options = el("div", {id, role: "listbox", "aria-label": entitySearch ? "Entidades" : "Dispositivos"});
  const empty = el("div", {class: "device-no-results", role: "status", hidden: true},
    entitySearch ? "Nenhuma entidade encontrada." : "Nenhum dispositivo encontrado.");
  const hint = el("div", {class: "device-no-results", hidden: true},
    entitySearch ? "Digite para filtrar mais entidades." : "Dispositivos de voz sugeridos. Digite para buscar em todos.");
  list.append(hint, options, empty);
  const control = el("div", {class: "device-search"}, input, list);
  const clearing = ["", clearLabel];
  let selected = value ?? "";
  let matches = [];
  let active = -1;
  let querying = false;
  let indexed;
  const reset = () => {
    input.value = choices.find(([key]) => key === selected)?.[1] ?? selected;
    input.title = input.value;
  };
  const close = () => {
    querying = false;
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    reset();
  };
  const choose = (index) => {
    selected = matches[index][0];
    close();
    change(selected);
  };
  const highlight = (index, scroll = false) => {
    options.children[active]?.setAttribute("aria-selected", "false");
    active = index;
    const row = options.children[index];
    if (!row) {
      input.removeAttribute("aria-activedescendant");
      return;
    }
    row.setAttribute("aria-selected", "true");
    input.setAttribute("aria-activedescendant", row.id);
    if (scroll) {
      const top = row.offsetTop;
      const bottom = top + row.offsetHeight;
      if (top < list.scrollTop) list.scrollTop = top;
      else if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight;
    }
  };
  const open = (query = "") => {
    const normalized = searchText(query).trim();
    const preferred = !normalized && choices.some(([, , voice]) => voice);
    if (normalized) {
      indexed ??= choices.map((choice) => ({
        choice, searchable: searchText(choice.slice(0, 2).join(" ")),
      }));
      const terms = normalized.split(/\s+/);
      matches = indexed.filter(({searchable}) => terms.every((term) => searchable.includes(term)))
        .map(({choice}) => choice);
    } else {
      matches = preferred ? choices.filter(([key, , voice]) => voice || key === selected) : [...choices];
    }
    hint.hidden = !preferred || matches.length === choices.length;
    if (entitySearch && matches.length > 75) {
      matches = matches.slice(0, 75);
      hint.hidden = false;
    }
    if (!query && allowEmpty && selected) matches.unshift(clearing);
    options.replaceChildren(...matches.map(([, label], index) =>
      el("div", {id: id + "-" + index, class: "device-option", role: "option",
        "aria-selected": "false", onpointerdown: (event) => event.preventDefault(),
        onclick: () => choose(index)}, label)));
    empty.hidden = Boolean(matches.length);
    list.hidden = false;
    list.scrollTop = 0;
    input.setAttribute("aria-expanded", "true");
    const bounds = control.getBoundingClientRect();
    control.toggleAttribute("data-above", bounds.bottom + list.offsetHeight > window.innerHeight
      && bounds.top > window.innerHeight - bounds.bottom);
    active = -1;
    highlight(query && matches.length ? 0 : matches.findIndex(([key]) => key === selected), !query);
  };
  reset();
  input.addEventListener("focus", () => {
    input.select();
    open();
  });
  input.addEventListener("click", () => {
    if (!querying) input.select();
    if (list.hidden) {
      open();
    }
  });
  input.addEventListener("input", () => {
    querying = true;
    open(input.value);
  });
  input.addEventListener("blur", close);
  input.addEventListener("keydown", (event) => {
    if (event.isComposing || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (list.hidden) {
        input.select();
        open();
      }
      if (!matches.length) return;
      const next = event.key === "ArrowDown" ? active + 1 : active < 0 ? matches.length - 1 : active - 1;
      highlight(Math.max(0, Math.min(next, matches.length - 1)), true);
    } else if (!list.hidden && event.key === "Enter" && active >= 0) {
      event.preventDefault();
      choose(active);
    } else if (!list.hidden && event.key === "Escape") {
      event.preventDefault();
      close();
      input.select();
    }
  });
  return control;
}

function deviceField(label, control) {
  return el("div", {class: "field"},
    el("label", {for: control.firstElementChild.id}, label), control);
}

function pickDevice(label, value, choices, change, clearLabel = "Limpar seleção") {
  return deviceField(label, deviceSearch(value, choices, change,
    {placeholder: "Pesquisar dispositivo…", clearLabel}));
}

function pickMany(label, values, choices, change, search = false) {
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
          group.querySelector("select, input")?.focus();
        },
      }, name + " ×"));
    });
    const createControl = search ? deviceSearch : selectControl;
    const control = createControl("", choices.filter(([id]) => !selectedSet.has(id)), (id) => {
      if (!id) return;
      const next = [...selected, id];
      change(next);
      render(next);
      group.querySelector("select, input")?.focus();
    }, search ? {placeholder: search === "entity" ? "Pesquisar entidade…" : "Pesquisar dispositivo…",
      allowEmpty: false, entitySearch: search === "entity"} : {placeholder: "Adicionar"});
    group.replaceChildren(search ? deviceField(label, control) : field(label, control), deck);
  };
  render(values ?? []);
  return group;
}

function namedChoices(items, byArea) {
  return items.map((item) => {
    const area = byArea?.get(item.area_id);
    const name = item.name === item.id ? null : item.name;
    const note = item.eligible === false ? "vínculo fora do filtro" : null;
    return [item.id, [name, area, item.entity_id, item.id, note].filter(Boolean).join(" · "),
      item.voice_source];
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
    this._openSections = new Map();
    this._profiles = [];
    this._previewSerial = 0;
    this._actionCatalogSerial = 0;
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
    this._syncVoiceSelector();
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
    this._stopSpeakerRecording?.();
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
          voiceProfileEntityId: entry.voice_profile_entity_id,
        })));
      this._providers = result.providers ?? [];
      const areas = result.areas ?? [];
      this._areaChoices = namedChoices(areas);
      this._deviceAreas = new Map((result.devices ?? []).map(({id, area_id}) => [id, area_id]));
      this._deviceChoices = namedChoices(result.devices ?? [],
        new Map(areas.map(({id, name}) => [id, name])));
      this._entities = result.entities ?? [];
      const url = new URLSearchParams(window.location.search);
      const voiceProfile = url.get("tab") === "voice"
        ? this._profiles.find((item) => item.type === "tts" && item.id === url.get("subentry_id"))
          ?? this._profiles.find((item) => item.type === "tts")
        : null;
      const profile = this._profiles.find((item) => item.id === this._profile?.id)
        ?? voiceProfile ?? this._profiles.find((item) => item.type === "conversation") ?? this._profiles[0];
      this._message("");
      if (profile) this._selectProfile(profile, profile === voiceProfile ? "voice" : this._tab);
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
    if (tab === "models") return true;
    if (tab === "voice") return profile.type === "tts";
    if (["shortcuts", "permissions", "history"].includes(tab)) return profile.type === "conversation";
    if (tab === "relay") return profile.type === "realtime_relay";
    return ["conversation", "realtime_relay"].includes(profile.type);
  }

  _selectProfile(profile, tab = this._tab) {
    if (!profile || this._saving) return;
    this._profile = profile;
    this._tab = this._eligibleForTab(profile, tab) ? tab
      : this._eligibleForTab(profile, "prompts") ? "prompts" : "models";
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
    const eligible = (item) => this._eligibleForTab(item, tab);
    const profile = this._eligibleForTab(this._profile, tab) ? this._profile
      : this._profiles.find((item) => item.entryId === this._profile.entryId && eligible(item))
        ?? this._profiles.find(eligible);
    if (profile) this._selectProfile(profile, tab);
    else {
      this._tab = tab;
      this._render();
    }
    this._tabs.querySelector("[aria-selected=true]")?.focus();
  }

  _render() {
    this._stopSpeakerRecording?.();
    ++this._previewSerial;
    ++this._actionCatalogSerial;
    this._previewArea = null;
    this._actionCatalogArea = null;
    this._voiceSelector = null;
    this._invalidatePhraseCatalog = null;
    const profile = this._profile;
    const choices = this._profiles.map((item) => [
      item.id,
      item.title + " · " + (PROFILE_NAMES[item.type] ?? item.type)
        + (this._profiles.some((other) => other.entryId !== item.entryId) ? " · " + item.entryTitle : ""),
    ]);
    this._scope.replaceChildren(field("Configuração selecionada",
      selectControl(profile.id, choices, (id) =>
        this._selectProfile(this._profiles.find((item) => item.id === id)))));
    const tabs = TABS.filter(([key]) => {
      if (key === "voice") return this._profiles.some((item) => item.type === "tts");
      if (key === "permissions") return this._eligibleForTab(profile, key);
      if (["conversation", "realtime_relay"].includes(profile.type)) {
        return key !== "history" || profile.type === "conversation";
      }
      return this._eligibleForTab(profile, key);
    });
    this._tabs.replaceChildren(...tabs.map(([key, label], index) => el("button", {
      type: "button", class: "tab", role: "tab", id: "tab-" + key,
      "aria-selected": String(key === this._tab), "aria-controls": "panel-content",
      tabindex: key === this._tab ? 0 : -1,
      onclick: () => this._showTab(key),
      onkeydown: (event) => {
        const offset = {ArrowRight: 1, ArrowLeft: -1}[event.key];
        const target = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
          : offset ? (index + offset + tabs.length) % tabs.length : null;
        if (target !== null) {
          event.preventDefault();
          this._showTab(tabs[target][0]);
        }
      },
    }, label)));
    this._content.setAttribute("aria-labelledby", "tab-" + this._tab);
    this._content.replaceChildren(...this._tabContent());
    this._syncVoiceSelector();
    this._renderFooter();
  }

  _tabContent() {
    if (!this._eligibleForTab(this._profile, this._tab)) {
      return [region(this._tab === "relay" ? "Nenhum Relay Realtime configurado" : "Nenhum agente de conversa configurado",
        "Adicione a configuração em Dispositivos e serviços.")];
    }
    if (this._tab === "models") return this._models();
    if (this._tab === "voice") return this._voiceSettings();
    if (this._tab === "shortcuts") return this._shortcuts();
    if (this._tab === "permissions") return this._controlPolicy();
    if (this._tab === "prompts") return this._prompts();
    if (this._tab === "inventory") return this._inventory();
    if (this._tab === "history") return this._history();
    return this._relay();
  }

  _models() {
    const profile = this._profile;
    const fields = this._draft.fields;
    const owner = this._providers.find(({id}) => id === profile.entryId);
    const audio = ["stt", "tts"].includes(profile.type);
    const elevenlabs = audio && profile.audio_provider === "elevenlabs";
    const relay = profile.type === "realtime_relay";
    const decisionsProfile = profile.type === "ai_task_evaluate";
    const conversation = profile.type === "conversation";
    const supportsDecisions = (provider) => provider?.decisions || provider?.deepseek;
    const supportsModel = (provider) => {
      if (!provider) return false;
      if (relay) return provider?.official;
      if (elevenlabs) return provider?.elevenlabs;
      if (decisionsProfile) return supportsDecisions(provider);
      return true;
    };
    const connection = (id) => this._providers.find((provider) => provider.id === id);
    const providerLabel = (provider) => {
      const peers = this._providers.filter(({title}) => title === provider.title);
      return peers.length > 1 ? `${provider.title} · ${provider.id.slice(-6)}` : provider.title;
    };

    const feature = (title, help, {providerKey, modelKey, supports, models, modelHint, guidance}) => {
      const storedModel = () => relay ? fields.session_options?.chat_model : fields[modelKey];
      const setModel = (value) => {
        if (relay) this._update("session_options", {...fields.session_options, chat_model: value || "inherit"});
        else this._update(modelKey, value || null);
      };
      const options = this._providers.filter(supports).map((provider) => [provider.id, providerLabel(provider)]);
      const list = el("datalist", {id: `model-choices-${modelKey}`});
      const note = el("p");
      const model = editText("Modelo", storedModel() === "inherit" ? "" : storedModel(), setModel, {
        list: list.id, help: "Escolha uma sugestão ou informe o ID do modelo.",
      });
      const input = model.querySelector("input");
      const label = model.querySelector("span");
      const modelHelp = model.querySelector("small");
      const refresh = () => {
        const providerId = fields[providerKey];
        const provider = providerId ? connection(providerId) : owner;
        list.replaceChildren(...[...new Set(models(provider))].map((id) => el("option", {value: id})));
        input.placeholder = modelHint(provider);
        label.textContent = provider?.deepseek && !elevenlabs && profile.type === "tts" ? "Voz padrão"
          : modelKey === "decisions_model" ? "Modelo do Decisions" : "Modelo";
        input.readOnly = Boolean(provider?.deepseek && !elevenlabs && profile.type === "stt");
        if (input.readOnly) input.value = DEEPSEEK_TRANSCRIBER;
        modelHelp.hidden = input.readOnly;
        note.textContent = (provider || providerId) && !supports(provider)
          ? "Selecione uma conexão compatível com este recurso."
          : guidance(provider);
        note.hidden = !note.textContent;
      };
      const select = selectControl(fields[providerKey], options, (id) => {
        const previous = fields[providerKey] ? connection(fields[providerKey]) : owner;
        const provider = id ? connection(id) : owner;
        const current = storedModel();
        this._update(providerKey, id || null);
        if (!relay && !elevenlabs && provider?.deepseek !== previous?.deepseek) {
          if (provider?.deepseek && (audio || !current || current === modelHint(previous))) {
            const value = modelHint(provider);
            setModel(value);
            input.value = value;
          } else if (previous?.deepseek && (audio || (provider?.official && current === DEEPSEEK_MODELS[0]))) {
            setModel("");
            input.value = "";
          }
        }
        refresh();
      }, {placeholder: `Usar conexão do perfil · ${profile.entryTitle}`});
      refresh();
      return region(title, help, el("div", {class: "grid"}, field("Conexão", select), model), list, note);
    };
    const modelChoices = (provider) => {
      if (relay) return RELAY_MODELS;
      if (decisionsProfile) return provider?.deepseek ? DEEPSEEK_MODELS : [profile.default_model].filter(Boolean);
      if (elevenlabs) return profile.type === "stt" ? ["scribe_v3", "scribe_v2"] : ["eleven_multilingual_v2", "eleven_flash_v2_5", "eleven_turbo_v2_5"];
      if (audio) {
        if (provider?.deepseek) return profile.type === "stt" ? [DEEPSEEK_TRANSCRIBER] : DEEPSEEK_VOICES;
        const known = profile.type === "stt" ? [...TRANSCRIBERS, "whisper-1"] : SPEECH_MODELS;
        if (provider?.official) return known;
        return provider?.models?.length ? provider.models : known.filter((id) => !id.startsWith("gpt-realtime") || profile.type === "stt");
      }
      if (provider?.deepseek) return [...DEEPSEEK_MODELS, ...(provider.models ?? [])];
      return provider?.official || !provider?.models?.length ? TEXT_MODELS : provider.models;
    };
    const guidance = (provider) => {
      if (relay) return "";
      if (provider?.deepseek && !elevenlabs && profile.type === "tts") return "A síntese do DeepSeek aceita as vozes Stella e Tide. O suporte a português não é documentado.";
      if (provider?.deepseek && !elevenlabs && profile.type === "stt") return "O DeepSeek usa um único modelo de transcrição.";
      if (provider?.deepseek && decisionsProfile) return "O DeepSeek faz a avaliação por texto e estima a confiança das respostas.";
      if (audio && !elevenlabs && !provider?.official) return profile.type === "tts"
        ? "A conexão precisa oferecer síntese de voz compatível. Para síntese Realtime, selecione a OpenAI."
        : "A conexão precisa oferecer uma API de transcrição compatível.";
      if (!audio && provider?.protocol === "chat_completions") return "Chat Completions aceita texto e ferramentas do Home Assistant. Busca na web e interpretador de código da API Responses não se aplicam a essa conexão.";
      return "";
    };
    const primary = feature(conversation ? "Modelo principal" : PROFILE_NAMES[profile.type],
      elevenlabs ? "Conexão usada pelo ElevenLabs. O provedor de áudio e a voz ficam nas opções do perfil em Dispositivos e serviços." : null, {
        providerKey: "provider_entry", modelKey: "chat_model",
        supports: supportsModel, models: modelChoices,
        modelHint: (provider) => {
          if (relay) return "Usar configuração do Echo";
          if (provider?.deepseek && !elevenlabs) {
            if (profile.type === "stt") return DEEPSEEK_TRANSCRIBER;
            if (profile.type === "tts") return DEEPSEEK_VOICES[0];
            return DEEPSEEK_MODELS[0];
          }
          return profile.default_model ?? "";
        },
        guidance,
      });
    return [
      primary,
      profile.type === "stt" ? this._speakerEnrollment(profile) : null,
      conversation ? feature("Decisions", "Conexão usada na triagem, na escolha das ações e nas perguntas do prompt.", {
        providerKey: "decisions_provider_entry", modelKey: "decisions_model",
        supports: supportsDecisions,
        models: (provider) => provider?.deepseek ? DEEPSEEK_MODELS : [profile.default_decisions_model].filter(Boolean),
        modelHint: (provider) => provider?.deepseek ? DEEPSEEK_MODELS[0] : profile.default_decisions_model ?? "",
        guidance: (provider) => provider?.deepseek ? "O DeepSeek classifica o pedido por texto e estima os percentuais de confiança." : "",
      }) : null,
      region("Conexões disponíveis", "Adicione ou edite conexões e chaves em Dispositivos e serviços.",
        el("a", {href: "/config/integrations/integration/hass_openai"}, "Gerenciar conexões")),
    ].filter(Boolean);
  }

  _speakerEnrollment(profile) {
    if (!profile.speaker_id_configured) {
      return region("Vozes cadastradas", "Configure o Assist Speaker ID no perfil de transcrição para cadastrar vozes.",
        el("a", {href: "/config/integrations/integration/hass_openai"}, "Abrir a integração"));
    }
    const request = {entry_id: profile.entryId, subentry_id: profile.id};
    const list = el("div", {"aria-live": "polite"});
    const listStatus = el("div", {role: "status", tabindex: -1});
    const voiceRecording = (command, label, voiceName, deletable = false) => {
      const message = el("div", {role: "status"});
      const listen = el("button", {type: "button", "aria-label": `Ouvir amostra de ${voiceName}`,
        onclick: async () => {
          listen.disabled = true;
          if (remove) remove.disabled = true;
          message.replaceChildren("Carregando áudio…");
          try {
            const {recording} = await this._hass.callWS(command);
            if (!message.isConnected) return;
            const player = el("audio", {controls: true, src: `data:audio/wav;base64,${recording}`});
            message.replaceChildren(player);
            listen.hidden = true;
            await player.play().catch(() => {});
          } catch (error) {
            message.replaceChildren(formError(error, "Não consegui carregar esta gravação."));
          } finally {
            listen.disabled = false;
            if (remove) remove.disabled = false;
          }
        }},
      "Ouvir");
      const remove = deletable ? el("button", {type: "button",
        onclick: async () => {
          if (!window.confirm("Apagar o áudio guardado para reprodução? O cadastro da voz conserva a amostra.")) return;
          listen.disabled = remove.disabled = true;
          try {
            await this._hass.callWS({...command, delete: true});
            if (list.isConnected) await load();
          } catch (error) {
            message.append(el("p", {class: "failure"}, formError(error, "Não consegui apagar o áudio.")));
          } finally {
            listen.disabled = remove.disabled = false;
          }
        }},
      "Apagar áudio") : null;
      return el("li", {}, el("span", {}, label),
        el("div", {class: "bar"}, listen, remove), message);
    };
    const enrolledVoice = (voice, playbackLimit) => {
      const command = {type: "hass_openai/panel/voice_samples", ...request, speaker_id: voice.id};
      const samples = el("div", {"aria-live": "polite"});
      const sampleStatus = el("div", {role: "status"});
      const summary = el("summary");
      const recordingCount = el("p");
      const updateCounts = (count, recordings) => {
        summary.textContent = Number.isInteger(count)
          ? `${voice.name} · ${count} ${count === 1 ? "amostra" : "amostras"}` : voice.name;
        recordingCount.hidden = !Number.isInteger(recordings);
        if (!recordingCount.hidden) recordingCount.textContent = recordings === 1
          ? "1 gravação no identificador." : `${recordings} gravações no identificador.`;
      };
      updateCounts(voice.samples, voice.stored_recordings);
      let deleting = false;
      let cancelPending;
      const deleteButton = (index) => {
        const person = index === undefined;
        const label = person ? "Excluir voz" : "Excluir amostra";
        const message = el("div", {role: "status"});
        const confirmation = el("div", {hidden: true});
        const dismiss = () => {
          confirmation.hidden = true;
          button.setAttribute("aria-expanded", "false");
          cancelPending = null;
        };
        const button = el("button", {type: "button", "aria-label": person
          ? `Excluir voz de ${voice.name}` : `Excluir amostra ${index + 1} de ${voice.name}`, "aria-expanded": "false",
        onclick: () => {
          if (deleting || !confirmation.hidden) return;
          cancelPending?.();
          cancelPending = dismiss;
          message.replaceChildren();
          confirmation.hidden = false;
          button.setAttribute("aria-expanded", "true");
          cancel.focus();
        }}, label);
        const cancel = el("button", {type: "button", onclick: () => { dismiss(); button.focus(); }}, "Cancelar");
        const confirm = el("button", {type: "button", onclick: async () => {
          if (deleting) return;
          dismiss();
          deleting = button.disabled = true;
          message.textContent = person ? "Excluindo a voz…" : "Excluindo a amostra…";
          try {
            const result = await this._hass.callWS({type: "hass_openai/panel/delete_voice", ...request,
              speaker_id: voice.id, ...(person ? {} : {index})});
            if (person) {
              listStatus.textContent = result?.playback_cleanup_saved === false
                ? "Voz excluída. Não consegui apagar as cópias de áudio do painel."
                : "Voz excluída.";
              if (list.isConnected) {
                await load();
                listStatus.focus();
              }
            } else {
              sampleStatus.textContent = "Amostra excluída do identificador.";
              if (details.isConnected) {
                details.open = true;
                updateCounts(null, null);
                await loadSamples();
                summary.focus();
              }
            }
          } catch (error) {
            message.replaceChildren(el("p", {class: "failure"}, formError(error, person
              ? "Não consegui excluir a voz." : "Não consegui excluir a amostra.")));
          } finally {
            deleting = button.disabled = false;
            if (button.isConnected) button.focus();
          }
        }}, "Confirmar exclusão");
        confirmation.append(el("p", {}, person
          ? `Excluir o cadastro de ${voice.name} e todas as suas amostras no Assist Speaker ID?`
          : `Excluir a amostra ${index + 1} de ${voice.name} no Assist Speaker ID?`),
        el("div", {class: "bar"}, cancel, confirm));
        return el("div", {}, button, confirmation, message);
      };
      const recordings = voice.local_recordings ?? voice.recordings ?? [];
      const local = () => recordings.length ? el("details", {class: "disclosure"},
        el("summary", {}, "Cópias de áudio do painel"),
        el("p", {}, Number.isInteger(playbackLimit)
          ? `O painel guarda até ${playbackLimit} cópias para ouvir. A lista de amostras cadastradas fica no identificador.`
          : "A lista de amostras cadastradas fica no identificador."),
        el("ul", {}, recordings.map(({id, at}) => {
          const date = new Date(at);
          return voiceRecording(
            {type: "hass_openai/panel/voice_recording", ...request, recording_id: id},
            Number.isNaN(date.getTime()) ? at : HISTORY_DATE.format(date), voice.name, true);
        }))) : null;
      const details = el("details", {class: "disclosure"},
        summary, recordingCount, sampleStatus, samples, el("div", {class: "bar"}, deleteButton()));
      const loadSamples = async () => {
        samples.replaceChildren("Carregando amostras…");
        const fallback = (message) => samples.replaceChildren(el("div", {}, message, local(),
          el("button", {type: "button", onclick: () => void loadSamples()}, "Tentar novamente")));
        try {
          const {samples: rows} = await this._hass.callWS(command);
          if (!details.isConnected) return;
          if (rows === null) {
            fallback(el("p", {}, "Atualize o Assist Speaker ID para consultar as amostras cadastradas."));
          } else {
            updateCounts(rows.length, rows.filter((row) => row.has_audio).length);
            samples.replaceChildren(rows.length ? el("ul", {}, rows.map((sample) => {
              const duration = sample.speech_seconds;
              const label = [`Amostra ${sample.index + 1}`, Number.isFinite(duration)
                ? `${duration.toLocaleString("pt-BR", {maximumFractionDigits: 1})} s de fala` : null]
                .filter(Boolean).join(" · ");
              const row = sample.has_audio
                ? voiceRecording({...command, index: sample.index}, label, voice.name)
                : el("li", {}, label, " · Sem áudio guardado");
              row.append(deleteButton(sample.index));
              return row;
            })) : el("p", {}, "Nenhuma amostra cadastrada."));
          }
        } catch (error) {
          fallback(el("p", {class: "failure"}, formError(error, "Erro ao carregar as amostras.")));
        }
      };
      details.addEventListener("toggle", () => {
        if (details.open && !samples.hasChildNodes()) void loadSamples();
      });
      return el("li", {}, details);
    };
    const load = async () => {
      try {
        const {voices, playback_limit} = await this._hass.callWS({type: "hass_openai/panel/voices", ...request});
        if (!list.isConnected) return;
        list.replaceChildren(voices.length ? el("ul", {}, voices.map((voice) => enrolledVoice(voice, playback_limit)))
          : el("p", {}, "Nenhuma voz cadastrada."));
      } catch (error) {
        list.replaceChildren(el("p", {class: "failure"}, formError(error, "Erro ao carregar as vozes.")),
          el("button", {type: "button", onclick: () => void load()}, "Tentar novamente"));
      }
    };
    const name = el("input", {type: "text", maxlength: 80, autocomplete: "off"});
    const status = el("p", {role: "status"});
    const preview = el("div", {});
    let recording;
    let stop;
    const save = el("button", {type: "button", class: "primary", disabled: true, onclick: async () => {
      if (!recording || !name.value.trim()) return;
      save.disabled = record.disabled = true;
      status.textContent = "Cadastrando a amostra…";
      try {
        const result = await this._hass.callWS({type: "hass_openai/panel/enroll_voice", ...request,
          name: name.value, recording});
        recording = undefined;
        preview.replaceChildren();
        status.textContent = result?.playback_saved === false
          ? "Amostra cadastrada. Não consegui guardar o áudio para reprodução." : "Amostra cadastrada.";
        await load();
      } catch (error) {
        status.textContent = formError(error, "Não foi possível cadastrar a amostra.");
      } finally {
        record.disabled = false;
        syncSave();
      }
    }}, "Cadastrar amostra");
    const syncSave = () => { save.disabled = !recording || !name.value.trim() || record.disabled; };
    name.addEventListener("input", syncSave);
    const record = el("button", {type: "button", onclick: async () => {
      if (stop) {
        stop();
        return;
      }
      recording = undefined;
      preview.replaceChildren();
      record.disabled = true;
      syncSave();
      let stream;
      try {
        if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
          throw new Error("O microfone requer um navegador compatível e acesso por HTTPS.");
        }
        stream = await navigator.mediaDevices.getUserMedia({audio: true});
        if (!record.isConnected) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }
        const recorder = new MediaRecorder(stream);
        const chunks = [];
        let timer;
        const release = () => {
          clearTimeout(timer);
          stream.getTracks().forEach((track) => track.stop());
          stop = undefined;
          if (this._stopSpeakerRecording === release) this._stopSpeakerRecording = null;
        };
        stop = () => { if (recorder.state === "recording") recorder.stop(); };
        this._stopSpeakerRecording = release;
        recorder.addEventListener("dataavailable", ({data}) => chunks.push(data));
        recorder.addEventListener("error", () => {
          release();
          status.textContent = "Não consegui gravar o áudio.";
          record.textContent = "Gravar amostra";
          record.disabled = false;
          syncSave();
        }, {once: true});
        recorder.addEventListener("stop", async () => {
          release();
          if (!record.isConnected) return;
          record.disabled = true;
          record.textContent = "Gravar novamente";
          try {
            recording = await voiceSampleBase64(new Blob(chunks, {type: recorder.mimeType}));
            preview.replaceChildren(el("audio", {controls: true, src: `data:audio/wav;base64,${recording}`}));
            status.textContent = "Confira a gravação e cadastre a amostra.";
          } catch (error) {
            status.textContent = formError(error, "Não foi possível ler a gravação.");
          } finally {
            record.disabled = false;
            syncSave();
          }
        }, {once: true});
        recorder.start();
        timer = setTimeout(stop, 8000);
        status.textContent = "Gravando… fale naturalmente.";
        record.textContent = "Parar gravação";
        record.disabled = false;
      } catch (error) {
        this._stopSpeakerRecording?.();
        stream?.getTracks().forEach((track) => track.stop());
        status.textContent = error?.name === "NotAllowedError"
          ? "Autorize o microfone no navegador para gravar."
          : formError(error, "Não consegui abrir o microfone.");
        record.disabled = false;
        syncSave();
      }
    }}, "Gravar amostra");
    queueMicrotask(() => { if (list.isConnected) void load(); });
    return region("Vozes cadastradas",
      "Grave manualmente até 8 segundos. Use o mesmo nome para adicionar outras amostras à pessoa.",
      listStatus, list, field("Nome da pessoa", name),
      el("div", {class: "bar"}, record, save), preview, status);
  }

  _voiceSettings() {
    const fields = this._draft.fields;
    const profiles = this._rowList(
      () => fields.voice_profiles ?? [],
      (rows) => this._update("voice_profiles", rows),
      {title: "Novo perfil", removeLabel: "Remover perfil", fields: () => ({
        id: Array.from(crypto.getRandomValues(new Uint32Array(4)),
          (part) => part.toString(16).padStart(8, "0")).join(""),
        name: "", prompt: "",
      })},
      (row, change) => [
        editText("Nome do perfil", row.name, (value) => change("name", value), {"data-voice-name": true}),
        editText("Instruções do perfil", row.prompt, (value) => change("prompt", value), {
          multiline: true, className: "voice-prompt", "data-voice-prompt": true,
          placeholder: "Use sotaque gaúcho e prefira ‘tu’ a ‘você’.",
        }),
      ], "Adicionar perfil de voz");
    this._voiceSelector = {
      entityId: this._profile.voiceProfileEntityId,
      container: el("div", {"aria-live": "polite"}),
    };
    return [
      region("Perfil ativo", "Vale para a conversa e para a síntese compatível desta conexão.",
        this._voiceSelector.container),
      region("Prompt de síntese",
        "Defina como este sintetizador deve falar. O prompt é aplicado em modelos OpenAI que aceitam instruções, incluindo Realtime.",
        editText("Instruções de síntese", fields.prompt, (value) => this._update("prompt", value), {
          multiline: true, className: "voice-prompt", placeholder: "Fale com calma e faça pausas curtas.",
        })),
      region("Perfis cadastrados",
        "Use o perfil para definir sotaque, pronúncia e vocabulário.",
        profiles),
    ];
  }

  _syncVoiceSelector() {
    const selector = this._voiceSelector;
    if (!selector) return;
    const {entityId, container} = selector;
    const state = this._hass?.states?.[entityId];
    if (container.hasChildNodes() && selector.lastState === state) return;
    selector.lastState = state;
    const options = state?.attributes?.options;
    if (!options?.includes(state.state)) {
      container.replaceChildren(el("p", {}, "A entidade de seleção do perfil está indisponível."));
      return;
    }
    const control = selectControl(state.state, options.map((option) => [option, option]), async (option) => {
      control.disabled = true;
      try {
        await this._hass.callService("select", "select_option", {entity_id: entityId, option});
      } catch (error) {
        control.value = this._hass.states?.[entityId]?.state ?? state.state;
        this._message(formError(error, "Não foi possível trocar o perfil ativo."), true);
      } finally {
        control.disabled = false;
      }
    });
    container.replaceChildren(field("Perfil de voz", control));
  }

  _update(key, value) {
    this._draft.fields[key] = value;
    this._invalidatePreview();
    const affectsRoutes = ["conversation_shortcuts", "conversation_routes", "device_control", "origin_control_policy"].includes(key);
    if (affectsRoutes) this._invalidatePhraseCatalog?.();
    if (affectsRoutes || key === "expanded_decisions") this._invalidateActionCatalog();
    this._renderFooter();
  }

  _invalidatePreview() {
    ++this._previewSerial;
    if (this._previewArea?.childElementCount) {
      this._previewArea.replaceChildren(el("p", {}, "Atualize a prévia para usar os novos valores."));
    }
  }

  _invalidateActionCatalog() {
    ++this._actionCatalogSerial;
    if (this._actionCatalogArea?.childElementCount) {
      this._actionCatalogArea.replaceChildren(el("p", {}, "Atualize a lista para ver as possibilidades desta origem."));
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
    const invalidLimit = this._content.querySelector("#history-limit:invalid, [data-decisions-confidence]:invalid");
    if (invalidLimit && !invalidLimit.reportValidity()) return;
    const profile = this._profile;
    if (this._tab === "voice" && !this._validateVoiceProfiles()) return;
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

  _validateVoiceProfiles() {
    const names = new Set(["padrão", "default"]);
    for (const input of this._content.querySelectorAll("[data-voice-name]")) {
      const name = input.value.trim();
      const key = name.toLocaleLowerCase("pt-BR");
      let error = "";
      if (!name) error = "Informe o nome do perfil.";
      else if ([...name].length > 255) error = "Use até 255 caracteres no nome do perfil.";
      else if (names.has(key)) error = "Escolha um nome diferente dos perfis existentes e de Padrão.";
      input.setCustomValidity(error);
      names.add(key);
    }
    for (const input of this._content.querySelectorAll("[data-voice-prompt]")) {
      input.setCustomValidity(input.value.trim() ? "" : "Informe as instruções do perfil.");
    }
    const invalid = this._content.querySelector("[data-voice-name]:invalid, [data-voice-prompt]:invalid");
    if (!invalid) return true;
    invalid.closest("details").open = true;
    return invalid.reportValidity();
  }

  _section(title, help, ...content) {
    const key = JSON.stringify([this._profile.id, this._tab, title]);
    const details = el("details", {class: "disclosure", open: this._openSections.get(key)},
      el("summary", {}, el("h2", {}, title)),
      el("div", {class: "region"}, help ? el("p", {}, help) : null, ...content));
    details.addEventListener("toggle", () => {
      if (details.isConnected) this._openSections.set(key, details.open);
    });
    return details;
  }

  _rows(section, key, initial, renderRow, addLabel) {
    const current = () => this._draft.fields[section]?.[key] ?? [];
    const update = (rows) => this._update(section, {...this._draft.fields[section], [key]: rows});
    return this._rowList(current, update, initial, renderRow, addLabel);
  }

  _rowList(current, update, initial, renderRow, addLabel) {
    const container = el("div", {class: initial.boxed ? "row-list boxed" : "row-list"});
    const openRows = () => Array.from(container.querySelectorAll(":scope > details"), (row) => row.open);
    const render = (expanded = []) => {
      const list = current().map((value, index) => {
        const title = el("h3", {}, value.name || (initial.title ?? "Regra"));
        const description = initial.describe && el("small", {class: "row-description"}, initial.describe(value));
        const change = (fieldName, newValue) => {
          const rows = current().slice();
          const updated = {...rows[index]};
          if (newValue === undefined) delete updated[fieldName];
          else updated[fieldName] = newValue;
          rows[index] = updated;
          update(rows);
          if (fieldName === "name") title.textContent = newValue || initial.title || "Regra";
          if (description) description.textContent = initial.describe(updated);
        };
        const remove = el("button", {type: "button", onclick: () => {
          const open = openRows().filter((_, other) => other !== index);
          update(current().filter((_, other) => other !== index));
          render(open);
          const summaries = container.querySelectorAll(":scope > details > summary");
          (summaries[Math.min(index, summaries.length - 1)] ?? container.querySelector("[data-add]"))?.focus();
        }}, initial.removeLabel ?? "Remover");
        return el("details", {class: initial.boxed ? "disclosure row-disclosure settings-box" : "disclosure row-disclosure", open: expanded[index]},
          el("summary", {}, description ? el("div", {}, title, description) : title),
          el("div", {class: "row"}, renderRow(value, change), el("div", {class: "bar"}, remove)));
      });
      const add = el("button", {type: "button", "data-add": "", onclick: () => {
        const open = openRows();
        const fields = typeof initial.fields === "function" ? initial.fields() : initial.fields;
        update([...current(), {...fields}]);
        render([...open, true]);
        const added = container.querySelector(":scope > details:last-of-type");
        const input = [...added.querySelectorAll("input, select, textarea")].find((item) => item.getClientRects().length);
        (input ?? added.querySelector("summary")).focus();
      }}, addLabel);
      container.replaceChildren(...list, el("div", {class: "bar"}, add));
    };
    render();
    return container;
  }

  _targetChoices(domain, current) {
    return namedChoices(this._entities.filter((item) =>
      (item.domain ?? item.id.split(".", 1)[0]) === domain
      && (item.eligible !== false || item.id === current)),
    );
  }

  _shortcutOriginFields(row, change) {
    return [
      pickMany("Cômodos de origem", row.source_areas, this._areaChoices, (value) => change("source_areas", value)),
      pickMany("Dispositivos de origem", row.source_devices, this._deviceChoices, (value) => change("source_devices", value), true),
    ];
  }

  async _controlSpeakers() {
    const profiles = this._profiles.filter((profile) => profile.type === "stt" && profile.speaker_id_configured);
    const results = await Promise.allSettled(profiles.map(async (profile) => ({
      profile,
      ...await this._hass.callWS({type: "hass_openai/panel/voices", entry_id: profile.entryId, subentry_id: profile.id}),
    })));
    const voices = new Map();
    let unavailable = 0;
    let withoutToken = 0;
    for (const result of results) {
      if (result.status !== "fulfilled") {
        unavailable++;
        continue;
      }
      const {profile, speaker_source, voices: enrolled} = result.value;
      if (typeof speaker_source !== "string" || !speaker_source) {
        withoutToken++;
        continue;
      }
      for (const {id, name} of enrolled ?? []) {
        const key = JSON.stringify([speaker_source, id]);
        if (!voices.has(key)) voices.set(key, {
          speaker_id: id, speaker_source, name, profile: profile.title, connection: profile.entryTitle,
        });
      }
    }
    const names = new Map();
    for (const {name} of voices.values()) names.set(name, (names.get(name) ?? 0) + 1);
    for (const voice of voices.values()) {
      voice.label = names.get(voice.name) > 1
        ? [voice.name, voice.profile, voice.connection, voice.speaker_id].filter(Boolean).join(" · ") : voice.name;
    }
    return {voices, unavailable, withoutToken, hasProfiles: profiles.length > 0};
  }

  _speakerExceptions(initial, change, catalog, devices, entities) {
    const list = el("div", {class: "row-list"});
    const add = el("div");
    const status = el("small", {role: "status"}, "Carregando vozes cadastradas…");
    const section = el("div", {class: "row"},
      el("h3", {}, "Destinos extras por voz"), list, status, add);
    const key = ({speaker_source, speaker_id}) => JSON.stringify([speaker_source, speaker_id]);
    let rows = initial ?? [];
    let loaded;
    const update = (next) => {
      rows = next;
      change("speaker_exceptions", rows);
    };
    const render = (open = []) => {
      const voices = loaded?.voices ?? new Map();
      const choices = [...voices.entries()].map(([id, {label}]) => [id, label])
        .sort((left, right) => left[1].localeCompare(right[1], "pt-BR"));
      list.replaceChildren(...rows.map((row, index) => {
        const voice = voices.get(key(row));
        const label = voice?.label ?? `${row.speaker_id} · ${loaded ? "Voz não cadastrada ou indisponível" : "Buscando voz…"}`;
        const target = (field, value) => update(rows.map((item, position) =>
          position === index ? {...item, [field]: value} : item));
        return el("details", {class: "disclosure row-disclosure settings-box", open: open[index]},
          el("summary", {}, el("strong", {}, label)),
          el("div", {class: "row"},
            pickMany("Cômodos extras", row.areas, this._areaChoices, (value) => target("areas", value)),
            pickMany("Dispositivos extras", row.devices, devices, (value) => target("devices", value), true),
            pickMany("Entidades extras", row.entities, entities, (value) => target("entities", value), "entity"),
            el("div", {class: "bar"}, el("button", {type: "button", onclick: () => {
              const expanded = Array.from(list.children, (details) => details.open).filter((_, position) => position !== index);
              update(rows.filter((_, position) => position !== index));
              render(expanded);
              (list.children[Math.min(index, list.children.length - 1)]?.querySelector("summary")
                ?? add.querySelector("select"))?.focus();
            }}, "Remover exceção"))));
      }));
      const selected = new Set(rows.map(key));
      const available = choices.filter(([id]) => !selected.has(id));
      add.replaceChildren();
      if (available.length) add.append(pick("Adicionar exceção de voz", "", available, (id) => {
        if (!id) return;
        const {speaker_id, speaker_source} = voices.get(id);
        const expanded = Array.from(list.children, (details) => details.open);
        update([...rows, {speaker_id, speaker_source, areas: [], devices: [], entities: []}]);
        render([...expanded, true]);
        list.lastElementChild.querySelector("summary").focus();
      }, "Selecione uma voz"));
    };
    render();
    void catalog.then((result) => {
      if (!section.isConnected) return;
      loaded = result;
      status.textContent = !loaded.hasProfiles ? "Configure o Assist Speaker ID em um perfil de transcrição."
        : loaded.unavailable ? "Alguns perfis de transcrição estão indisponíveis para consultar vozes."
        : loaded.withoutToken ? "Use perfis de transcrição com token do Assist Speaker ID para adicionar exceções."
        : !loaded.voices.size ? "Nenhuma voz cadastrada." : "";
      render(Array.from(list.children, (details) => details.open));
    });
    return section;
  }

  _controlPolicy() {
    const key = "origin_control_policy";
    const modes = [["allow", "Permitir só estes destinos"], ["deny", "Bloquear estes destinos"]];
    const devices = this._deviceChoices.map(([id, label]) => [id, label]);
    const states = Object.values(this._hass.states ?? {});
    const choice = (state) => ({
      id: state.entity_id,
      name: state.attributes.friendly_name ?? state.entity_id,
    });
    const entities = namedChoices(states.map(choice));
    const voiceDomains = new Set(["light", "climate", "fan", "humidifier", "media_player"]);
    const voiceCovers = new Set(["blind", "curtain", "shade", "shutter", "awning"]);
    const voiceEntities = namedChoices(states.filter(({entity_id, attributes}) => {
      const domain = entity_id.split(".", 1)[0];
      return voiceDomains.has(domain) || (domain === "cover" && voiceCovers.has(attributes.device_class));
    }).map(choice));
    const catalog = this._controlSpeakers();
    const rows = this._rows(key, "rules", {
      title: "Nova regra",
      fields: {name: "", mode: "allow", source_areas: [], source_devices: [], entities: [], devices: [], areas: []},
      describe: (row) => [modes.find(([id]) => id === row.mode)?.[1], this._originNames(row) || "Escolha a origem"].join(" · "),
      removeLabel: "Remover regra",
    }, (row, change) => {
      const extras = el("div", {hidden: row.mode === "deny"},
        this._speakerExceptions(row.speaker_exceptions, change, catalog, devices, voiceEntities));
      return el("div", {class: "row"},
        el("div", {class: "grid"}, editText("Nome da regra", row.name, (value) => change("name", value)),
          field("Modo", selectControl(row.mode, modes, (value) => {
            change("mode", value);
            extras.hidden = value === "deny";
          }))),
        el("div", {class: "grid"}, ...this._shortcutOriginFields(row, change)),
        pickMany("Cômodos de destino", row.areas, this._areaChoices, (value) => change("areas", value)),
        pickMany("Dispositivos de destino", row.devices, devices, (value) => change("devices", value), true),
        pickMany("Entidades de destino", row.entities, entities, (value) => change("entities", value), "entity"),
        extras);
    },
    "Adicionar regra");
    return [region("Controle por origem",
      "Escolha de onde pode vir cada pedido e quais destinos o agente pode controlar.",
      toggle("Ativar restrições", this._draft.fields[key]?.enabled ?? false,
        (value) => this._update(key, {...this._draft.fields[key], enabled: value})),
      el("p", {}, "O destino deve constar em todas as regras de permissão aplicáveis, considerando os destinos extras da voz reconhecida. Qualquer bloqueio prevalece."),
      el("p", {}, "Com a voz reconhecida, regras de permissão podem liberar destinos extras de iluminação, climatização, ventilação, umidificação, mídia e cortinas ou persianas. Interruptores, portas e portões seguem as permissões da origem."),
      el("p", {}, "Scripts, cenas e outros controles indiretos ficam indisponíveis para origens restritas."),
      el("p", {}, "Associe este perfil a todas as palavras de ativação do satélite e desative a preferência por comandos locais no assistente de voz."),
      el("p", {}, "Automações nativas acionadas por frase rodam antes deste agente. Restrinja essas automações pela origem ou desative-as para isolar o controle."),
      rows), this._previewSection(true)];
  }

  _originNames(row) {
    return [[row.source_areas, this._areaChoices], [row.source_devices, this._deviceChoices]]
      .flatMap(([ids, choices]) => (ids ?? []).map((id) => choices.find(([key]) => key === id)?.[1] ?? id))
      .join(" ou ");
  }

  _sceneActionLabel(row) {
    if (!row.entity_id || !row.option) return "";
    const name = this._entities.find((item) => item.id === row.entity_id)?.name ?? row.entity_id;
    return `${name}: ${row.option}`;
  }

  _temperatureActionLabel(row) {
    return row.entity_id ? `Ler ${row.entity_id}` : "";
  }

  _shortcutRow(row, change, domain) {
    const scene = domain === "input_select";
    const current = {...row};
    const action = el("strong");
    const origin = el("p");
    const phraseCount = el("small", {class: "shortcut-detail-value"});
    const originNames = el("small", {class: "shortcut-detail-value"});
    const refreshSummary = () => {
      const phrases = (current.sentences ?? "").split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
      const origins = this._originNames(current);
      const destination = scene ? this._sceneActionLabel(current) : this._temperatureActionLabel(current);
      const request = phrases[0] ? `“${phrases[0]}”` : "Pedido reconhecido pelo Decisions";
      action.textContent = destination ? `${request} → ${destination}`
        : scene ? "Escolha o auxiliar e a opção." : "Escolha o sensor de temperatura.";
      origin.textContent = origins ? `Origem permitida · ${origins}` : "Aceita pedidos de qualquer origem.";
      phraseCount.textContent = phrases.length === 0 ? "Nenhuma"
        : phrases.length === 1 ? "1 frase" : `${phrases.length} frases`;
      originNames.textContent = origins || "Qualquer origem";
    };
    const update = (key, value) => {
      current[key] = value;
      change(key, value);
      refreshSummary();
    };
    const name = editText("Nome do atalho", row.name, (value) => update("name", value));
    const target = scene ? this._sceneTargetFields(current, update)
      : pick("Sensor de temperatura", row.entity_id, this._targetChoices(domain, row.entity_id),
        (id) => update("entity_id", id));
    const details = (heading, help, value, ...fields) => el("details", {class: "disclosure settings-box"},
      el("summary", {}, el("span", {class: "shortcut-detail-label"}, el("strong", {}, heading), el("small", {}, help)), value),
      el("div", {class: "shortcut-detail-body"}, fields));
    refreshSummary();
    return el("div", {class: "shortcut-fields"},
      el("div", {class: "shortcut-overview"}, action, origin),
      scene ? [name, target] : el("div", {class: "grid"}, name, target),
      editText("Quando usar o Decisions", row.instructions, (value) => update("instructions", value), {
        multiline: true,
      }),
      el("div", {class: "shortcut-details"},
        details("Frases exatas", "Uma frase exata roda direto.", phraseCount,
          editText("Frases exatas, uma por linha", row.sentences, (value) => update("sentences", value), {multiline: true})),
        details("Filtros de origem", "Cômodos ou dispositivos que podem acionar o atalho.", originNames,
          el("div", {class: "grid"}, this._shortcutOriginFields(row, update)),
          el("small", {}, "Basta corresponder a um dos filtros. Com os dois vazios, o atalho vale para qualquer origem."))));
  }

  _sceneTargetFields(current, update) {
    const option = el("div");
    const renderOption = () => {
      const options = this._entities.find((item) => item.id === current.entity_id)?.options;
      const select = (value) => update("option", value);
      option.replaceChildren(options?.length
        ? pick("Opção", current.option, options, select)
        : editText("Opção", current.option, select));
    };
    const auxiliary = pick("Auxiliar", current.entity_id, this._targetChoices("input_select", current.entity_id), (id) => {
      update("entity_id", id);
      update("option", "");
      renderOption();
    });
    renderOption();
    return el("div", {class: "grid"}, auxiliary, option);
  }

  _shortcuts() {
    const key = "conversation_shortcuts";
    const settings = this._draft.fields[key] ?? {};
    const expanded = this._draft.fields.expanded_decisions ?? {};
    const set = (fieldName, value) => this._update(key, {...this._draft.fields[key], [fieldName]: value});
    const setExpanded = (fieldName, value) => this._update("expanded_decisions", {
      ...this._draft.fields.expanded_decisions, [fieldName]: value,
    });
    const confidence = (key, defaultValue) => {
      const input = el("input", {"data-decisions-confidence": true, type: "number",
        min: 1, max: 100, step: 1, required: true, oninput: () => {
          if (input.validity.valid) this._update(key, input.valueAsNumber);
        }});
      input.value = this._draft.fields[key] ?? defaultValue;
      return input;
    };
    return [
      region("Rotas integradas",
        "Hora, temperatura, cenas e mídia. Frases exatas passam pela mesma seleção das rotas personalizadas.",
        toggle("Ativar atalhos", settings.enabled, (value) => set("enabled", value)),
        toggle("Responder perguntas sobre a hora local", settings.local_time ?? true, (value) => set("local_time", value)),
        el("div", {class: "grid"},
          field("Confiança mínima da triagem (%)", confidence("decisions_triage_confidence", 55),
            "Para seguir com a categoria escolhida pelo Decisions."),
          field("Confiança mínima da ação (%)", confidence("decisions_min_confidence", 90),
            "Para confirmar uma ação, inclusive quando ela pode ser escolhida na primeira chamada.")),
        toggle("Controle de dispositivos", this._draft.fields.device_control,
          (value) => this._update("device_control", value),
          "Permite alterar entidades expostas ao Assist. As consultas do modo expandido usam a permissão de leitura.")),
      this._section("Decisions expandido",
        "Classifica ações e consultas conforme as capacidades de cada entidade. O Decisions confirma a ação, o alvo e o valor identificado na frase.",
        toggle("Ativar neste agente", expanded.enabled, (value) => setExpanded("enabled", value)),
        toggle("Arredondar empates para cima", expanded.round_ties_up,
          (value) => setExpanded("round_ties_up", value),
          "Quando o valor fica no meio de dois ajustes aceitos pelo aparelho, usa o maior.")),
      this._section("Temperatura",
        "Escolha qual sensor exposto ao Assist fornece a temperatura.",
        this._rows(key, "temperature_shortcuts", {
          title: "Atalho de temperatura", fields: {}, removeLabel: "Remover atalho", boxed: true,
          describe: (row) => this._temperatureActionLabel(row),
        }, (row, change) => this._shortcutRow(row, change, "sensor"), "Adicionar atalho de temperatura")),
      this._section("Cenas",
        "Escolha um auxiliar exposto ao Assist e a opção que ele deve receber.",
        this._rows(key, "scene_shortcuts", {
          title: "Atalho de cena", fields: {}, removeLabel: "Remover atalho", boxed: true,
          describe: (row) => this._sceneActionLabel(row),
        }, (row, change) => this._shortcutRow(row, change, "input_select"), "Adicionar atalho de cena")),
      this._section("Controles de mídia",
        "Vincule um player exposto ao Assist ao dispositivo de origem. Além de controlar a reprodução, diga “aumenta o volume” ou “baixa o volume” para ajustar em 5 pontos percentuais, ou “coloca o volume em 37%” para definir um valor. Os comandos dependem dos recursos do player e de Controle de dispositivos ativo.",
        this._rows(key, "music_stop_shortcuts", {
          title: "Player vinculado", fields: {}, boxed: true, removeLabel: "Remover vínculo",
          describe: (row) => {
            const device = this._deviceChoices.find(([id]) => id === row.device_id)?.[1] ?? row.device_id;
            return [device, row.entity_id].filter(Boolean).join(" → ");
          },
        },
          (row, change) => el("div", {class: "grid"},
            pickDevice("Dispositivo de origem", row.device_id, this._deviceChoices,
              (value) => change("device_id", value)),
            pick("Player de mídia", row.entity_id,
              this._targetChoices("media_player", row.entity_id),
              (value) => change("entity_id", value))),
          "Adicionar player")),
      this._decisionRoutes(),
      this._phraseCatalogSection(),
      this._previewSection(true),
    ];
  }

  _decisionPhraseEditor(row, change, questionName) {
    const editor = editText("Frases exatas, uma por linha", row.sentences, (value) => change("sentences", value),
      {multiline: true, help: "Uma frase cadastrada pula a triagem e respeita os filtros de origem da pergunta e da opção."});
    const input = editor.querySelector("textarea");
    const result = el("div", {"aria-live": "polite"});
    const context = () => ({option_name: row.name ?? "", instructions: row.instructions ?? "",
      question_name: questionName() ?? ""});
    const normalize = (text) => text.normalize("NFD").toLowerCase().replace(/\p{M}/gu, "")
      .match(/[\p{L}\p{N}]+/gu)?.join(" ");
    const generate = el("button", {type: "button", onclick: async () => {
      const fields = context();
      if (!fields.instructions.trim()) {
        result.replaceChildren(el("p", {}, "Preencha quando escolher esta opção para gerar sugestões."));
        return;
      }
      const sourceIsCurrent = () => JSON.stringify(fields) === JSON.stringify(context());
      generate.disabled = true;
      result.replaceChildren(el("p", {}, "Gerando sugestões…"));
      try {
        const {suggestions} = await this._hass.callWS({
          type: "hass_openai/panel/suggest_phrases",
          entry_id: this._profile.entryId, subentry_id: this._profile.id,
          ...fields, sentences: input.value,
        });
        if (!result.isConnected) return;
        if (!sourceIsCurrent()) {
          result.replaceChildren(el("p", {}, "A opção mudou. Gere sugestões novamente."));
          return;
        }
        const currentPhrases = () => new Set(input.value.split(/\r?\n/).map(normalize));
        const available = suggestions.filter((phrase) => !currentPhrases().has(normalize(phrase)));
        result.replaceChildren(available.length ? el("ul", {class: "phrase-suggestions"},
          available.map((phrase) => {
            const add = el("button", {type: "button", "aria-label": `Adicionar “${phrase}”`, onclick: () => {
              if (!sourceIsCurrent()) {
                result.replaceChildren(el("p", {}, "A opção mudou. Gere sugestões novamente."));
                return;
              }
              if (!currentPhrases().has(normalize(phrase))) {
                input.value = [input.value.trimEnd(), phrase].filter(Boolean).join("\n");
                change("sentences", input.value);
              }
              add.disabled = true;
              add.textContent = "Adicionada";
            }}, "Adicionar");
            return el("li", {}, el("span", {}, phrase), add);
          })) : el("p", {}, "Nenhuma frase nova foi sugerida."));
      } catch (error) {
        if (result.isConnected) result.replaceChildren(
          el("p", {class: "failure"}, formError(error, "Não foi possível gerar sugestões.")));
      } finally {
        generate.disabled = false;
      }
    }}, "Gerar sugestões de frases exatas");
    return el("div", {class: "row-list"}, editor, el("div", {class: "bar"}, generate), result);
  }

  _decisionRouteRow(row, update, questionName) {
    const draft = {...row};
    const change = (key, value) => {
      draft[key] = value;
      update(key, value);
    };
    const actionFields = el("div", {class: "row-list"});
    let entityId = row.entity_id;
    let reply = row.reply;
    const renderAction = (action) => {
      actionFields.replaceChildren();
      if (action === "script") actionFields.append(
        field("Script", selectControl(entityId, this._targetChoices("script", entityId), (value) => {
          entityId = value || undefined;
          change("entity_id", entityId);
        }, {placeholder: "Selecione um script", required: true}),
        "Ative Controle de dispositivos acima e exponha o script ao Assist."));
      const labels = {script: "Resposta após executar (opcional)", reply: "Resposta fixa", template: "Resposta Jinja"};
      if (action in labels) actionFields.append(
        editText(labels[action], reply,
          (value) => {
            reply = value || undefined;
            change("reply", reply);
          }, {
            multiline: true, required: action !== "script",
            help: action === "template" ? "Exemplo: Agora são {{ now().strftime('%H:%M') }}. A variável language contém o idioma da conversa." : undefined,
          }));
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
        ["template", "Responder com template Jinja"], ["llm", "Encaminhar ao modelo principal"],
      ], changeAction, {required: true})),
      el("div", {class: "row-list"},
        editText("Quando escolher esta opção", row.instructions, (value) => change("instructions", value),
          {multiline: true, required: true}),
        this._decisionPhraseEditor(draft, change, questionName)),
      actionFields,
      pickMany("Cômodos de origem", row.source_areas, this._areaChoices, (value) => change("source_areas", value)),
      pickMany("Dispositivos de origem", row.source_devices, this._deviceChoices, (value) => change("source_devices", value), true));
  }

  _decisionRoutes() {
    const key = "conversation_routes";
    const options = this._draft.fields[key] ?? {};
    const set = (name, value) => this._update(key, {...this._draft.fields[key], [name]: value});
    const hasExistingQuestion = Boolean(options.instructions || options.options?.length);
    const describeQuestion = (question) => {
      const count = question.options?.length ?? 0;
      return `${this._originNames(question) || "Qualquer origem"} · ${count} ${count === 1 ? "opção" : "opções"}`;
    };
    const optionRow = {
      title: "Opção da decisão", fields: {action: "reply"}, boxed: true, removeLabel: "Remover opção",
      describe: (row) => {
        if (row.action === "script") return row.entity_id ? `Executar script · ${row.entity_id}` : "Executar script";
        if (row.action === "reply") return "Responder com texto fixo";
        if (row.action === "template") return "Responder com template Jinja";
        return row.action === "llm" ? "Encaminhar ao modelo principal" : "";
      },
    };
    const renderQuestion = (question, change, optionList, legacy = false) => el("div", {class: "row-list"},
      el("details", {class: "disclosure settings-box", open: !legacy && !question.name},
        el("summary", {}, el("div", {}, el("strong", {}, "Configuração da pergunta"),
          el("small", {class: "row-description"}, "Instrução, filtros de origem e contexto"))),
        el("div", {class: "row"},
          editText("Nome da pergunta", question.name, (value) => change("name", value),
            {required: !legacy, placeholder: legacy ? "Decisões com ações" : undefined}),
          editText("Pergunta do classificador", question.instructions, (value) => change("instructions", value), {
            multiline: true, help: "Descreva o que o Decisions deve identificar no pedido.",
          }),
          el("div", {class: "grid"}, this._shortcutOriginFields(question, change)),
          el("small", {}, "Basta corresponder a um dos filtros. Com os dois vazios, a pergunta vale para qualquer origem."),
          toggle("Incluir contexto da conversa", question.include_context ?? true, (value) => change("include_context", value),
            "Envia as instruções do agente e o histórico disponível junto com a fala atual."))),
      el("div", {class: "settings-group"}, el("h3", {}, "Opções desta pergunta"), optionList));
    let legacyQuestion;
    if (hasExistingQuestion) {
      const title = el("h3", {}, options.name || "Pergunta existente");
      const description = el("small", {class: "row-description"}, describeQuestion(options));
      const change = (name, value) => {
        set(name, value);
        const current = this._draft.fields[key];
        title.textContent = current.name || "Pergunta existente";
        description.textContent = describeQuestion(current);
      };
      const optionList = this._rowList(() => this._draft.fields[key].options ?? [],
        (rows) => change("options", rows), optionRow,
        (row, update) => this._decisionRouteRow(row, update, () => this._draft.fields[key].name), "Adicionar opção");
      legacyQuestion = el("details", {class: "disclosure settings-box"},
        el("summary", {}, el("div", {}, title, description)),
        el("div", {class: "row"}, renderQuestion(options, change, optionList, true)));
    }
    return this._section("Rotas personalizadas",
      "A triagem escolhe uma pergunta disponível para a origem do pedido. O Decisions avalia apenas as opções dessa pergunta. Se nenhuma se aplicar, o agente responde normalmente.",
      toggle("Ativar rotas personalizadas", options.enabled, (value) => set("enabled", value)),
      legacyQuestion,
      this._rows(key, "questions", {
        title: "Pergunta do Decisions", fields: {}, boxed: true,
        removeLabel: "Remover pergunta", describe: describeQuestion,
      }, (question, change) => {
        let currentOptions = question.options ?? [];
        let questionName = question.name;
        const optionList = this._rowList(() => currentOptions, (rows) => {
          currentOptions = rows;
          change("options", rows);
        }, optionRow, (row, update) => this._decisionRouteRow(row, update, () => questionName), "Adicionar opção");
        return renderQuestion(question, (key, value) => {
          if (key === "name") questionName = value;
          change(key, value);
        }, optionList);
      }, "Adicionar pergunta"));
  }

  _prompts() {
    const relay = this._profile.type === "realtime_relay";
    const rules = (type, label, choices) => this._rows(type + "_instructions", "rules",
      {title: "Regra", fields: {}}, (row, change) => el("div", {class: "grid"},
        (type === "device" ? pickDevice : pick)(label, row.target, choices, (value) => change("target", value)),
        editText("Instruções", row.instructions, (value) => change("instructions", value), {multiline: true})), "Adicionar regra");
    const panels = [
      region("Instruções gerais", relay
        ? "São aplicadas quando o Echo abre uma sessão. O campo aceita templates Jinja."
        : "São aplicadas aos pedidos deste agente. O campo aceita templates Jinja.",
      promptEditor(this._draft.fields.prompt, (value) => this._update("prompt", value),
        this._promptWrap ?? true, (enabled) => { this._promptWrap = enabled; },
        () => this._hass.states ?? {})),
      this._section("Por cômodo", "Acrescenta instruções de acordo com o cômodo do dispositivo de origem.",
        rules("area", "Cômodo", this._areaChoices)),
      this._section("Por dispositivo", "Acrescenta instruções do dispositivo depois das regras do cômodo.",
        rules("device", "Dispositivo", this._deviceChoices)),
    ];
    panels[0].classList.add("prompt-region");
    if (!relay) {
      const key = "conversation_decisions";
      panels.push(this._section("Avaliar antes de responder", "Use cada resultado no prompt como decisao.nome_da_variavel.",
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
      "Agrupa por cômodo as entidades expostas ao Assist, com IDs, nomes, apelidos, estados, opções de seletores e atributos úteis de cada tipo de dispositivo.",
      toggle("Incluir inventário", this._draft.fields.preload_assist_entities,
        (value) => this._update("preload_assist_entities", value))),
    this._previewSection(false)];
  }

  _history() {
    const profile = this._profile;
    const limit = el("input", {
      id: "history-limit", type: "number", min: 0, max: 100, step: 1, required: true,
      "aria-describedby": "history-limit-help",
      oninput: (event) => {
        const input = event.currentTarget;
        if (input.validity.valid) this._update("history_limit", input.valueAsNumber);
      },
    });
    limit.value = this._draft.fields.history_limit ?? 0;
    const list = el("div", {class: "history-list", "aria-label": "Interações recentes", "aria-live": "polite"});
    const refresh = el("button", {type: "button", onclick: () => void load()}, "Atualizar");
    const load = async () => {
      const connection = this._connection;
      const expanded = new Map([...list.querySelectorAll(":scope > details[open]")].map((item) =>
        [item.dataset.at, new Set([...item.querySelectorAll("details[data-call][open]")].map((call) => call.dataset.call))]));
      refresh.disabled = true;
      list.setAttribute("aria-busy", "true");
      if (!list.childElementCount) list.append(el("p", {}, "Carregando histórico…"));
      try {
        const data = await this._hass.callWS({
          type: "hass_openai/panel/history", entry_id: profile.entryId, subentry_id: profile.id,
        });
        if (!list.isConnected || connection !== this._connection) return;
        const items = data.interactions ?? [];
        list.replaceChildren(...(items.length ? items.map((item) => this._historyEntry(item, expanded.get(item.at)))
          : [el("p", {}, data.limit ? "Nenhuma interação registrada." : "O histórico está desativado.")]));
      } catch (error) {
        if (list.isConnected && connection === this._connection) {
          list.replaceChildren(el("p", {class: "failure"}, formError(error, "Não foi possível carregar o histórico.")));
        }
      } finally {
        list.removeAttribute("aria-busy");
        refresh.disabled = false;
      }
    };
    queueMicrotask(() => { if (list.isConnected) void load(); });
    return [region("Histórico do agente",
      "Veja o caminho que cada pedido percorreu e a resposta que o agente devolveu.",
      el("div", {class: "history-limit"},
        field("Interações a guardar", limit),
        el("small", {id: "history-limit-help"},
          "De 0 a 100. Reduzir o limite remove os registros excedentes. Salve com 0 para desativar e apagar o histórico.")),
      toggle("Permitir cadastro de voz pelo histórico", this._draft.fields.speaker_history_samples,
        (enabled) => this._update("speaker_history_samples", enabled),
        "Com o histórico ativo, o áudio completo de cada pedido após os primeiros 0,5 segundo fica na memória por até 10 minutos. Pedidos que excedem o limite de áudio do identificador ficam sem amostra. Salve para ativar."),
      el("div", {class: "history-header"}, el("h3", {}, "Interações recentes"), refresh),
      list)];
  }

  _historyEntry(item, openCalls) {
    const date = new Date(item.at);
    const dateLabel = Number.isNaN(date.getTime()) ? item.at : HISTORY_DATE.format(date);
    const stages = item.steps ?? [];
    let outcome = HISTORY_OUTCOMES[item.status];
    if (item.status === "ok") {
      if (stages.some((step) => step.stage === "llm" && step.outcome !== "skipped")) outcome = "Modelo principal";
      else if (stages.some((step) => step.stage === "exact" && step.outcome === "selected")) outcome = "Frase exata";
      else if (stages.some((step) => step.stage === "triage" && step.outcome === "selected")) outcome = "Decisions";
      else outcome = "Resolvido sem modelo principal";
    }
    const origin = this._deviceChoices.find(([id]) => id === item.device_id)?.[1] ?? item.device_id;
    const summary = [
      dateLabel, origin, outcome, Number.isFinite(item.duration_ms) ? `${HISTORY_TIME.format(item.duration_ms)} ms` : null,
    ].filter(Boolean).join(" · ");
    let callNumber = 0;
    return el("details", {class: "disclosure settings-box", open: Boolean(openCalls), "data-at": item.at},
      el("summary", {}, el("div", {class: "history-summary"},
        el("strong", {}, item.request || "Pedido sem texto"), el("small", {}, summary))),
      el("div", {class: "history-details"},
        el("dl", {class: "history-answer"}, el("dt", {}, "Resposta"),
          el("dd", {}, item.response || "Sem resposta registrada.")),
        this._historyVoiceSample(stages.find((step) => step.stage === "speaker" && step.sample)),
        stages.length ? el("div", {class: "history-trace"}, el("h3", {}, "Etapas"),
          el("div", {class: "history-columns", "aria-hidden": "true"},
            el("span", {}, "Evento"), el("span", {}, "Desde a anterior"), el("span", {}, "Desde o pedido")),
          el("ol", {class: "history-steps"}, stages.map((step, index) =>
            this._historyStep(step, index, stages[index - 1]?.elapsed_ms,
              step.stage === "decisions_call" ? ++callNumber : null, openCalls)))) : null));
  }

  _historyVoiceSample(step) {
    if (!step) return null;
    const profile = this._profile;
    const details = el("details", {class: "disclosure settings-box"});
    const name = el("input", {type: "text", maxlength: 80, autocomplete: "off"});
    name.value = step.name ?? "";
    const status = el("p", {role: "status"});
    const save = el("button", {type: "button", class: "primary", disabled: !name.value.trim(), onclick: async () => {
      save.disabled = name.disabled = true;
      status.textContent = "Cadastrando o áudio do pedido…";
      try {
        const result = await this._hass.callWS({type: "hass_openai/panel/enroll_voice", entry_id: profile.entryId,
          subentry_id: profile.id, name: name.value, sample: step.sample});
        details.replaceWith(el("p", {role: "status"}, result?.playback_saved === false
          ? "Amostra cadastrada. Não consegui guardar o áudio para reprodução." : "Amostra cadastrada."));
      } catch (error) {
        status.textContent = formError(error, "Não foi possível cadastrar o áudio do pedido.");
        save.disabled = name.disabled = false;
      }
    }}, "Cadastrar amostra");
    name.addEventListener("input", () => { save.disabled = !name.value.trim(); });
    details.append(el("summary", {}, "Usar áudio deste pedido para cadastrar voz"),
      el("div", {class: "history-details"}, field("Nome da pessoa", name), save, status));
    return details;
  }

  _historyStep(step, index, previous, callNumber, openCalls) {
    const probability = step.probability ?? step.group_probability;
    const detail = [
      HISTORY_OUTCOMES[step.outcome], step.group, step.name,
      Number.isFinite(probability) ? HISTORY_PERCENT.format(probability) : null,
      Number.isInteger(step.calls) && step.calls > 0
        ? `${step.calls} ${step.calls === 1 ? "chamada" : "chamadas"}` : null,
      Number.isInteger(step.count) && step.count > 0 ? `${step.count} ${step.count === 1 ? "item" : "itens"}` : null,
      step.error,
    ].filter(Boolean).join(" · ");
    const tools = Array.isArray(step.tools) ? step.tools.filter((name) => typeof name === "string") : [];
    const elapsed = step.elapsed_ms;
    const time = (label, ms) => {
      const value = Number.isFinite(ms) ? `${HISTORY_TIME.format(ms)} ms` : "—";
      return el("div", {class: "history-time"}, el("small", {"aria-hidden": "true"}, label),
        el("span", {"aria-label": `${label} · ${value}`}, value));
    };
    const heading = HISTORY_STAGES[step.stage] ?? step.stage;
    const callLabel = HISTORY_CALLS[step.call?.kind];
    return el("li", {},
      el("span", {class: "history-index", "aria-hidden": "true"}, index + 1),
      el("div", {class: "history-step-copy"}, el("strong", {}, callLabel ? `${heading} · ${callLabel}` : heading),
        detail ? el("p", {}, detail) : null,
        tools.length ? el("p", {}, "Ferramentas · ", tools.join(", ")) : null),
      time("Desde a anterior", Number.isFinite(elapsed) && Number.isFinite(previous) ? elapsed - previous : null),
      time("Desde o pedido", elapsed),
      step.call ? this._historyDecisionCall(step.call, callNumber, openCalls?.has(String(callNumber))) : null);
  }

  _historyDecisionCall(call, number, open) {
    const percent = (probability) => Number.isFinite(probability) ? HISTORY_PERCENT.format(probability) : "—";
    const omission = (count, noun) => count > 0 ? el("small", {}, `${count} ${noun} fora do registro.`) : null;
    return el("details", {class: "disclosure settings-box history-call", "data-call": number, open},
      el("summary", {}, `Ver chamada ${number} do Decisions`),
      el("div", {class: "history-call-body"},
        call.estimated ? el("p", {}, "Percentuais estimados pelo DeepSeek.") : null,
        Number.isFinite(call.minimum) ? el("p", {}, "Limite de confiança · ", percent(call.minimum)) : null,
        (call.questions ?? []).map((question) => el("div", {class: "history-question"},
          el("strong", {}, "Pergunta enviada",
            question.name && !question.name.startsWith("_hass_openai_") ? ` · ${question.name}` : ""),
          el("p", {class: "history-call-instructions"}, question.instructions),
          Number.isFinite(question.probability) ? el("p", {}, "Probabilidade · ", percent(question.probability)) : null,
          question.options?.length ? el("div", {}, el("strong", {}, "Opções e percentuais"),
            el("ul", {class: "history-options"}, question.options.map(({key, description, probability, selected}) =>
              el("li", {class: selected ? "selected" : undefined},
                el("span", {}, description || key, selected ? el("small", {}, " · Selecionada") : null),
                el("strong", {class: "history-time"}, percent(probability)))))) : null,
          question.choice == null && question.probability == null ? el("p", {}, "Sem resposta registrada.") : null,
          omission(question.omitted_options, "opções"))),
        omission(call.omitted_questions, "perguntas")));
  }

  _phraseCatalogSection() {
    let device = "";
    let serial = 0;
    const result = el("div", {class: "result", "aria-live": "polite"});
    this._invalidatePhraseCatalog = () => {
      ++serial;
      if (device) result.replaceChildren(el("p", {}, "Atualize a lista para ver as frases do rascunho."));
    };
    const load = async () => {
      const request = ++serial;
      result.replaceChildren();
      if (!device) return;
      result.append(el("p", {}, "Carregando frases…"));
      try {
        const rows = await this._hass.callWS({
          type: "hass_openai/panel/phrases",
          entry_id: this._profile.entryId, subentry_id: this._profile.id,
          device_id: device, settings: this._patch(),
        });
        if (request !== serial || !result.isConnected) return;
        result.replaceChildren(...(rows.catalog.length ? rows.catalog.map(({name, entity_id, sentences, example, available_now, blocked_by_origin_policy}) =>
          el("details", {class: "disclosure row-disclosure settings-box"},
            el("summary", {}, el("div", {}, el("h3", {}, name),
              el("small", {}, [entity_id, sentences.length === 1 ? "1 frase" : sentences.length ? `${sentences.length} frases` : "Exemplo",
                blocked_by_origin_policy ? "Bloqueado pelas permissões da origem" : available_now === false ? "Indisponível agora" : null].filter(Boolean).join(" · ")))),
            el("div", {class: "row"}, example ? el("p", {}, example) : null,
              sentences.length ? el("ul", {}, sentences.map((sentence) => el("li", {}, sentence))) : null)))
          : [el("p", {}, "Nenhuma frase exata se aplica a esse dispositivo.")]));
      } catch (error) {
        if (request === serial && result.isConnected) result.replaceChildren(
          el("p", {class: "failure"}, formError(error, "Não foi possível listar as frases.")));
      }
    };
    const refresh = el("button", {type: "button", disabled: true, onclick: () => void load()}, "Atualizar lista");
    return this._section("Frases por dispositivo",
      "Veja as frases exatas que valem para um dispositivo, incluindo as do cômodo dele. Os controles de mídia dependem do estado atual do player.",
      el("div", {class: "grid"}, pickDevice("Dispositivo de origem", device, this._deviceChoices, (id) => {
        device = id;
        refresh.disabled = !id;
        void load();
      })), el("div", {class: "bar"}, refresh), result);
  }

  _previewSection(shortcuts) {
    const relay = this._profile.type === "realtime_relay";
    const device = this._previewDevice ?? (relay ? this._draft.fields.device_id : "") ?? "";
    const result = el("div", {class: "result", "aria-live": "polite"});
    this._previewArea = result;
    const catalog = shortcuts ? el("div", {class: "result", "aria-live": "polite"}) : null;
    this._actionCatalogArea = catalog;
    const origin = el("div");
    const renderOrigin = () => {
      const area = shortcuts ? this._previewOriginArea : undefined;
      const devices = area
        ? this._deviceChoices.filter(([id]) => this._deviceAreas.get(id) === area)
        : this._deviceChoices;
      origin.replaceChildren(pickDevice("Dispositivo de origem para a prévia", this._previewDevice ?? device,
        devices, (value) => {
          this._previewDevice = value;
          this._invalidatePreview();
          this._invalidateActionCatalog();
        }, "Sem dispositivo"));
    };
    renderOrigin();
    const area = shortcuts ? pick("Cômodo de origem", this._previewOriginArea, this._areaChoices,
      (value) => {
        this._previewOriginArea = value;
        if (value && this._deviceAreas.get(this._previewDevice) !== value) this._previewDevice = "";
        renderOrigin();
        this._invalidatePreview();
        this._invalidateActionCatalog();
      }, "Sem cômodo selecionado") : null;
    return this._section(shortcuts ? "Possibilidades por cômodo e teste de frase" : "Estimativa de tokens",
      shortcuts ? "Veja as ações da origem escolhida. Para incluir as permissões específicas de um satélite, selecione o dispositivo de origem. O teste usa o rascunho e consulta o Decisions quando necessário."
        : "A prévia usa o rascunho e estima um token a cada quatro caracteres. Ferramentas e mensagens da conversa podem aumentar o total.",
      el("div", {class: "grid"}, area, origin),
      shortcuts ? el("div", {class: "bar"}, el("button", {type: "button", onclick: () => void this._loadActionCatalog()},
        "Ver possibilidades")) : null,
      catalog,
      el("div", {class: "grid"},
        shortcuts ? editText("Frase para teste", this._testText, (value) => {
          this._testText = value;
          this._invalidatePreview();
        }) : null),
      el("div", {class: "bar"}, el("button", {
        type: "button", onclick: async (event) => {
          const button = event.currentTarget;
          button.disabled = true;
          try {
            await this._preview(shortcuts);
          } finally {
            button.disabled = false;
          }
        },
      }, shortcuts ? "Testar frase" : "Calcular prévia")), result);
  }

  _previewRequest() {
    const profile = this._profile;
    return {
      type: "hass_openai/panel/preview",
      entry_id: profile.entryId, subentry_id: profile.id, settings: this._patch(),
      device_id: this._previewDevice !== undefined
        ? (this._previewDevice || null)
        : (profile.type === "realtime_relay" ? (this._draft.fields.device_id || null) : null),
      ...(profile.type === "conversation" && this._previewOriginArea
        ? {area_id: this._previewOriginArea} : {}),
    };
  }

  async _loadActionCatalog() {
    if (!this._actionCatalogArea) return;
    const request = ++this._actionCatalogSerial;
    const area = this._actionCatalogArea;
    area.replaceChildren(el("p", {}, "Carregando possibilidades…"));
    try {
      const {action_catalog: catalog} = await this._hass.callWS({...this._previewRequest(), catalog: true});
      if (request === this._actionCatalogSerial && area.isConnected) {
        area.replaceChildren(this._actionCatalog(catalog));
      }
    } catch (error) {
      if (request === this._actionCatalogSerial && area.isConnected) area.replaceChildren(
        el("p", {class: "failure"}, formError(error, "Não foi possível listar as possibilidades.")));
    }
  }

  _actionCatalog(catalog) {
    if (!catalog) return el("p", {}, "Nenhuma possibilidade retornada.");
    const {area_id: areaId, area_name: areaName, actions = [], routes = []} = catalog;
    const groupActions = (items) => {
      const grouped = new Map();
      for (const item of items) {
        const key = item.entity_id;
        if (!grouped.has(key)) grouped.set(key, []);
        grouped.get(key).push(item);
      }
      return el("ul", {}, [...grouped.values()].map((list) => {
        const {name, group, area_name: roomName, entity_id: entityId} = list[0];
        const category = {
          light: "Iluminação", climate: "Climatização", cover: "Cortinas e persianas",
          media_player: "Volume",
          select: "Seletores", input_select: "Seletores", input_number: "Controles numéricos",
          switch: "Controles liga/desliga", fan: "Ventiladores", sensor: "Sensores e estados",
          timer: "Temporizadores",
        }[group];
        const hasSelectorOption = (item) => item.operation === "select_option" && item.option != null;
        const selectorOptions = list.filter(hasSelectorOption);
        return el("li", {}, el("strong", {}, name), el("small", {},
          " · ", [category, roomName || "Sem cômodo", entityId].filter(Boolean).join(" · ")),
        list.some((item) => item.requires_explicit_control)
          ? el("small", {}, " · Nomeie este seletor no pedido") : null,
        el("ul", {},
          selectorOptions.length ? el("li", {}, "Selecionar opção · ",
            selectorOptions.map((item) => item.option_label || item.option).join(", ")) : null,
          list.filter((item) => !hasSelectorOption(item)).map((item) => el("li", {},
            item.action_label || item.operation,
            !item.action_label && item.option ? " · " + (item.option_label || item.option) : "",
            item.read_only ? el("small", {}, " · Somente leitura") : null,
            item.parameter ? [" · ", this._actionParameter(item.parameter, item)] : null))));
      }));
    };
    const groupRoutes = (items) => el("ul", {}, items.map((item) => el("li", {},
      item.group, item.group === item.name ? "" : " · " + item.name,
      item.entity_id ? " · " + item.entity_id : "", item.option ? " → " + item.option : "")));
    const nearby = areaId ? actions.filter((action) => action.area_id === areaId) : actions;
    const elsewhere = areaId ? actions.filter((action) => action.area_id !== areaId) : [];
    const scoped = routes.filter((route) => !route.global);
    const global = routes.filter((route) => route.global);
    return el("div", {}, el("h3", {}, areaName ? `Ações em ${areaName}` : "Ações dos aparelhos"),
      !catalog.expanded_enabled ? el("p", {}, "Ative Decisions expandido para ver as ações compatíveis com os aparelhos e controles.")
        : nearby.length ? groupActions(nearby) : el("p", {}, "Nenhum aparelho elegível nesta origem."),
      scoped.length ? el("div", {}, el("h3", {}, "Rotas da origem"), groupRoutes(scoped)) : null,
      global.length ? el("div", {}, el("h3", {}, "Rotas globais"), groupRoutes(global)) : null,
      elsewhere.length ? el("details", {}, el("summary", {}, "Ações que podem ser pedidas em outros cômodos"),
        groupActions(elsewhere)) : null);
  }

  _actionParameter(parameter, action) {
    const unit = parameter.mode === "relative" && ["%", "percent"].includes(parameter.unit)
      ? "p.p." : parameter.unit;
    const range = typeof parameter.minimum === "number" && typeof parameter.maximum === "number"
      ? `${this._actionValue(parameter.minimum, null)} a ${this._actionValue(parameter.maximum, unit, action)}` : "";
    const step = typeof parameter.step === "number" ? `passo ${this._actionValue(parameter.step, unit, action)}` : "";
    return [range, step].filter(Boolean).join(" · ");
  }

  async _preview(shortcuts) {
    const confidence = this._content.querySelector("[data-decisions-confidence]:invalid");
    if (shortcuts && confidence && !confidence.reportValidity()) return;
    const serial = ++this._previewSerial;
    const request = this._previewRequest();
    if (shortcuts) request.text = this._testText ?? "";
    this._previewArea.replaceChildren(el("p", {}, shortcuts ? "Testando frase…" : "Calculando prévia…"));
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
    const blocked = (item) => item?.blocked_by_origin_policy ? " · Bloqueado pelas permissões da origem" : "";
    const matches = (title, routes) => el("div", {}, el("h3", {}, title), routes.length
      ? el("ul", {}, routes.map((item) => el("li", {},
        item.name, item.entity_id ? " · " + item.entity_id : "", item.option ? " → " + item.option : "", blocked(item))))
      : el("p", {}, "Nenhum."));
    const exact = [...(response.exact_shortcuts ?? [])];
    if (response.local_time_match) exact.unshift({name: "Hora local"});
    if (response.local_music_shortcut) exact.unshift(response.local_music_shortcut);
    const decision = response.decisions;
    const parameter = decision?.selection?.parameter;
    const requestedUnit = decision?.requested_unit ?? parameter?.unit;
    const displayRequestedUnit = parameter?.mode === "relative" && ["%", "percent"].includes(requestedUnit)
      ? "p.p." : requestedUnit;
    const readOnly = decision?.selection?.read_only === true;
    const selectionBlocked = decision?.status === "blocked" || decision?.selection?.blocked_by_origin_policy === true;
    const observed = decision?.observed_label ?? (decision?.observed_value != null
      ? this._actionValue(decision.observed_value, decision.observed_unit, decision.selection) : null);
    const outcome = {
      selected: readOnly ? "Consulta que seria feita · Somente leitura" : "Opção que seria aplicada",
      blocked: "A ação seria bloqueada pelas permissões da origem.",
      invalid_action: "A ação selecionada não passou pela validação.",
      fallback: "Seguiria para a conversa normal.",
      no_options: "Nenhuma opção do Decisions se aplica à origem escolhida.",
      unavailable: decision?.error ?? "A conexão do Decisions está indisponível.",
      error: "O Decisions não respondeu ou o teste expirou.",
    }[decision?.status];
    const percent = new Intl.NumberFormat("pt-BR", {style: "percent", maximumFractionDigits: 3});
    const probability = typeof decision?.probability === "number" ? percent.format(decision.probability) : "";
    const calls = (decision?.call_details ?? []).map((call, index) => {
      const title = {prompt: "Preparar prompt", triage: "Triagem"}[call.stage]
        ?? ["Escolha da ação e do alvo", decision.group].filter(Boolean).join(" · ");
      const error = {timeout: "Tempo limite atingido.", error: "Erro ao consultar o Decisions."}[call.status];
      return el("div", {}, el("h4", {}, `Chamada ${index + 1} · ${title}`), error ? el("p", {}, error) :
        call.questions.map(({name, choice, options, truth_probability: truthProbability}) => {
          if (typeof truthProbability === "number") return el("p", {}, `${name} · ${percent.format(truthProbability)}`);
          const selected = options.find((option) => option.key === choice);
          const probability = selected?.probability;
          const isTriage = call.stage === "triage" && name?.startsWith("_hass_openai_triage");
          const label = isTriage ? selected?.label ?? decision.triage_choice : selected?.description;
          const minimum = isTriage ? decision.triage_confidence : decision.min_confidence;
          const belowMinimum = call.stage !== "prompt" && choice && choice !== "continue_conversation" && typeof probability === "number"
            && probability < minimum / 100;
          return el("div", {}, el("p", {}, choice ? [call.stage === "prompt" && name ? `${name} · ` : "Retorno · ", label || choice,
            typeof probability === "number" ? ` · ${percent.format(probability)}` : " · sem percentual"]
            : "Sem resposta válida para esta pergunta."),
          belowMinimum ? el("p", {}, `Abaixo do mínimo de ${minimum}% ${isTriage ? "da triagem" : "da ação"}.`) : null,
          options.length ? el("details", {}, el("summary", {}, "Percentuais das opções"), el("ul", {},
            options.slice().sort((a, b) => (b.probability ?? -1) - (a.probability ?? -1)).map((option) =>
              el("li", {}, typeof option.probability === "number" ? percent.format(option.probability) : "—",
                " · ", option.label ?? option.description)))) : null);
        }));
    });
    return el("div", {},
      response.origin_control_policy_active ? el("p", {}, "As permissões de controle se aplicam a esta origem.") : null,
      matches("Frases exatas", exact),
      response.exact_decision_fallback ? el("p", {}, exact.length > 1
        ? "Mais de uma opção corresponde à frase. O pedido seguiria para a conversa normal."
        : "A opção encaminharia o pedido à conversa normal, sem consultar o Decisions.") : null,
      response.origin_without_area ? el("p", {},
        "O dispositivo de origem está sem cômodo no Home Assistant. Atalhos restritos a um cômodo só entram se também estiverem vinculados a esse dispositivo.") : null,
      matches("Atalhos para essa origem", response.eligible_shortcuts ?? []),
      decision ? el("div", {}, el("h3", {}, "Decisions"),
        decision.estimated_confidence ? el("p", {}, "Percentuais estimados pelo DeepSeek.") : null,
        decision.calls ? el("p", {}, decision.calls === 1 ? "1 chamada" : `${decision.calls} chamadas`) : null,
        decision.min_confidence !== undefined ? el("p", {},
          `Limites usados · triagem ${decision.triage_confidence}% · ação ${decision.min_confidence}%`) : null,
        decision.eligible_questions?.length ? el("p", {},
          "Perguntas disponíveis · ", decision.eligible_questions.join(" · ")) : null,
        calls,
        el("p", {}, outcome ?? ""),
        decision.selection ? el("p", {}, decision.selection.name,
          decision.selection.action_label ? " · " + decision.selection.action_label : "",
          probability ? ` · ${probability}` : "", blocked(decision.selection)) : null,
        decision.validation_error ? el("p", {class: "failure"}, decision.validation_error) : null,
        readOnly && !selectionBlocked && observed != null ? el("p", {}, "Leitura atual · ", observed) : null,
        !readOnly && !selectionBlocked && decision.applied_value != null
          ? el("p", {}, decision.requested_value != null ? [
              decision.default_increment != null ? "Incremento padrão · " : "Valor confirmado · ",
              this._actionValue(decision.default_increment ?? decision.requested_value,
                displayRequestedUnit, decision.selection),
              " · "] : null, "Aplicaria ",
            this._actionValue(decision.applied_value, parameter?.unit, decision.selection)) : null) : null);
  }

  _actionValue(value, unit, action) {
    if (typeof value !== "number") {
      return action?.option === value && action?.option_label ? action.option_label : String(value);
    }
    if (action?.group === "timer" && ["s", "seconds"].includes(unit) && Number.isSafeInteger(value) && value > 0) {
      const hours = Math.floor(value / 3600);
      const minutes = Math.floor(value / 60) % 60;
      const seconds = value % 60;
      return [hours ? `${hours} h` : "", minutes ? `${minutes} min` : "", seconds ? `${seconds} s` : ""]
        .filter(Boolean).join(" ");
    }
    const number = new Intl.NumberFormat("pt-BR", {maximumFractionDigits: 3}).format(value);
    const suffixes = {
      "%": "%", percent: "%", "°C": " °C", celsius: " °C", "°F": " °F", fahrenheit: " °F",
      "°": "°", degrees: "°", K: " K", kelvin: " K", "p.p.": " p.p.",
      s: " s", seconds: " s", min: " min", minutes: " min", h: " h", hours: " h",
    };
    const suffix = Object.hasOwn(suffixes, unit) ? suffixes[unit] : unit ? ` ${unit}` : "";
    return number + suffix;
  }

  _previewTokens(data) {
    const rows = [["Usados na estimativa inicial", data.startup_tokens],
      ["Instruções", data.instruction_tokens], ["Inventário do Assist", data.assist_tokens]];
    if (this._profile.type === "realtime_relay") rows.push(
      ["Prompt do Echo na última sessão", data.echo_prompt_tokens],
      ["Ferramentas do Echo na última sessão", data.echo_tool_tokens]);
    const numbers = el("dl", {class: "numbers"}, rows.flatMap(([label, value], index) => [
      el("dt", {class: index === 0 ? "total" : ""}, label),
      el("dd", {class: index === 0 ? "total" : ""}, typeof value === "number"
        ? new Intl.NumberFormat("pt-BR").format(value) : (value ?? "—")),
    ]));
    const limit = data.inventory_limit;
    if (!limit) return numbers;
    const number = new Intl.NumberFormat("pt-BR", {maximumFractionDigits: 1});
    const size = (bytes) => `${number.format(bytes / 1024)} KiB`;
    const omitted = [
      limit.omitted_option_lists
        ? `${number.format(limit.omitted_option_lists)} ${limit.omitted_option_lists === 1 ? "lista" : "listas"} de opções` : null,
      limit.omitted_attributes
        ? `${number.format(limit.omitted_attributes)} ${limit.omitted_attributes === 1 ? "atributo" : "atributos"}` : null,
    ].filter(Boolean).join(" e ");
    const message = limit.omitted_entities
      ? `Os dados básicos ocupam ${size(limit.base_bytes)} e passam do limite de ${size(limit.limit_bytes)}. O inventário inteiro ficou fora da estimativa.`
      : `O inventário usou ${size(limit.used_bytes)} do limite de ${size(limit.limit_bytes)}. A estimativa exclui ${omitted} por falta de espaço.`;
    return el("div", {}, numbers, el("div", {class: "token-limit"},
      el("strong", {}, "Limite do inventário do Assist"), el("p", {}, message)));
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
          pickDevice("Dispositivo associado", fields.device_id, this._deviceChoices,
            (value) => this._update("device_id", value || null), "Sem dispositivo")),
        el("div", {class: "bar"}, copy),
        pick("Verbosidade", fields.verbosity ?? "instructions", [
          ["instructions", "Seguir as instruções"], ["low", "Curta"],
          ["medium", "Equilibrada"], ["high", "Detalhada"],
        ], (value) => this._update("verbosity", value))),
      this._section("Sessão de voz", "As configurações entram em vigor na próxima sessão.",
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
