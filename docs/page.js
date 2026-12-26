const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const WHO = { agent: "Agent server", app: "Your app", caller: "Caller" };
const LABELS = { interruption: "signals an interruption", ping: "sends a ping", "raw frame": "sends", transcript: "sends what the caller said", pong: "answers the ping", hears: "hears", speaks: "sends speech" };

const WORDS = { 6: "Six", 10: "Ten" };

let scenarios = [];
let current;
let mode = "sync";

const outcome = (s) => (s.control ? "control" : s.runs["guard-sync"].ok && s.runs["guard-async"].ok ? "fixed" : "sdk");
const GROUPS = [
  ["fixed", "Goes wrong, and the guard fixes it"],
  ["sdk", "Goes wrong, and needs a change in the SDK"],
  ["control", "Works already"],
];

function strip(name, run, scenario) {
  const list = el("ol", { className: "lanes" });
  for (const [time, who, kind, detail] of run.trace) {
    const ended = kind === "call ended";
    list.append(
      el("li", { className: ended ? "ended" : who },
        el("time", {}, `${time.toFixed(2)}s`),
        el("div", { className: "bubble" }, el("b", {}, `${WHO[who]} ${LABELS[kind] ?? kind}`), detail)));
  }
  if (!run.ok) {
    list.append(el("li", { className: "missing" }, el("time"),
      el("div", { className: "bubble" }, el("b", {}, "Never happened"), scenario.expected)));
  }
  const verdict = el("span", { className: run.ok ? "" : "bad" }, run.ok ? "as expected" : "goes wrong");
  return el("div", {}, el("h4", {}, `${name}: `, verdict), list);
}

function render() {
  $("title").textContent = current.title;
  $("expected").textContent = `What should happen: ${current.expected}`;
  $("pair").replaceChildren(
    strip("SDK alone", current.runs[`sdk-${mode}`], current),
    strip("With the guard", current.runs[`guard-${mode}`], current));
  $("reported").replaceChildren();
  if (current.reported) {
    $("reported").append("Already covered by ElevenLabs or its contributors: ",
      el("a", { href: current.reported }, current.reported.replace("https://", "")));
  } else if (!current.control) {
    $("reported").append("I found no report of this in the SDK's issue tracker on 26 December 2026.");
  }
  for (const button of document.querySelectorAll("#list button")) {
    button.setAttribute("aria-current", button.dataset.id === current.id);
  }
  $("select").value = current.id;
}

function choose(id) {
  current = scenarios.find((s) => s.id === id) ?? scenarios.find((s) => outcome(s) === "fixed");
  history.replaceState(null, "", `#${current.id}`);
  render();
}

function buildPicker() {
  for (const [key, label] of GROUPS) {
    const members = scenarios.filter((s) => outcome(s) === key);
    $("list").append(el("div", { className: "group" }, el("p", {}, label),
      ...members.map((s) => {
        const button = el("button", { type: "button", onclick: () => choose(s.id) }, s.title);
        button.dataset.id = s.id;
        return button;
      })));
    $("select").append(el("optgroup", { label }, ...members.map((s) => el("option", { value: s.id }, s.title))));
  }
  $("select").onchange = (event) => choose(event.target.value);
  for (const button of document.querySelectorAll("[data-mode]")) {
    button.onclick = () => {
      mode = button.dataset.mode;
      for (const other of document.querySelectorAll("[data-mode]")) other.setAttribute("aria-pressed", other === button);
      render();
    };
  }
}

function drawFreeze({ counts, limit_s, system, python }) {
  const total = Object.values(counts.sdk).reduce((a, b) => a + b);
  $("freeze-text").textContent = `Each square is one process that made one AsyncConversation call with one tool result on ${system}, Python ${python}. `
    + `Red squares had still not exited after ${limit_s} seconds.`;
  const names = ["SDK alone", "SDK, tools given the conversation's loop", "With the guard, on the same loop"];
  for (const [index, { frozen }] of Object.values(counts).entries()) {
    const cells = el("div", { className: "cells", ariaHidden: "true" },
      ...Array.from({ length: total }, (_, i) => el("i", { className: i < frozen ? "frozen" : "" })));
    $("freeze-grids").append(el("div", { className: "grid-row" }, el("p", {}, `${names[index]}: ${frozen} of ${total} froze`), cells));
  }
}

const load = async (file) => {
  const response = await fetch(file);
  if (!response.ok) throw new Error(`${file}: ${response.status}`);
  return response.json();
};

try {
  const [results, freeze] = await Promise.all([load("results.json"), load("freeze.json")]);
  scenarios = results.scenarios;
  const wrong = scenarios.filter((s) => !s.control).length;
  const fixed = scenarios.filter((s) => outcome(s) === "fixed").length;
  $("sdk").textContent = results.sdk;
  $("summary").textContent = `${WORDS[wrong] ?? wrong} go wrong, and several leave nothing in the log. A small guard, using only the SDK's public API, fixes ${WORDS[fixed]?.toLowerCase() ?? fixed} of them.`;
  buildPicker();
  choose(location.hash.slice(1));
  drawFreeze(freeze);
} catch (error) {
  $("pair").replaceChildren(el("p", {}, "The recorded calls did not load. Reload the page, or read docs/results.json in the repository."));
  console.error(error);
}
