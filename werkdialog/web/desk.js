"use strict";
const $ = (id) => document.getElementById(id);
const pages = {
  desk: "Störung melden",
  search: "Wissenssuche",
  tickets: "Ticketübersicht",
  results: "Messwerte",
};
const phase = {
  listening: "Aufnahme",
  confirm: "Bestätigung offen",
  created: "Erstellt",
  cancelled: "Abgebrochen",
  handoff: "Manuelle Klärung",
};
const methods = {
  text: "Volltext",
  vector: "pgvector",
  rrf: "Rangfusion",
  hybrid: "Hybrid mit Neusortierung",
};
let retry,
  state,
  busy = false,
  playing = null,
  active = "desk",
  recorder = null;
const el = (tag, value, cls) => {
  let x = document.createElement(tag);
  if (value !== undefined) x.textContent = value;
  if (cls) x.className = cls;
  return x;
};
function button(label, fn, cls) {
  let b = el("button", label, cls);
  b.type = "button";
  b.onclick = fn;
  return b;
}
function signal(text, moving = false) {
  $("mode").textContent = text;
  $("wave").classList.toggle("moving", moving);
}
function error(message) {
  $("alert").hidden = false;
  $("alert").className = "error";
  $("alert").textContent = message;
}
async function request(path, data, type = "application/json", binary = false) {
  const response = await fetch(
    "/v1/" + path,
    data === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": type },
          body: type === "application/json" ? JSON.stringify(data) : data,
        },
  );
  if (!response.ok) {
    const e = await response.json().catch(() => ({}));
    throw Error(e.detail || "Dienst nicht verfügbar.");
  }
  return binary ? response.blob() : response.json();
}
function lock() {
  document
    .querySelectorAll("button,input,select")
    .forEach((n) => (n.disabled = busy || !!recorder));
  if (recorder) $("listen").disabled = false;
  if (
    active === "desk" &&
    (!state || !["confirm", "listening"].includes(state.phase))
  ) {
    $("listen").disabled = true;
    $("send").querySelector("button").disabled = true;
    $("text").disabled = true;
  }
}
async function work(fn, msg) {
  if (busy) return;
  busy = true;
  lock();
  $("alert").className = "";
  $("alert").hidden = !msg;
  $("alert").textContent = msg || "";
  try {
    await fn();
    $("alert").hidden = true;
  } catch (e) {
    error(e.message);
    signal("Bitte erneut versuchen");
  } finally {
    busy = false;
    lock();
  }
}
function stopAudio() {
  if (playing) {
    playing.pause();
    URL.revokeObjectURL(playing.src);
    playing = null;
  }
  signal("Bereit");
}
async function play(blob) {
  stopAudio();
  const url = URL.createObjectURL(blob);
  playing = new Audio(url);
  playing.onended = () => {
    if (playing?.src === url) stopAudio();
  };
  playing.onerror = () => {
    stopAudio();
    error("Wiedergabe fehlgeschlagen.");
  };
  await playing.play();
  signal("Wiedergabe", true);
}
function bubble(who, text, own = false) {
  const wrap = el("div", undefined, "bubble" + (own ? " you" : ""));
  wrap.append(el("strong", who), document.createTextNode(text));
  $("messages").append(wrap);
  $("messages").scrollTop = $("messages").scrollHeight;
}
function draw(reply) {
  state = reply;
  const src = reply.source;
  const confirm = reply.phase === "confirm";
  const closed = !["confirm", "listening"].includes(reply.phase);
  bubble("WerkDialog", reply.message);
  $("phase").textContent = phase[reply.phase];
  $("place").textContent = $("station").selectedOptions[0].textContent;
  $("issueNo").textContent = reply.ticket_id
    ? "#" + reply.ticket_id.slice(0, 8).toUpperCase()
    : closed
      ? phase[reply.phase]
      : "Entwurf";
  $("describe").textContent = src
    ? src.title
    : closed
      ? "Vorgang beendet"
      : "Per Sprache oder Text";
  $("source").textContent = src
    ? src.code + " · Version " + src.revision + " · " + src.team
    : "Passende Quelle im Handbuch";
  $("confirm").textContent = closed
    ? reply.ticket_id
      ? "In der Ticketübersicht gespeichert"
      : "Kein Auftrag erstellt"
    : "Erst nach ausdrücklicher Zustimmung";
  $("stepper")
    .querySelectorAll("li")
    .forEach(
      (li, i) =>
        (li.className =
          i === 0 || reply.ticket_id || (confirm && i < 3)
            ? "done"
            : !closed && i === (confirm ? 3 : 1)
              ? "current"
              : ""),
    );
  $("citation").hidden = !src;
  if (src)
    $("citation").replaceChildren(
      el("strong", "Handbuch · " + src.code),
      el("p", src.response),
    );
  $("quick").replaceChildren();
  if (!closed) {
    const choices = confirm
      ? [
          ["Ja, Ticket anlegen", "Ja bitte das Ticket erstellen."],
          ["Nein, danke", "Nein danke"],
          ["Korrektur", "Korrektur"],
        ]
      : [];
    for (const [label, value] of choices)
      $("quick").append(button(label, () => submit(value)));
    const clips = confirm
      ? [
          ["Bestätigung anhören", "yes"],
          ["Absage anhören", "no"],
        ]
      : [
          ["Hörprobe · Beleuchtung", "light"],
          ["Hörprobe · Kamera", "focus"],
        ];
    for (const [label, key] of clips)
      $("quick").append(
        button(label, () =>
          work(async () => {
            const blob = await request(
              "samples/" + key,
              undefined,
              undefined,
              true,
            );
            await play(blob);
            await transcribe(blob);
          }, "Piper erzeugt Sprache. Whisper prüft die Aufnahme …"),
        ),
      );
  } else if (reply.ticket_id)
    $("quick").append(button("Zum Ticket", () => navigate("tickets")));
  $("text").value = "";
  $("hint").textContent = closed
    ? "Zum Fortfahren ein neues Gespräch starten."
    : "Transkript vor dem Senden prüfen. Ausschließlich synthetische Angaben verwenden.";
  lock();
}
async function start() {
  stopAudio();
  retry = null;
  const result = await request("calls", { station: $("station").value });
  $("messages").replaceChildren();
  draw(result);
}
async function transcribe(blob) {
  const r = await request("speech", blob, "audio/wav");
  if (!r.text)
    throw Error("Kein eindeutiges Sprachsignal. Bitte erneut aufnehmen.");
  $("text").value = r.text;
  $("hint").textContent =
    "Erkannt in " +
    r.recognition_ms +
    " ms · " +
    (r.audio_ms / 1000).toFixed(1) +
    " s Audio. Text vor dem Senden prüfen.";
}
function submit(value) {
  if (!value.trim()) return;
  stopAudio();
  work(async () => {
    // If the server committed but the reply was lost, replay the same command.
    if (!retry || retry.text !== value || retry.version !== state.version)
      retry = {
        version: state.version,
        command_id: crypto.randomUUID(),
        text: value,
      };
    const next = await request("calls/" + state.id + "/turn", retry);
    retry = null;
    bubble("Eingabe", value, true);
    draw(next);
  }, "Prüfe Meldung und Gesprächsstand …");
}
$("send").onsubmit = (e) => {
  e.preventDefault();
  submit($("text").value);
};
$("restart").onclick = () => work(start);
$("hear").onclick = () => {
  if (playing) {
    stopAudio();
    return;
  }
  work(
    async () =>
      play(
        await request(
          "calls/" + state.id + "/audio/" + state.version,
          undefined,
          undefined,
          true,
        ),
      ),
    "Sprachausgabe wird vorbereitet …",
  );
};
$("station").onchange = () =>
  work(async () => {
    await start();
    if (active === "search") await search();
  });
function waveFile(parts, rate) {
  const length = parts.reduce((s, p) => s + p.length, 0);
  const data = new DataView(new ArrayBuffer(44 + length * 2));
  const word = (pos, text) =>
    Array.from(text).forEach((ch, i) =>
      data.setUint8(pos + i, ch.charCodeAt(0)),
    );
  const n = (pos, value) => data.setUint32(pos, value, true);
  word(0, "RIFF");
  n(4, 36 + length * 2);
  word(8, "WAVEfmt ");
  n(16, 16);
  n(20, 65537);
  n(24, rate);
  n(28, rate * 2);
  n(32, 1048578);
  word(36, "data");
  n(40, length * 2);
  let offset = 44;
  for (const part of parts)
    for (const sample of part) {
      data.setInt16(
        offset,
        Math.max(-32768, Math.min(32767, Math.round(sample * 32768))),
        true,
      );
      offset += 2;
    }
  return new Blob([data.buffer], { type: "audio/wav" });
}
async function beginMic() {
  stopAudio();
  if (!navigator.mediaDevices?.getUserMedia)
    throw Error("Das Mikrofon benötigt localhost oder HTTPS.");
  const ctx = new AudioContext({ sampleRate: 16000 });
  let stream;
  try {
    await ctx.audioWorklet.addModule("/ui/recorder.js");
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true },
    });
    await ctx.resume();
    const source = ctx.createMediaStreamSource(stream),
      sink = new AudioWorkletNode(ctx, "capture");
    const chunks = [];
    sink.port.onmessage = (e) => chunks.push(e.data);
    source.connect(sink);
    sink.connect(ctx.destination);
    recorder = {
      ctx,
      stream,
      source,
      sink,
      chunks,
      timer: setTimeout(() => work(endMic), 16000),
    };
    $("micText").textContent = "Stoppen";
    signal("Aufnahme · max. 16 s", true);
  } catch (e) {
    if (stream) stream.getTracks().forEach((t) => t.stop());
    await ctx.close();
    throw Error("Mikrofon nicht verfügbar. Hörprobe oder Text verwenden.");
  }
}
async function endMic() {
  const rec = recorder;
  if (!rec) return;
  recorder = null;
  clearTimeout(rec.timer);
  rec.stream.getTracks().forEach((t) => t.stop());
  rec.source.disconnect();
  rec.sink.disconnect();
  const rate = rec.ctx.sampleRate;
  await rec.ctx.close();
  $("micText").textContent = "Aufnahme starten";
  signal("Spracherkennung", true);
  await transcribe(waveFile(rec.chunks, rate));
  signal("Text prüfen");
}
$("listen").onclick = () => work(recorder ? endMic : beginMic);
async function readPlate(blob) {
  const r = await request("ocr", blob, "application/octet-stream");
  const box = $("scanResult");
  box.replaceChildren(
    el(
      "p",
      r.reason + " · Kontrast " + r.contrast + " · Schärfe " + r.sharpness,
    ),
  );
  if (r.station)
    box.append(
      button(r.station + " für neues Gespräch übernehmen", () =>
        work(async () => {
          $("station").value = r.station;
          await start();
          box.replaceChildren();
        }),
      ),
    );
}
$("scan").onclick = () =>
  work(
    async () =>
      readPlate(await request("plates/2", undefined, undefined, true)),
    "Lese die Stationskennung …",
  );
$("upload").onclick = () => $("photo").click();
$("photo").onchange = (e) => {
  const file = e.target.files[0];
  if (file) work(() => readPlate(file), "Lese Bild …");
  e.target.value = "";
};
async function search() {
  const r = await request("search", {
    station: $("station").value,
    mode: $("method").value,
    query: $("question").value,
  });
  $("hits").replaceChildren(
    el(
      "p",
      !r.hits.length
        ? "Kein Treffer."
        : r.eligible === false
          ? "Kein ausreichend belegter Vorschlag."
          : "Treffer nach Rang geordnet",
    ),
  );
  for (const h of r.hits) {
    const d = el("div", undefined, "hit"),
      a = h.source;
    d.append(
      el("b", a.code + " · " + a.title),
      el("p", a.response),
      el(
        "span",
        "Volltextrang " +
          (h.rank_text || "–") +
          "  /  Vektorrang " +
          (h.rank_vector || "–") +
          "  /  Kosinus " +
          (h.rank_vector ? h.cosine.toFixed(3) : "–") +
          "  /  Team " +
          a.team,
        "muted",
      ),
    );
    $("hits").append(d);
  }
}
$("find").onsubmit = (e) => {
  e.preventDefault();
  work(search);
};
function table(id, labels, records) {
  const t = el("table");
  const row = (values, header = false) => {
    const tr = el("tr");
    for (const v of values) {
      const td = el(header ? "th" : "td");
      td.append(v ?? "–");
      tr.append(td);
    }
    t.append(tr);
  };
  row(labels, true);
  records.forEach((r) => row(r));
  $(id).replaceChildren(t);
}
async function tickets() {
  const list = await request("tickets");
  if (!list.length) {
    $("queue").replaceChildren(
      el(
        "p",
        "Noch keine Tickets. Zuerst eine Störung erfassen und bestätigen.",
      ),
    );
    return;
  }
  table(
    "queue",
    ["Ticket", "Station", "Störung", "Team", "Status", "Nächster Schritt"],
    list.map((t) => [
      "#" + t.id.slice(0, 8).toUpperCase(),
      t.station,
      t.title,
      t.team,
      { open: "Offen", assigned: "In Arbeit", resolved: "Erledigt" }[t.status],
      t.status === "resolved"
        ? "–"
        : button(t.status === "open" ? "Übernehmen" : "Abschließen", () =>
            work(async () => {
              await request("tickets/" + t.id, {
                status: t.status === "open" ? "assigned" : "resolved",
              });
              await tickets();
            }),
          ),
    ]),
  );
}
$("refresh").onclick = () => work(tickets);
async function results() {
  const r = await request("benchmarks"),
    report = r[$("asrReport").value],
    v = report.results,
    s = r[$("searchReport").value].results;
  table(
    "rankings",
    ["Verfahren", "Rang 1", "Top 3", "Median"],
    Object.keys(methods).map((k) => [
      methods[k],
      s[k].first + " / " + s[k].questions,
      s[k].top3 + " / " + s[k].questions,
      s[k].median_ms + " ms",
    ]),
  );
  $("gateInfo").textContent =
    "Mit Mindestanforderungen wurden " +
    s.hybrid_after_gate.correct +
    " von " +
    s.hybrid.questions +
    " Störungen richtig zugeordnet. Bei " +
    s.hybrid_after_gate.abstained +
    " von " +
    s.hybrid_after_gate.unknown +
    " fachfremden Fragen wurde kein Vorschlag angezeigt.";
  $("speechStats").textContent =
    v.correct_article +
    " / " +
    v.service_cases +
    " Störungen richtig zugeordnet · " +
    (v.word_error_rate * 100).toFixed(1) +
    " % Wortfehlerrate · " +
    v.median_asr_ms +
    " ms mediane Erkennungszeit. Synthetische Sprache, PCMU mit 8 kHz.";
  table(
    "transcripts",
    ["Sprachprobe", "Whisper", "Soll", "Entscheidung"],
    report.examples.map((x) => [
      x.input,
      x.recognized,
      x.expected,
      el(
        "span",
        x.decision || "Offen",
        x.expected === x.decision ? "tag" : "bad",
      ),
    ]),
  );
}
$("searchReport").onchange = () => work(results);
$("asrReport").onchange = () => work(results);
function navigate(id) {
  stopAudio();
  active = id;
  $("pageTitle").textContent = pages[id];
  Object.keys(pages).forEach((x) => ($(x).hidden = x !== id));
  $("headTools").hidden = !["desk", "search"].includes(id);
  $("restart").hidden = id !== "desk";
  document
    .querySelectorAll("[data-page]")
    .forEach((b) => b.classList.toggle("selected", b.dataset.page === id));
  if (id !== "desk") work({ tickets, search, results }[id]);
  else lock();
}
document
  .querySelectorAll("[data-page]")
  .forEach((b) => (b.onclick = () => navigate(b.dataset.page)));
for (let i = -38; i <= 38; i++) {
  const b = el("i");
  const strength = Math.exp(-((i / 24) ** 2));
  b.style.height =
    4 +
    strength *
      (23 +
        69 *
          (Math.sin(i * 0.72) * 0.5 + 0.5) *
          (0.76 + 0.23 * Math.cos(i * 0.32))) +
    "%";
  b.style.opacity = 0.32 + 0.68 * strength;
  b.style.animationDelay = i * 0.054 + "s";
  $("wave").append(b);
}
work(async () => {
  const r = await request("healthz");
  $("health").textContent = "Lokal · " + r.articles + " Artikel";
  await start();
});
