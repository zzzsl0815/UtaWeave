"use strict";
const byId = id => document.getElementById(id);
const audio = byId("audio");
const seek = byId("seek");
const list = byId("songs");
const canvas = byId("wave");
const buttons = [...document.querySelectorAll("[data-voice]")];
let catalog = [];
let song;
let voice = "dx";
let pendingSeek = null;
let request = 0;

const normal = value => value.normalize("NFKC").toLowerCase().replace(/\s+/g, "");
const format = seconds => {
  const total = Math.floor(Math.max(0, Number(seconds) || 0));
  return Math.floor(total / 60) + ":" + String(total % 60).padStart(2, "0");
};
const rendition = () => song.voices[voice];
function message(text = "") {
  byId("notice").textContent = text;
  byId("notice").hidden = !text;
}
function showPlayState() {
  const playing = !audio.paused && !audio.ended;
  byId("play").setAttribute("aria-label", playing ? "暂停" : "播放");
  byId("playicon").textContent = playing ? "Ⅱ" : "▶";
}
function timeline() {
  if (!song) return;
  const take = rendition();
  const time = pendingSeek ?? audio.currentTime;
  const length = Number.isFinite(audio.duration) ? audio.duration : take.seconds;
  seek.max = length;
  seek.value = time;
  seek.setAttribute("aria-valuetext", format(time) + " / " + format(length));
  byId("time").textContent = format(time);
  byId("duration").textContent = format(length);
  const rect = canvas.getBoundingClientRect();
  const scale = window.devicePixelRatio || 1;
  const width = Math.round(rect.width * scale);
  const height = Math.round(rect.height * scale);
  if (!width || !height) return;
  if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, width, height);
  const step = width / take.wave.length;
  const cursor = width * Math.min(1, time / length);
  take.wave.forEach((amplitude, i) => {
    const h = Math.max(2 * scale, height * .84 * amplitude / 100);
    ctx.fillStyle = i * step < cursor ? "#a5351f" : "#9baa91";
    ctx.fillRect(i * step, (height-h)/2, Math.max(1, step*.68), h);
  });
  ctx.fillStyle = "#a5351f";
  ctx.fillRect(Math.min(cursor, width - 2 * scale), 1, 2 * scale, height-2);
}
function showCatalog() {
  const needle = normal(byId("filter").value);
  const matches = catalog.filter(item => normal([item.title, item.artist, item.id].join(" ")).includes(needle));
  const rows = matches.map(item => {
    const button = document.createElement("button");
    button.className = "song";
    button.type = "button";
    button.dataset.id = item.id;
    if (item === song) button.setAttribute("aria-current", "true");
    const number = document.createElement("span");
    number.className = "num";
    number.textContent = item.id.slice(5);
    const name = document.createElement("span");
    name.className = "name";
    name.lang = "ja";
    const title = document.createElement("b");
    title.textContent = item.title;
    const artist = document.createElement("small");
    artist.textContent = item.artist;
    name.append(title, artist);
    const length = document.createElement("span");
    length.className = "len";
    length.textContent = format(item.voices[voice].seconds);
    button.append(number, name, length);
    return button;
  });
  list.replaceChildren(...rows);
  byId("count").textContent = needle ? matches.length + " / " + catalog.length + " 首" : catalog.length + " 首";
  byId("empty").hidden = Boolean(rows.length);
}
function correspondingTime(before, after, time) {
  const i = Math.max(0, before.starts.findLastIndex(start => start <= time));
  const end = before.starts[i+1] ?? before.seconds;
  const fraction = Math.max(0, Math.min(1, (time-before.starts[i])/(end-before.starts[i])));
  return after.starts[i] + fraction*((after.starts[i+1] ?? after.seconds)-after.starts[i]);
}
function play() {
  const id = request;
  message();
  audio.play().catch(error => {
    if (id === request && error.name !== "AbortError") message("未能开始播放，请再点一次播放或检查网络。");
  });
}
function select(item, key, autoplay, keepPosition = false) {
  const position = keepPosition && song === item
    ? correspondingTime(rendition(), item.voices[key], pendingSeek ?? audio.currentTime) : 0;
  request++;
  audio.pause();
  song = item;
  voice = key;
  pendingSeek = position;
  byId("track-title").textContent = item.title;
  byId("track-id").textContent = item.id.toUpperCase();
  byId("artist").textContent = "原曲艺人 · " + item.artist;
  buttons.forEach(button => button.setAttribute("aria-pressed", String(button.dataset.voice === key)));
  audio.src = item.voices[key].url;
  audio.load();
  message();
  history.replaceState(null, "", "#"+item.id+"-"+key);
  showCatalog();
  showPlayState();
  timeline();
  if (autoplay) play();
}
list.addEventListener("click", event => {
  const button = event.target.closest("button[data-id]");
  if (!button) return;
  const item = catalog.find(item => item.id === button.dataset.id);
  if (item === song) { if (audio.paused) play(); else audio.pause(); }
  else select(item, voice, true);
  list.querySelector('[aria-current="true"]')?.focus({preventScroll:true});
});
buttons.forEach(button => button.addEventListener("click", () => {
  if (song && voice !== button.dataset.voice) select(song, button.dataset.voice, !audio.paused, true);
}));
byId("filter").addEventListener("input", showCatalog);
byId("play").addEventListener("click", () => { if (song) { if (audio.paused) play(); else audio.pause(); } });
function move(delta) {
  if (!song) return;
  const item = catalog[(catalog.indexOf(song) + delta + catalog.length) % catalog.length];
  select(item, voice, true);
  const row = list.querySelector('[aria-current="true"]');
  if (row) list.scrollTop += row.getBoundingClientRect().top - list.getBoundingClientRect().top - list.clientHeight/2 + row.offsetHeight/2;
}
byId("prev").addEventListener("click", () => move(-1));
byId("next").addEventListener("click", () => move(1));
seek.addEventListener("input", () => {
  const value = Number(seek.value);
  if (audio.readyState >= 1) { pendingSeek = null; audio.currentTime = value; } else pendingSeek = value;
  timeline();
});
audio.addEventListener("loadedmetadata", () => {
  if (pendingSeek !== null) {
    const target = Math.min(pendingSeek, audio.duration);
    pendingSeek = null;
    if (target > 0) audio.currentTime = target;
  }
  timeline();
});
audio.addEventListener("timeupdate", timeline);
for (const event of ["pause","play","ended"]) audio.addEventListener(event, showPlayState);
audio.addEventListener("error", () => message("音频加载失败，请重新选择歌曲或刷新页面。"));
new ResizeObserver(timeline).observe(canvas);
async function init() {
  try {
    const response = await fetch("./songs.json?mix=2");
    if (!response.ok) throw Error("catalog");
    catalog = await response.json();
    const match = location.hash.match(/^#(itako\d\d)-(dx|ys)$/);
    const initial = catalog.find(item => item.id === (match?.[1] || "itako28")) || catalog[0];
    select(initial, match?.[2] || "dx", false);
  } catch { message("曲目目录加载失败，请刷新页面后重试。"); }
}
init();
