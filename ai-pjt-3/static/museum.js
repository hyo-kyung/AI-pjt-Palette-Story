"use strict";

const $ = (id) => document.getElementById(id);
const tabList = document.querySelector(".menu-tabs");
const tabs = [...tabList.querySelectorAll("[data-tab]")];
const fullApp = tabs.every((tab) => $(tab.getAttribute("aria-controls")));
const sessionKey = "palette-story-session";
const resultKey = "palette-story-last-result";
const stages = { analyze: "요청 분석", plan: "작업 계획", retrieve: "작품과 색상 근거 조회", evaluate: "제약 판단", respond: "답변 구성" };
const museums = { aic: "시카고 미술관", met: "The Met" };
const names = { search_artworks: "작품 검색", artwork_details: "작품 상세", artwork_context: "작품 배경" };
let sessionId = fullApp ? sessionStorage.getItem(sessionKey) : null;
let course = null;
let showCourse = true;
let editing = null;
let openLog = null;
let activeTab;
let activePlan;

const collection = {
  cabasson: { title: "카바송 해변", original: "Beach at Cabasson (Baigne-Cul)", artist: "Henri Edmond Cross", id: "100476",
    colors: [["#E3D5C9", 28.67], ["#AEB2C9", 25.32], ["#848BAF", 20.72], ["#C7A796", 12.91], ["#987265", 12.38]] },
  bedroom: { title: "침실", original: "The Bedroom", artist: "Vincent van Gogh", id: "28560",
    colors: [["#868370", 35.54], ["#9B7212", 23.56], ["#798CAC", 22.23], ["#B0AA8C", 10.10], ["#505343", 8.56]] },
  compiegne: { title: "콩피에뉴 숲", original: "Forêt de Compiègne", artist: "Berthe Morisot", id: "53058",
    colors: [["#8C925E", 32.65], ["#A1A36D", 29.81], ["#6E7F52", 18.72], ["#B2BA8F", 11.64], ["#446038", 7.19]] },
};

const collectionImages = Object.fromEntries(Object.entries(collection).map(([name, work]) => [work.id, `/static/art/${name}.jpg`]));

function artworkImage(work) {
  if (typeof work.image === "string" && /^\/(?:static\/art\/collection\/(?:aic|met)-\d+\.jpg|api\/artworks\/(?:aic|met)\/\d+\/image)$/.test(work.image)) return work.image;
  if (work.museum === "aic" && Object.hasOwn(collectionImages, work.id)) return collectionImages[work.id];
  return typeof work.image === "string" && work.image.startsWith("https://") ? work.image : null;
}

function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function info(id, message, error = false) {
  const target = $(id);
  target.textContent = message;
  target.dataset.error = String(error);
  target.hidden = !message;
}

function safeLink(title, href) {
  if (typeof href !== "string" || !href.startsWith("https://")) return element("span", title);
  const link = element("a", title);
  link.href = href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

async function api(path, method = "GET", data) {
  const options = { method };
  if (data !== undefined) {
    options.body = JSON.stringify(data);
    options.headers = { "Content-Type": "application/json" };
  }
  const response = await fetch(`/api${path}`, options);
  if (response.status === 204) return;
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.detail || "요청을 처리하지 못했어요. 서버가 실행 중인지 확인해 주세요.");
  return result;
}

function palette(chips) {
  const row = element("span", "", "swatches color-labels");
  row.setAttribute("aria-label", "대표 색상");
  for (const chip of chips) {
    if (!/^#[\da-f]{6}$/i.test(chip.hex)) continue;
    const square = element("i");
    square.style.setProperty("--chip", chip.hex);
    square.title = `${chip.hex} · ${chip.ratio}%`;
    const sample = element("span", "", "color-chip");
    square.setAttribute("aria-hidden", "true");
    sample.append(square, element("code", chip.hex), element("small", `${chip.ratio}%`));
    row.append(sample);
  }
  return row;
}

function contextPanel(context) {
  const block = element("div", "", "work-meta");
  block.append(element("p", [context.title, context.description].filter(Boolean).join(" · ")),
    safeLink("Wikidata에서 보기", context.url));
  return block;
}

function imageCredit(work) {
  if (!work.image_source || !work.image_credit_url) return null;
  const label = [work.image_source, work.image_license].filter(Boolean).join(" · ");
  return safeLink(label, work.image_credit_url);
}

function koreanDescription(work) {
  if (work.description_ko) return work.description_ko;
  for (const text of [work.description, work.context?.description]) {
    const korean = text?.match(/[가-힣]/g)?.length || 0;
    if (korean && korean >= (text.match(/[A-Za-z]+/g)?.length || 0)) return text;
  }
  return null;
}

function artworkFacts(work) {
  const facts = [work.artist ? `${work.artist}의 작품 〈${work.title}〉입니다.` : `감상할 작품은 〈${work.title}〉입니다.`];
  if (work.year) facts.push(`작품에 기록된 제작 시기는 ${work.year}입니다.`);
  if (work.color) facts.push(`이 작품에서 ${work.color.target} 계열은 ${work.color.percent}%를 차지합니다.`);
  return facts;
}

const pendingDescriptions = new Map();

function loadKoreanDescription(work) {
  const visible = koreanDescription(work);
  if (visible || !fullApp || !(work.description || work.context?.description)) return Promise.resolve(visible);
  const path = `/artworks/${work.museum}/${encodeURIComponent(work.id)}/description`;
  if (!pendingDescriptions.has(path)) {
    const loading = api(path).then(({ description }) => description).catch(() => null)
      .finally(() => pendingDescriptions.delete(path));
    pendingDescriptions.set(path, loading);
  }
  return pendingDescriptions.get(path).then((description) => {
    if (description) work.description_ko = description;
    return description;
  });
}

function workDescription(work, includeSources = false) {
  const details = element("details", "", "work-description");
  const text = element("p", koreanDescription(work) || artworkFacts(work).join(" "));
  text.lang = "ko";
  details.append(element("summary", "작품 설명"), text);
  if (includeSources && (work.image_credit_url || work.context?.url)) {
    const sources = element("p", "", "work-sources");
    if (work.image_credit_url) sources.append(safeLink("이미지 출처", work.image_credit_url));
    if (work.context?.url) sources.append(safeLink("배경 출처", work.context.url));
    details.append(sources);
  }
  details.addEventListener("toggle", () => {
    if (details.open) loadKoreanDescription(work).then((description) => {
      if (description) text.textContent = description;
    });
  });
  return details;
}

function workCard(work) {
  const card = element("li", "", "work");
  const source = artworkImage(work);
  if (source) {
    const image = element("img");
    image.src = source;
    image.alt = work.title;
    image.loading = "lazy";
    image.addEventListener("error", () => image.replaceWith(element("span", "공개 이미지 없음", "image-unavailable")), { once: true });
    card.append(image);
  }
  const content = element("div", "", "work-body");
  const title = element("h4");
  title.append(safeLink(work.title, work.url));
  const meta = [work.artist, work.year, museums[work.museum], work.minutes && `${work.minutes}분`].filter(Boolean);
  content.append(title, element("p", meta.join(" · "), "work-meta"));
  content.append(workDescription(work, true));
  const chips = work.palette?.length ? work.palette : work.color?.clusters;
  const checks = work.color_checks?.length ? work.color_checks : work.color ? [{ ...work.color, applies: true }] : [];
  if (checks.length) {
    for (const check of checks) {
      const amount = check.percent === null ? "비율 미확인" : `${check.percent}%`;
      const evidence = element("p", `${check.target} 계열 ${amount} · 기준 ${check.minimum}%`, "color-evidence");
      evidence.append(element("small", check.applies ? "판정" : "참고", "color-role"));
      content.append(evidence);
    }
  } else if (chips?.length) {
    content.append(element("p", "대표색과 픽셀 비율", "work-meta"));
  } else {
    content.append(element("p", "대표색 비율 미확인", "work-meta"));
  }
  if (chips?.length) content.append(palette(chips));
  card.append(content);
  return card;
}

function renderEvents(container, records, showDetails = false) {
  const rows = [];
  for (const { event, data } of records) {
    let line;
    let tone = "";
    let detail;
    switch (event) {
      case "run.started": line = "요청 시작"; break;
      case "stage.started": line = `${stages[data.stage]} 시작`; break;
      case "stage.finished": line = `${stages[data.stage]} ${data.ok ? "완료" : "실패"}`; break;
      case "agent.decision": line = `요청 분류 · ${data.reason}`; detail = { ...data.conditions, ...data.schedule }; break;
      case "agent.plan": line = `작업 계획 · ${data.tools.map((name) => names[name]).join(" · ")}`; detail = data; break;
      case "tool.started": line = `${names[data.tool]} · ${Object.values(data.arguments).join(" · ")}`; detail = data.arguments; break;
      case "tool.finished":
        line = `${names[data.tool]} · ${data.ms}ms · ${data.result.ok ? "완료" : data.result.error.message}`;
        tone = data.result.ok ? "" : "error";
        detail = data.result;
        break;
      case "palette.checked": line = `공개 이미지 색상 분석 · ${data.known ? "완료" : "미확인"} · ${data.ms}ms`; break;
      case "agent.replan":
        line = `재계획 ${data.number}회 · ${data.missing.join(", ")} · ${museums[data.next_search[0]]} ${data.next_search[1]}`;
        tone = "replan";
        detail = data;
        break;
      case "agent.assessed": line = `후보 ${data.candidates}점 중 ${data.selected}점 선택`; break;
      case "run.error": line = data.message; tone = "error"; break;
      case "run.finished": line = `요청 종료 · ${data.ms}ms`; break;
    }
    if (line) {
      const row = element("li", line, tone);
      if (detail && showDetails) {
        const disclosure = element("details");
        disclosure.append(element("summary", "상세 보기"), element("pre", JSON.stringify(detail, null, 2)));
        row.append(disclosure);
      }
      rows.push(row);
    }
  }
  container.replaceChildren(...rows);
}

function renderResult(reply) {
  const changedCourse = reply.course && course?.id !== reply.course.id;
  if (reply.course) course = reply.course;
  const unavailableCourse = reply.intent === "course" && reply.status === "partial";
  showCourse = !unavailableCourse;
  const body = $("answer");
  const heading = reply.course?.title || (reply.status === "error" || unavailableCourse ? "요청을 완료하지 못했어요" : "감상 안내");
  body.replaceChildren(element("h3", heading), element("p", reply.reply));
  if (reply.works.length) {
    const list = element("ol", "", "works");
    list.append(...reply.works.map(workCard));
    body.append(list);
  }
  if (reply.context) body.append(contextPanel(reply.context));
  if (reply.exclusions.length) {
    const notes = element("details");
    notes.append(element("summary", "제외된 작품과 조회 오류"));
    const items = element("ul");
    items.append(...reply.exclusions.map((reason) => element("li", reason)));
    notes.append(items);
    body.append(notes);
  }
  renderCourse();
  if (changedCourse) $("save-form").reset();
  if (reply.course && reply.schedule?.date) $("save-date").value = reply.schedule.date;
  if (reply.course && reply.schedule?.start_time) $("save-time").value = reply.schedule.start_time.slice(0, 5);
  $("save-form").hidden = !showCourse || !course;
  $("view-course").hidden = !showCourse || !course?.works.length;
  $("result").hidden = false;
  renderEvents($("request-events"), reply.events);
  $("request-trace").hidden = !reply.events.length;
}

function renderCourse() {
  const target = $("course-works");
  target.replaceChildren();
  target.hidden = !showCourse || !course;
  if (target.hidden) return;
  if ($("answer").querySelector("h3")?.textContent !== course.title) {
    target.append(element("h3", "최근 완성한 감상 코스"));
  }
  const list = element("ol", "", "works");
  list.append(...course.works.map(workCard));
  target.append(list);
}

for (const button of document.querySelectorAll("[data-prompt]")) {
  button.addEventListener("click", () => { $("prompt").value = button.dataset.prompt; $("prompt").focus(); });
}

const gallery = $("art-gallery");
const artDialog = $("art-dialog");
const artKey = (work) => `${work.museum}:${work.id}`;
let galleryCollection = [];
let displayedArtworks = [...gallery.children].map((card) => {
  const { colors, ...work } = collection[card.dataset.art];
  return { ...work, museum: "aic", url: `https://www.artic.edu/artworks/${work.id}`,
    palette: colors.map(([hex, ratio]) => ({ hex, ratio })) };
});
let artIndex = 0;

function galleryCard(work) {
  const button = element("button", "", "gallery-card");
  button.type = "button";
  button.dataset.art = artKey(work);
  const image = element("img");
  image.src = artworkImage(work);
  image.alt = "";
  image.loading = "lazy";
  const text = element("span", "", "gallery-copy");
  const swatches = element("span", "", "swatches");
  swatches.setAttribute("aria-hidden", "true");
  for (const { hex } of work.palette) {
    const chip = element("i");
    chip.style.setProperty("--chip", hex);
    swatches.append(chip);
  }
  text.append(element("strong", work.title), element("span", [work.artist, museums[work.museum]].filter(Boolean).join(" · ")), swatches);
  button.append(image, text);
  return button;
}

function shuffleGallery() {
  const count = Math.min(12, galleryCollection.length);
  const current = new Set(displayedArtworks.map(artKey));
  const otherWorks = galleryCollection.filter((work) => !current.has(artKey(work)));
  const choices = otherWorks.length >= count ? otherWorks : [...galleryCollection];
  for (let index = 0; index < count; index += 1) {
    const picked = index + Math.floor(Math.random() * (choices.length - index));
    [choices[index], choices[picked]] = [choices[picked], choices[index]];
  }
  displayedArtworks = choices.slice(0, count);
  gallery.replaceChildren(...displayedArtworks.map(galleryCard));
  info("gallery-status", `컬렉션 ${galleryCollection.length}점 중 ${count}점`);
}

if (fullApp) {
  api("/artworks").then((works) => {
    if (!works.length) return;
    galleryCollection = works;
    displayedArtworks = [];
    shuffleGallery();
    $("gallery-shuffle").hidden = works.length <= 12;
  }).catch(() => info("gallery-status", "전체 컬렉션을 불러오지 못했어요. 먼저 준비된 작품을 보여 드릴게요.", true));
}
$("gallery-shuffle").addEventListener("click", shuffleGallery);

function showGallery(index) {
  if (index < 0 || index >= displayedArtworks.length) return;
  artIndex = index;
  const work = displayedArtworks[index];
  const photo = gallery.children[index].querySelector("img").cloneNode();
  photo.alt = work.title;
  photo.loading = "eager";
  const title = element("h3", work.title);
  title.id = "art-dialog-title";
  const details = element("div", "", "art-dialog-info");
  details.tabIndex = 0;
  details.setAttribute("role", "region");
  details.setAttribute("aria-label", "작품 설명과 정보");
  const initialDescription = workDescription(work);
  details.append(title);
  if (work.original) details.append(element("p", work.original, "muted"));
  details.append(element("p", [work.artist, work.year].filter(Boolean).join(" · ")), palette(work.palette),
    safeLink(`${museums[work.museum]} 작품 정보`, work.url), initialDescription);
  $("art-dialog-body").replaceChildren(photo, details);
  if (fullApp) api(`/artworks/${work.museum}/${work.id}`).then((record) => {
    if (!initialDescription.isConnected) return;
    const hadFocus = initialDescription.contains(document.activeElement);
    const description = workDescription(record);
    description.open = initialDescription.open;
    initialDescription.replaceWith(description);
    if (hadFocus) description.querySelector("summary").focus({ preventScroll: true });
  }).catch(() => {});
  $("gallery-position").textContent = `${index + 1} / ${displayedArtworks.length}`;
  navigationButtons("gallery", index, displayedArtworks.length);
}

function navigationButtons(prefix, index, count) {
  const previous = $(`${prefix}-prev`);
  const next = $(`${prefix}-next`);
  const focused = document.activeElement;
  previous.disabled = index === 0;
  next.disabled = index === count - 1;
  if (focused === previous && previous.disabled && !next.disabled) next.focus();
  if (focused === next && next.disabled && !previous.disabled) previous.focus();
}

gallery.addEventListener("click", (event) => {
  const card = event.target.closest("[data-art]");
  if (!card) return;
  showGallery([...gallery.children].indexOf(card));
  artDialog.showModal();
});
$("gallery-prev")?.addEventListener("click", () => showGallery(artIndex - 1));
$("gallery-next")?.addEventListener("click", () => showGallery(artIndex + 1));
artDialog?.addEventListener("keydown", (event) => {
  if (event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault();
    showGallery(artIndex + (event.key === "ArrowLeft" ? -1 : 1));
  }
});

$("request-form")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!fullApp || $("send").disabled) return;
  const message = $("prompt").value.trim();
  if (!message) return;
  sessionId ||= crypto.randomUUID();
  sessionStorage.setItem(sessionKey, sessionId);
  $("send").disabled = $("new-session").disabled = true;
  $("request-trace").hidden = true;
  planFeedback("save", "");
  info("request-status", "감상 요청을 분석하고 있어요.");
  let waiting = true;
  let polling = false;
  const began = Date.now();
  const timer = setInterval(async () => {
    if (!waiting || polling) return;
    polling = true;
    try {
      const { events } = await api(`/logs/${sessionId}`);
      const recent = events.filter((item) => Date.parse(item.time) >= began);
      const step = recent.findLast((item) => item.event === "stage.started");
      if (waiting && step) {
        info("request-status", `${stages[step.data.stage]} 중이에요.`);
        renderEvents($("request-events"), recent);
        $("request-trace").hidden = false;
      }
    } catch (_) {
      // The first event may arrive after the first poll.
    } finally {
      polling = false;
    }
  }, 1100);
  try {
    const reply = await api("/chat", "POST", { message, session_id: sessionId });
    waiting = false;
    renderResult(reply);
    info("request-status", "");
    try {
      sessionStorage.setItem(resultKey, JSON.stringify({ message, reply, course, schedule: schedule("save") }));
    } catch (_) {
      // Keep the live result visible if browser storage is full.
    }
  } catch (error) {
    info("request-status", error.message, true);
  } finally {
    waiting = false;
    clearInterval(timer);
    $("send").disabled = $("new-session").disabled = false;
  }
});

$("new-session")?.addEventListener("click", () => {
  sessionStorage.removeItem(sessionKey);
  sessionStorage.removeItem(resultKey);
  course = sessionId = null;
  $("request-form").reset();
  $("save-form").reset();
  $("result").hidden = $("request-trace").hidden = true;
  info("request-status", "새 대화를 시작했어요.");
  $("prompt").focus();
});

const schedule = (prefix) => ({ date: $(`${prefix}-date`).value, start_time: $(`${prefix}-time`).value });

function planWindow(plan) {
  const endDay = plan.end_at.slice(0, 10);
  const end = `${endDay === plan.date ? "" : `${endDay} `}${plan.end_at.slice(11, 16)}`;
  return `${plan.date} ${plan.start_at.slice(11, 16)} ~ ${end}`;
}

function planFeedback(prefix, message, overlaps = []) {
  const warning = overlaps.length ? ` 겹치는 일정이 ${overlaps.length}건 있어요.` : "";
  info(`${prefix}-status`, message + warning);
  const list = $(`${prefix}-overlaps`);
  list.replaceChildren(...overlaps.map((plan) => element("li", `${plan.title} · ${planWindow(plan)}`)));
  list.hidden = !overlaps.length;
}

function rows(target, items, empty, label, onClick) {
  const result = items.map((item) => {
    const row = element("li");
    const button = element("button", label(item), "plain");
    button.type = "button";
    button.addEventListener("click", () => onClick(item));
    row.append(button);
    return row;
  });
  $(target).replaceChildren(...(result.length ? result : [element("li", empty, "muted")]));
}

async function loadPlans() {
  const plans = await api("/plans");
  $("plan-count").textContent = `${plans.length}건`;
  const now = Date.now();
  const reservations = plans.map((plan) => {
    const row = element("li");
    const button = element("button", "", "reservation-card");
    button.type = "button";
    button.dataset.planId = plan.id;
    button.setAttribute("aria-pressed", String(plan.id === activePlan));
    const [year, month, day] = plan.date.split("-");
    const date = element("time", "", "reservation-date");
    date.dateTime = plan.date;
    date.setAttribute("aria-label", `${year}년 ${Number(month)}월 ${Number(day)}일`);
    date.append(element("small", `${year}.${month}`), element("strong", day));
    const details = element("span", "", "reservation-label");
    const state = Date.parse(plan.end_at) <= now ? "지난 일정" : Date.parse(plan.start_at) <= now ? "감상 시간" : "감상 예정";
    details.append(element("strong", plan.title), element("span", planWindow(plan).slice(plan.date.length + 1), "reservation-time"),
      element("small", `${state} · ${plan.works.length}점 · ${plan.minutes}분`, "muted"));
    button.append(date, details);
    button.addEventListener("click", () => goToTab("plans", plan.id, false));
    row.append(button);
    return row;
  });
  $("plan-list").replaceChildren(...(reservations.length ? reservations : [element("li", "저장한 감상 계획이 없어요.", "reservation-empty muted")]));
}

async function editPlan(id) {
  const plan = await api(`/plans/${encodeURIComponent(id)}`);
  if (activePlan !== id) return;
  editing = plan;
  $("edit-title").value = editing.title;
  $("edit-date").value = editing.date;
  $("edit-time").value = editing.start_at.slice(11, 16);
  const created = editing.created_at.slice(0, 16).replace("T", " ");
  $("plan-summary").replaceChildren(
    element("p", `${editing.works.length}점 감상`, "muted"),
    element("p", `${planWindow(editing)} · 총 ${editing.minutes}분`, "reservation-window"),
    element("p", `저장한 시각 ${created}`, "muted"),
  );
  const times = editing.works.map((work) => {
    const label = element("label", "", "duration");
    const identity = element("span", "", "reservation-work");
    const source = artworkImage(work);
    if (source) {
      const image = element("img");
      image.src = source;
      image.alt = "";
      image.addEventListener("error", () => image.remove(), { once: true });
      identity.append(image);
    }
    const description = element("span");
    description.append(element("strong", work.title));
    if (work.artist) description.append(element("small", work.artist, "muted"));
    identity.append(description);
    const field = element("input");
    field.type = "number";
    field.min = 1;
    field.max = 1440;
    field.value = work.minutes;
    field.required = true;
    field.setAttribute("aria-label", `${work.title} 감상 시간(분)`);
    const time = element("span", "", "reservation-duration");
    time.append(field, element("span", "분"));
    label.append(identity, time);
    return label;
  });
  $("edit-works").replaceChildren(...times);
  $("plan-placeholder").hidden = true;
  $("edit-form").hidden = false;
}

$("view-course")?.addEventListener("click", () => openCourseViewer(course));
$("view-plan")?.addEventListener("click", () => openCourseViewer(editing));

$("save-form")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  planFeedback("save", "");
  try {
    const { plan, overlaps } = await api("/plans", "POST", { ...schedule("save"), session_id: sessionId, course_id: course.id });
    planFeedback("save", "감상 계획을 저장했어요.", overlaps);
    const link = element("a", "저장한 계획 보기");
    link.href = `/?plan=${encodeURIComponent(plan.id)}#plans`;
    link.dataset.tab = "plans";
    link.dataset.plan = plan.id;
    $("save-status").append(" ", link);
  } catch (error) { info("save-status", error.message, true); }
  finally { button.disabled = false; }
});

$("edit-form")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const id = editing.id;
  const button = event.submitter;
  const durations = Array.from($("edit-works").querySelectorAll("input"), (field) => field.valueAsNumber);
  button.disabled = true;
  planFeedback("plan", "");
  try {
    const { overlaps } = await api(`/plans/${id}`, "PATCH", { ...schedule("edit"), title: $("edit-title").value, durations });
    planFeedback("plan", "계획을 수정했어요.", overlaps);
    await loadPlans();
    if (activePlan === id) await editPlan(id);
  } catch (error) { info("plan-status", error.message, true); }
  finally { button.disabled = false; }
});

$("delete-plan")?.addEventListener("click", async () => {
  const id = editing.id;
  const button = $("delete-plan");
  button.disabled = true;
  try {
    await api(`/plans/${id}`, "DELETE");
    if (activePlan === id) {
      const url = new URL(location.href);
      url.searchParams.delete("plan");
      history.replaceState(null, "", url);
      syncTab();
    }
    planFeedback("plan", "계획을 삭제했어요.");
    await loadPlans();
  } catch (error) { info("plan-status", error.message, true); }
  finally { button.disabled = false; }
});

async function loadLogs() {
  rows("log-list", await api("/logs"), "저장된 실행 기록이 없어요.",
    (item) => `${new Date(item.updated_at).toLocaleString("ko-KR")} · 세션 ${item.session_id.slice(0, 8)} · 이벤트 ${item.events}건`,
    async (item) => {
      try {
        const { events } = await api(`/logs/${item.session_id}`);
        openLog = item.session_id;
        renderEvents($("log-events"), events, true);
        $("log-detail").hidden = false;
      } catch (error) { info("log-status", error.message, true); }
    });
}
$("refresh-logs")?.addEventListener("click", () => loadLogs().catch((error) => info("log-status", error.message, true)));
$("delete-log")?.addEventListener("click", async () => {
  try {
    await api(`/logs/${openLog}`, "DELETE");
    openLog = null;
    $("log-detail").hidden = true;
    info("log-status", "세션 기록을 삭제했어요.");
    await loadLogs();
  } catch (error) { info("log-status", error.message, true); }
});

if ($("request-form") && sessionId) {
  try {
    const stored = JSON.parse(sessionStorage.getItem(resultKey));
    if (stored?.reply?.session_id === sessionId) {
      $("prompt").value = stored.message;
      course = stored.course ?? stored.reply.course;
      renderResult(stored.reply);
      if (stored.schedule) {
        $("save-date").value = stored.schedule.date;
        $("save-time").value = stored.schedule.start_time;
      }
      if (course?.works.some((work) => !Object.hasOwn(work, "image_source") || !Object.hasOwn(work, "description_ko") || !Object.hasOwn(work, "color_checks"))) {
        const previous = course;
        api(`/chat/${sessionId}/course`).then((restored) => {
          if (course !== previous || restored.id !== previous.id) return;
          course = restored;
          renderCourse();
        }).catch(() => {});
      }
    }
  } catch (_) {
    sessionStorage.removeItem(resultKey);
  }
}

function syncTab(focus = false) {
  const hash = location.hash.slice(1);
  const selected = tabs.find((tab) => tab.dataset.tab === hash)
    || tabs.find((tab) => tab.dataset.tab === (hash && activeTab ? activeTab : "collection"));
  const name = selected.dataset.tab;
  const plan = name === "plans" ? new URLSearchParams(location.search).get("plan") : null;
  const tabChanged = activeTab !== name;
  const planChanged = activePlan !== plan;
  if (!tabChanged && !planChanged) {
    if (focus) selected.focus({ preventScroll: true });
    return;
  }

  if (tabChanged) {
    const focusWasInPanel = $(`panel-${activeTab}`)?.contains(document.activeElement);
    for (const dialog of [artDialog, $("course-viewer")]) {
      if (dialog?.open) dialog.close();
    }
    for (const tab of tabs) {
      const isSelected = tab === selected;
      tab.setAttribute("aria-selected", String(isSelected));
      tab.tabIndex = isSelected ? 0 : -1;
      $(tab.getAttribute("aria-controls")).hidden = !isSelected;
    }
    if (focus || focusWasInPanel) selected.focus({ preventScroll: true });
  } else if (focus) {
    selected.focus({ preventScroll: true });
  }

  activeTab = name;
  activePlan = plan;
  if (name === "plans") {
    if (tabChanged) loadPlans().catch((error) => info("plan-status", error.message, true));
    if (tabChanged || planChanged) {
      editing = null;
      $("edit-form").hidden = true;
      info("plan-placeholder", plan ? "예약 상세를 불러오고 있어요." : "예약을 선택하면 일정과 작품을 확인할 수 있어요.");
      for (const button of $("plan-list").querySelectorAll("[data-plan-id]")) {
        button.setAttribute("aria-pressed", String(button.dataset.planId === plan));
      }
      if (plan) editPlan(plan).catch((error) => {
        if (activePlan === plan) info("plan-placeholder", error.message, true);
      });
    }
  }
  if (name === "logs" && tabChanged) loadLogs().catch((error) => info("log-status", error.message, true));
}

function goToTab(name, plan, focusTab = true) {
  const url = new URL(location.href);
  url.hash = name === "collection" ? "" : name;
  if (plan) url.searchParams.set("plan", plan);
  else url.searchParams.delete("plan");
  if (url.href !== location.href) history.pushState(null, "", url);
  syncTab(focusTab);
  if (focusTab) window.scrollTo(0, 0);
}

if (fullApp) {
  document.addEventListener("click", (event) => {
    const trigger = event.target.closest("a[data-tab]");
    if (!trigger || event.button !== 0 || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    goToTab(trigger.dataset.tab, trigger.dataset.plan);
  });
  tabList.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const index = tabs.indexOf(event.target);
    if (index < 0) return;
    const destinations = {
      ArrowRight: (index + 1) % tabs.length,
      ArrowLeft: (index + tabs.length - 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
      " ": index,
    };
    const destination = destinations[event.key];
    if (!Number.isInteger(destination)) return;
    event.preventDefault();
    goToTab(tabs[destination].dataset.tab);
  });
  window.addEventListener("hashchange", () => syncTab());
  window.addEventListener("popstate", () => syncTab());
  syncTab();
} else {
  tabList.removeAttribute("role");
  for (const tab of tabs) {
    for (const attribute of ["role", "aria-controls", "aria-selected", "tabindex"]) tab.removeAttribute(attribute);
    if (tab.dataset.tab === "collection") tab.setAttribute("aria-current", "location");
  }
  $("panel-collection").removeAttribute("role");
  for (const link of document.querySelectorAll('a[data-tab]:not([data-tab="collection"])')) {
    link.href = `http://127.0.0.1:8000/#${link.dataset.tab}`;
  }
}
