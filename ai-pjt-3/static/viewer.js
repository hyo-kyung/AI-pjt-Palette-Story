"use strict";

const viewer = $("course-viewer");
const viewerSurface = $("viewer-surface");
const sentenceSegmenter = typeof Intl.Segmenter === "function" ? new Intl.Segmenter(undefined, { granularity: "sentence" }) : null;
let viewedCourse;
let workIndex;
let workDuration;
let curationSentences = [];
let remaining;
let endsAt;
let ticker;

function updateViewerClock(now = performance.now()) {
  if (endsAt !== null) remaining = Math.max(0, endsAt - now);
  const seconds = Math.ceil(remaining / 1000);
  $("viewer-time").textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  $("viewer-progress").value = workDuration - remaining;
  const sentenceIndex = Math.min(curationSentences.length - 1,
    Math.floor((workDuration - remaining) * curationSentences.length / workDuration));
  const sentence = curationSentences[sentenceIndex] ?? "";
  const caption = $("viewer-curation");
  if (caption.textContent !== sentence) caption.textContent = sentence;
}

function describeForViewing(work) {
  const description = koreanDescription(work)?.trim();
  if (description) {
    const sentences = sentenceSegmenter ? Array.from(sentenceSegmenter.segment(description), ({ segment }) => segment)
      : description.split(/(?<=[.!?…。！？])\s+/u);
    return [...new Set(sentences.map((sentence) => sentence.trim()).filter(Boolean))].slice(0, 6);
  }
  return artworkFacts(work);
}

function viewerArtwork(work) {
  const stage = $("viewer-art");
  const source = artworkImage(work);
  const unavailable = () => stage.replaceChildren(element("p", "표시할 수 있는 공개 이미지가 없어요.", "muted"));
  if (!source) {
    unavailable();
    return;
  }
  const frame = element("figure", "", "viewer-frame");
  const image = element("img");
  image.alt = work.title;
  image.addEventListener("error", () => { if (stage.contains(image)) unavailable(); });
  image.src = source;
  frame.append(image);
  stage.replaceChildren(frame);
}

function showViewerWork(index, playing, start = performance.now()) {
  workIndex = index;
  const work = viewedCourse.works[workIndex];
  workDuration = work.minutes * 60000;
  curationSentences = describeForViewing(work);
  remaining = workDuration;
  endsAt = playing ? start + workDuration : null;
  viewerArtwork(work);
  $("viewer-work").textContent = work.title;
  $("viewer-meta").textContent = [work.artist, work.year, museums[work.museum]].filter(Boolean).join(" · ");
  $("viewer-source").replaceChildren(...[work.url && safeLink("소장처에서 보기", work.url), imageCredit(work)].filter(Boolean));
  const notes = workDescription(work);
  const descriptionBody = notes.querySelector("p");
  descriptionBody.classList.add("viewer-description");
  descriptionBody.tabIndex = 0;
  const chips = work.palette?.length ? work.palette : work.color?.clusters;
  $("viewer-notes").replaceChildren(...[notes, chips?.length && palette(chips)].filter(Boolean));
  $("viewer-position").textContent = `${workIndex + 1} / ${viewedCourse.works.length} · ${work.minutes}분`;
  navigationButtons("viewer", workIndex, viewedCourse.works.length);
  $("viewer-pause").textContent = playing ? "일시정지" : "계속 감상";
  $("viewer-progress").max = workDuration;
  updateViewerClock(start);
  if (!koreanDescription(work)) {
    const courseAtStart = viewedCourse;
    loadKoreanDescription(work).then((description) => {
      if (!description || viewedCourse !== courseAtStart || workIndex !== index || $("viewer-content").hidden) return;
      curationSentences = describeForViewing(work);
      updateViewerClock();
    });
  }
}

function finishViewer() {
  clearInterval(ticker);
  endsAt = null;
  $("viewer-content").hidden = true;
  $("viewer-complete").hidden = false;
  $("viewer-total").textContent = `${viewedCourse.works.length}점 · 배정 시간 ${viewedCourse.minutes}분`;
  $("viewer-complete-title").focus();
}

function tickViewer() {
  const now = performance.now();
  while (endsAt !== null && now >= endsAt) {
    if (workIndex === viewedCourse.works.length - 1) {
      finishViewer();
      return;
    }
    showViewerWork(workIndex + 1, true, endsAt);
  }
  updateViewerClock(now);
}

function startViewing() {
  clearInterval(ticker);
  $("viewer-content").hidden = false;
  $("viewer-complete").hidden = true;
  info("viewer-status", "");
  showViewerWork(0, true);
  ticker = setInterval(tickViewer, 200);
  $("viewer-work").focus();
}

function openCourseViewer(selected) {
  if (!selected?.works.length || selected.works.some((work) => !Number.isFinite(work.minutes) || work.minutes <= 0)) return;
  viewedCourse = selected;
  $("viewer-course").textContent = selected.title;
  $("viewer-fullscreen").hidden = !document.fullscreenEnabled || !viewerSurface.requestFullscreen;
  viewer.showModal();
  startViewing();
}

function moveViewer(offset) {
  const next = workIndex + offset;
  if (!viewedCourse || $("viewer-content").hidden || next < 0 || next >= viewedCourse.works.length) return;
  showViewerWork(next, endsAt !== null);
}

function toggleViewer() {
  if (!viewedCourse || $("viewer-content").hidden) return;
  if (endsAt === null) {
    endsAt = performance.now() + remaining;
    $("viewer-pause").textContent = "일시정지";
  } else {
    updateViewerClock();
    endsAt = null;
    $("viewer-pause").textContent = "계속 감상";
  }
}

$("viewer-prev").addEventListener("click", () => moveViewer(-1));
$("viewer-next").addEventListener("click", () => moveViewer(1));
$("viewer-pause").addEventListener("click", toggleViewer);
$("viewer-replay").addEventListener("click", startViewing);
$("viewer-fullscreen").addEventListener("click", async () => {
  try {
    if (document.fullscreenElement === viewerSurface) await document.exitFullscreen();
    else await viewerSurface.requestFullscreen();
  } catch (_) {
    info("viewer-status", "이 브라우저에서 전체화면을 열 수 없어요.", true);
  }
});
document.addEventListener("fullscreenchange", () => {
  $("viewer-fullscreen").textContent = document.fullscreenElement === viewerSurface ? "전체화면 종료" : "전체화면";
});
viewer.addEventListener("keydown", (event) => {
  if (event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault();
    moveViewer(event.key === "ArrowLeft" ? -1 : 1);
  } else if (event.code === "Space" && !event.target.closest("button, a, summary, .viewer-description")) {
    event.preventDefault();
    if (!event.repeat) toggleViewer();
  }
});
viewer.addEventListener("close", () => {
  clearInterval(ticker);
  endsAt = null;
  viewedCourse = null;
  if (document.fullscreenElement === viewerSurface) document.exitFullscreen().catch(() => {});
});
