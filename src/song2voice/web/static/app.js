"use strict";
const $ = (id) => document.getElementById(id);
const form = $("upload");
const stages = {
  queued: "等待生成",
  separate: "分离人声并去混响",
  select_reference: "筛选音色参考",
  sing: "生成唱句",
  select_take: "核对发音、音高和时值",
  retake: "补唱",
  join: "拼接唱句",
  complete: "已完成",
  failed: "生成失败",
};
let active = new URLSearchParams(location.search).get("job");
let timer, playingJob;
function timeLabel(t) {
  return Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");
}
async function get(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw Error("无法读取任务");
  return r.json();
}
function select(id) {
  active = id;
  const url = new URL(location.href);
  url.searchParams.set("job", id);
  history.replaceState(null, "", url);
  clearTimeout(timer);
  refresh();
}
async function recent() {
  const jobs = await get("/api/jobs");
  const menu = $("previous");
  menu.replaceChildren(new Option("选择任务", ""));
  for (const j of jobs)
    menu.add(new Option(j.title + " · " + (stages[j.stage] || j.stage), j.id));
  menu.value = active || "";
  $("history").hidden = !jobs.length;
}
function clearAudio() {
  if (!playingJob) return;
  for (const p of [$("vocal"), $("ref")]) {
    p.pause();
    p.removeAttribute("src");
    p.load();
  }
  playingJob = null;
}
async function refresh() {
  if (!active) return;
  const id = active;
  try {
    const job = await get("/api/jobs/" + id);
    if (active !== id) return;
    $("result").hidden = false;
    $("title").textContent = job.title;
    const progress =
      ["sing", "retake"].includes(job.stage) && job.total
        ? " " + job.completed + " / " + job.total
        : "";
    $("state").textContent = (stages[job.stage] || job.stage) + progress;
    $("error").hidden = job.stage !== "failed";
    $("error").textContent = job.error || "";
    $("audio").hidden = job.stage !== "complete";
    if (playingJob !== id) clearAudio();
    if (job.stage === "complete" && playingJob !== id) {
      const base = "/media/" + id + "/";
      $("vocal").src = base + "preview.mp3";
      $("ref").src = base + "reference.wav";
      $("download").href = base + "vocal.wav";
      $("download").download = job.title + "-人声.wav";
      const w = job.reference.window;
      $("window").textContent =
        "原文件 " +
        timeLabel(w.start_seconds) +
        " – " +
        timeLabel(w.end_seconds);
      playingJob = id;
    }
    if (job.stage === "complete" || job.stage === "failed") {
      await recent();
      return;
    }
  } catch (e) {
    if (active !== id) return;
    $("upload-status").textContent = e.message;
  }
  if (active === id) timer = setTimeout(refresh, 2200);
}
for (const input of form.querySelectorAll("input[type=file]")) {
  const box = input.closest("label");
  input.onchange = () => {
    box.querySelector(".choose").textContent =
      input.files[0]?.name ||
      (input.name === "midi" ? "选择 MIDI 文件" : "选择音频文件");
  };
  input.ondragenter = () => box.classList.add("over");
  input.ondragleave = input.ondrop = () => box.classList.remove("over");
}
form.onsubmit = async (e) => {
  e.preventDefault();
  $("submit").disabled = true;
  $("upload-status").textContent = "正在上传…";
  try {
    const r = await fetch("/api/jobs", {
      method: "POST",
      body: new FormData(form),
    });
    const data = await r.json();
    if (!r.ok) throw Error(data.error || "上传失败");
    $("upload-status").textContent = "";
    select(data.id);
    await recent();
  } catch (e) {
    $("upload-status").textContent = e.message;
  } finally {
    $("submit").disabled = false;
  }
};
$("previous").onchange = (e) => {
  if (e.target.value) select(e.target.value);
};
for (const [a, b] of [
  [$("vocal"), $("ref")],
  [$("ref"), $("vocal")],
])
  a.onplay = () => b.pause();
recent().catch(() => {});
if (active) refresh();
