const statusPill = document.querySelector("#global-status");
const statusLabel = document.querySelector("#status-label");
const viewTitle = document.querySelector("#view-title");
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const titles = {
  "pdf-upload": "网页 PDF OCR",
  "local-batch": "本地目录批量处理",
  "image-ocr": "图片文字提取",
  "image-pdf": "图片合成 PDF",
  "merge-docs": "文档合并",
};

const optionHelp = {
  optimize: {
    1: "推荐日常使用：速度快、压缩温和，适合多数课件和扫描 PDF。",
    2: "压缩更明显：文件通常更小，但处理时间会增加。",
    3: "压缩最强：耗时最长，可能改变图片细节，适合归档场景。",
  },
  text: {
    skip: "最稳妥：已有文字层的页面会跳过，只处理扫描页。",
    redo: "重新生成文字层：适合原文字层错乱或搜索结果不准的 PDF。",
    force: "彻底重做：将所有页面视作图片重新 OCR，最慢但适合疑难文件。",
  },
};

const selectOptionMeta = {
  optimize: {
    1: "快速处理，保留更多细节",
    2: "缩小体积，耗时略有增加",
    3: "归档压缩，耗时最长",
  },
  text: {
    skip: "保留已有层，仅处理扫描页",
    redo: "覆盖文字层，修正识别问题",
    force: "将所有页面重新识别",
  },
};

function setStatus(text, state = "ready") {
  if (!statusLabel || !statusPill) return;
  statusLabel.textContent = text;
  statusPill.classList.toggle("is-busy", state === "busy");
  statusPill.classList.toggle("is-error", state === "error");
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;",
  })[char]);
}

function statusBadge(status) {
  const text = { ok: "成功", failed: "失败", skipped: "跳过" }[status] || status || "完成";
  return `<span class="badge ${escapeHtml(status)}">${escapeHtml(text)}</span>`;
}

function animateItems(target, selector = ".result-card, .file-row, .stat, .empty, .loading-state") {
  if (!target || !window.gsap || reduceMotion) return;
  const items = target.querySelectorAll(selector);
  if (!items.length) return;
  window.gsap.fromTo(
    items,
    { autoAlpha: 0, y: 10 },
    { autoAlpha: 1, y: 0, duration: 0.36, stagger: 0.045, ease: "power2.out", overwrite: "auto", clearProps: "opacity,visibility,transform" },
  );
}

function animatePanel(panel) {
  if (!panel || !window.gsap || reduceMotion) return;
  const items = panel.querySelectorAll(".panel-head > *, .tool-grid > *, .stats > *, .controls.inline > *");
  window.gsap.fromTo(
    items,
    { autoAlpha: 0, y: 12 },
    { autoAlpha: 1, y: 0, duration: 0.42, stagger: 0.05, ease: "power2.out", overwrite: "auto", clearProps: "opacity,visibility,transform" },
  );
}

function renderEmpty(target, text) {
  target.innerHTML = `<div class="empty">${escapeHtml(text)}</div>`;
  animateItems(target);
}

function renderLoading(target, text) {
  target.innerHTML = `
    <div class="loading-state">
      <strong>${escapeHtml(text)}</strong>
      <div class="loading-lines" aria-hidden="true"><span></span><span></span><span></span></div>
    </div>
  `;
  animateItems(target);
}

function renderError(target, error) {
  target.innerHTML = `
    <div class="result-card">
      <div class="result-head">
        <strong>处理失败</strong>
        <span class="badge failed">失败</span>
      </div>
      <p class="result-meta">${escapeHtml(error)}</p>
    </div>
  `;
  animateItems(target);
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) {
    throw new Error(data.error || `请求失败：${response.status}`);
  }
  return data;
}

function renderResultList(target, data, title = "处理结果") {
  const cards = (data.results || []).map((item) => `
    <div class="result-card">
      <div class="result-head">
        <strong>${escapeHtml(item.name)}</strong>
        ${statusBadge(item.status)}
      </div>
      ${item.error ? `<p class="result-meta">${escapeHtml(item.error)}</p>` : ""}
      ${item.engine ? `<p class="result-meta">Engine: ${escapeHtml(item.engine)}</p>` : ""}
      ${item.download ? `<a class="download" href="${escapeHtml(item.download)}">下载文件</a>` : ""}
      ${(item.artifacts || []).map((artifact) => `<a class="download" href="${escapeHtml(artifact.download)}">下载 ${escapeHtml(artifact.name)}</a>`).join("")}
      ${item.bundle ? `<a class="download" href="${escapeHtml(item.bundle)}">下载 PaddleOCR-VL 结果包</a>` : ""}
    </div>
  `).join("");

  const summary = data.summary
    ? `共 ${data.summary.total ?? 0} 个，成功 ${data.summary.ok ?? data.summary.merged ?? 0} 个，失败 ${data.summary.failed ?? 0} 个，跳过 ${data.summary.skipped ?? 0} 个`
    : "";

  target.innerHTML = `
    <div class="result-card">
      <div class="result-head">
        <strong>${escapeHtml(title)}</strong>
        <span class="badge ok">${escapeHtml(data.seconds ?? 0)}s</span>
      </div>
      ${summary ? `<p class="result-meta">${escapeHtml(summary)}</p>` : ""}
      ${data.zip ? `<a class="download" href="${escapeHtml(data.zip)}">下载全部 ZIP</a>` : ""}
      ${data.download ? `<a class="download" href="${escapeHtml(data.download)}">下载 ${escapeHtml(data.name || "文件")}</a>` : ""}
      ${(data.artifacts || []).map((artifact) => `<a class="download" href="${escapeHtml(artifact.download)}">下载 ${escapeHtml(artifact.name)}</a>`).join("")}
      ${data.bundle ? `<a class="download" href="${escapeHtml(data.bundle)}">下载 PaddleOCR-VL 结果包</a>` : ""}
    </div>
    ${cards}
  `;
  animateItems(target);
}

function updateSelectHelp(select) {
  const target = document.querySelector(`#${select.dataset.helpTarget}`);
  if (!target) return;
  const type = select.name === "text_mode" || select.id.includes("text") ? "text" : "optimize";
  target.textContent = optionHelp[type][select.value] || "";
}

function getSelectType(select) {
  return select.name === "text_mode" || select.id.includes("text") ? "text" : "optimize";
}

function closeCustomSelect(wrapper) {
  if (!wrapper?.classList.contains("is-open")) return;
  const trigger = wrapper.querySelector(".custom-select-trigger");
  const menu = wrapper.querySelector(".custom-select-menu");
  wrapper.classList.remove("is-open");
  trigger.setAttribute("aria-expanded", "false");
  menu.hidden = true;
}

function closeOtherCustomSelects(currentWrapper) {
  document.querySelectorAll(".custom-select.is-open").forEach((wrapper) => {
    if (wrapper !== currentWrapper) closeCustomSelect(wrapper);
  });
}

function syncCustomSelect(select) {
  const wrapper = select.closest(".custom-select");
  if (!wrapper) return;
  const type = getSelectType(select);
  const selectedOption = select.options[select.selectedIndex];
  wrapper.dataset.activeIndex = String(select.selectedIndex);
  wrapper.querySelector(".custom-select-value").textContent = selectedOption.textContent;
  wrapper.querySelector(".custom-select-summary").textContent = selectOptionMeta[type][selectedOption.value] || "";
  wrapper.querySelectorAll(".custom-select-option").forEach((option, index) => {
    const isSelected = index === select.selectedIndex;
    option.classList.toggle("is-selected", isSelected);
    option.classList.toggle("is-active", isSelected);
    option.setAttribute("aria-selected", String(isSelected));
  });
}

function setActiveCustomOption(wrapper, index) {
  const options = Array.from(wrapper.querySelectorAll(".custom-select-option"));
  if (!options.length) return;
  const nextIndex = Math.max(0, Math.min(index, options.length - 1));
  wrapper.dataset.activeIndex = String(nextIndex);
  options.forEach((option, optionIndex) => option.classList.toggle("is-active", optionIndex === nextIndex));
  options[nextIndex].scrollIntoView({ block: "nearest" });
}

function openCustomSelect(wrapper) {
  closeOtherCustomSelects(wrapper);
  const trigger = wrapper.querySelector(".custom-select-trigger");
  const menu = wrapper.querySelector(".custom-select-menu");
  wrapper.classList.add("is-open");
  trigger.setAttribute("aria-expanded", "true");
  menu.hidden = false;
  if (window.gsap && !reduceMotion) {
    window.gsap.fromTo(
      menu,
      { autoAlpha: 0, y: -6, scale: 0.985 },
      { autoAlpha: 1, y: 0, scale: 1, duration: 0.2, ease: "power2.out", overwrite: "auto" },
    );
  }
}

function chooseCustomOption(select, wrapper, index) {
  select.value = select.options[index].value;
  select.dispatchEvent(new Event("change", { bubbles: true }));
  closeCustomSelect(wrapper);
  wrapper.querySelector(".custom-select-trigger").focus();
}

function enhanceSelect(select, index) {
  const type = getSelectType(select);
  const wrapper = document.createElement("div");
  const menuId = `custom-select-menu-${index}`;
  wrapper.className = "custom-select";
  wrapper.innerHTML = `
    <button class="custom-select-trigger" type="button" aria-haspopup="listbox" aria-expanded="false" aria-controls="${menuId}">
      <span class="custom-select-trigger-copy">
        <strong class="custom-select-value"></strong>
        <small class="custom-select-summary"></small>
      </span>
      <span class="custom-select-chevron" aria-hidden="true"></span>
    </button>
    <div class="custom-select-menu" id="${menuId}" role="listbox" hidden>
      ${Array.from(select.options).map((option) => `
        <button class="custom-select-option" type="button" role="option" data-value="${escapeHtml(option.value)}" aria-selected="false">
          <span>
            <strong>${escapeHtml(option.textContent)}</strong>
            <small>${escapeHtml(selectOptionMeta[type][option.value] || "")}</small>
          </span>
          <span class="custom-select-check" aria-hidden="true"></span>
        </button>
      `).join("")}
    </div>
  `;
  select.classList.add("custom-select-native");
  select.insertAdjacentElement("afterend", wrapper);
  wrapper.prepend(select);

  const trigger = wrapper.querySelector(".custom-select-trigger");
  const options = Array.from(wrapper.querySelectorAll(".custom-select-option"));
  trigger.addEventListener("click", () => {
    if (wrapper.classList.contains("is-open")) {
      closeCustomSelect(wrapper);
    } else {
      openCustomSelect(wrapper);
    }
  });
  trigger.addEventListener("keydown", (event) => {
    const activeIndex = Number(wrapper.dataset.activeIndex || select.selectedIndex);
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!wrapper.classList.contains("is-open")) openCustomSelect(wrapper);
      setActiveCustomOption(wrapper, activeIndex + (event.key === "ArrowDown" ? 1 : -1));
    } else if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      if (!wrapper.classList.contains("is-open")) openCustomSelect(wrapper);
      setActiveCustomOption(wrapper, event.key === "Home" ? 0 : options.length - 1);
    } else if ((event.key === "Enter" || event.key === " ") && wrapper.classList.contains("is-open")) {
      event.preventDefault();
      chooseCustomOption(select, wrapper, activeIndex);
    } else if (event.key === "Escape") {
      event.preventDefault();
      closeCustomSelect(wrapper);
    }
  });
  options.forEach((option, optionIndex) => {
    option.addEventListener("mouseenter", () => setActiveCustomOption(wrapper, optionIndex));
    option.addEventListener("click", () => chooseCustomOption(select, wrapper, optionIndex));
  });
  select.addEventListener("change", () => syncCustomSelect(select));
  syncCustomSelect(select);
}

function updateDropZone(input) {
  const zone = input.closest(".drop-zone");
  if (!zone) return;
  const count = input.files.length;
  const title = zone.querySelector(".drop-zone-title");
  const meta = zone.querySelector(".drop-zone-meta");
  zone.classList.toggle("has-files", count > 0);
  title.textContent = count ? `已选择 ${count} 个文件` : title.dataset.default;
  meta.textContent = count ? Array.from(input.files).map((file) => file.name).join("、") : meta.dataset.default;
  if (window.gsap && !reduceMotion && count) {
    window.gsap.fromTo(zone.querySelector(".drop-format"), { scale: 0.88 }, { scale: 1, duration: 0.38, ease: "back.out(1.8)", overwrite: "auto" });
  }
}

function eventHasFiles(event) {
  return Array.from(event.dataTransfer?.types || []).includes("Files");
}

function preventFileDropNavigation(event) {
  if (!eventHasFiles(event)) return;
  event.preventDefault();
}

function fileMatchesAccept(file, accept) {
  if (!accept) return true;
  const fileName = file.name.toLowerCase();
  const fileType = (file.type || "").toLowerCase();
  return accept.split(",").some((rawRule) => {
    const rule = rawRule.trim().toLowerCase();
    if (!rule) return false;
    if (rule.startsWith(".")) return fileName.endsWith(rule);
    if (rule.endsWith("/*")) return fileType.startsWith(rule.slice(0, -1));
    if (rule === "application/pdf" && fileName.endsWith(".pdf")) return true;
    return fileType === rule;
  });
}

function assignDroppedFiles(input, files) {
  const acceptedFiles = Array.from(files).filter((file) => fileMatchesAccept(file, input.accept));
  if (!acceptedFiles.length) return false;

  const transfer = new DataTransfer();
  acceptedFiles.forEach((file) => transfer.items.add(file));
  input.files = transfer.files;
  input.dispatchEvent(new Event("change", { bubbles: true }));
  return true;
}

function activateTab(tabId) {
  const nextPanel = document.querySelector(`#${tabId}`);
  const nextButton = document.querySelector(`.tab[data-tab="${tabId}"]`);
  if (!nextPanel || !nextButton || nextButton.classList.contains("is-active")) return;

  document.querySelectorAll(".tab").forEach((item) => {
    const isActive = item === nextButton;
    item.classList.toggle("is-active", isActive);
    item.setAttribute("aria-selected", String(isActive));
  });
  document.querySelectorAll(".panel").forEach((item) => item.classList.toggle("is-active", item === nextPanel));
  viewTitle.textContent = titles[tabId] || "LocalOCR Studio";
  animatePanel(nextPanel);
}

document.querySelectorAll("select[data-help-target]").forEach((select, index) => {
  updateSelectHelp(select);
  select.addEventListener("change", () => updateSelectHelp(select));
  enhanceSelect(select, index);
});

document.addEventListener("click", (event) => {
  if (!event.target.closest(".custom-select")) closeOtherCustomSelects();
});

document.addEventListener("dragover", preventFileDropNavigation, true);
document.addEventListener("drop", preventFileDropNavigation, true);

document.querySelectorAll(".tab").forEach((button) => {
  button.addEventListener("click", () => activateTab(button.dataset.tab));
});

document.querySelectorAll("input[type='file']").forEach((input) => {
  const zone = input.closest(".drop-zone");
  input.addEventListener("change", () => updateDropZone(input));
  if (!zone) return;
  ["dragenter", "dragover"].forEach((eventName) => {
    zone.addEventListener(eventName, (event) => {
      event.preventDefault();
      event.dataTransfer.dropEffect = "copy";
      zone.classList.add("is-dragging");
    });
  });
  zone.addEventListener("drop", (event) => {
    event.preventDefault();
    zone.classList.remove("is-dragging");
    if (event.dataTransfer?.files?.length) {
      assignDroppedFiles(input, event.dataTransfer.files);
    }
  });
  zone.addEventListener("dragleave", () => zone.classList.remove("is-dragging"));
});

document.querySelectorAll("input[type='checkbox']").forEach((checkbox) => {
  checkbox.addEventListener("change", () => {
    if (!window.gsap || reduceMotion) return;
    window.gsap.fromTo(
      checkbox,
      { scale: 0.82 },
      { scale: 1, duration: 0.3, ease: "back.out(2.4)", overwrite: "auto", clearProps: "transform" },
    );
  });
});

document.querySelector("#pdf-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const target = document.querySelector("#pdf-results");
  setStatus("PDF 处理中", "busy");
  renderLoading(target, "正在进行 OCR，请保持页面打开。");
  try {
    const data = await requestJson("/api/pdf/upload", { method: "POST", body: new FormData(event.currentTarget) });
    renderResultList(target, data, "网页 PDF OCR 完成");
    setStatus("处理完成");
  } catch (error) {
    renderError(target, error.message);
    setStatus("处理失败", "error");
  }
});

async function scanLocalFiles() {
  const stats = document.querySelector("#local-stats");
  const list = document.querySelector("#local-files");
  setStatus("扫描中", "busy");
  try {
    const data = await requestJson("/api/local/files");
    stats.innerHTML = `
      <div class="stat"><span>PDF 文件</span><strong>${escapeHtml(data.summary.count)}</strong></div>
      <div class="stat"><span>总大小</span><strong>${escapeHtml(data.summary.size)}</strong></div>
      <div class="stat"><span>已有输出</span><strong>${escapeHtml(data.files.filter((item) => item.done).length)}</strong></div>
    `;
    animateItems(stats);
    if (!data.files.length) {
      renderEmpty(list, "input 文件夹中还没有 PDF。");
    } else {
      list.innerHTML = data.files.map((file) => `
        <div class="file-row">
          <div>
            <strong>${escapeHtml(file.name)}</strong>
            <span>${escapeHtml(file.sizeLabel)}</span>
          </div>
          ${file.done ? `<a class="download" href="${escapeHtml(file.download)}">下载已有输出</a>` : `<span class="badge">待处理</span>`}
        </div>
      `).join("");
      animateItems(list);
    }
    setStatus("服务在线");
  } catch (error) {
    if (list) renderError(list, error.message);
    setStatus("服务不可用", "error");
  }
}

document.querySelector("#scan-local").addEventListener("click", scanLocalFiles);
document.querySelector("#scan-local-hero").addEventListener("click", () => {
  activateTab("local-batch");
  document.querySelector("#tools")?.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  scanLocalFiles();
});

document.querySelector("#process-local").addEventListener("click", async () => {
  const target = document.querySelector("#local-results");
  setStatus("批量处理中", "busy");
  renderLoading(target, "正在处理 input 文件夹中的 PDF。");
  try {
    const data = await requestJson("/api/local/process", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        optimize: document.querySelector("#local-optimize").value,
        textMode: document.querySelector("#local-text-mode").value,
        engine: document.querySelector("#local-engine").value,
        paddleLang: document.querySelector("#local-paddle-lang").value,
        skipExisting: document.querySelector("#local-skip-existing").checked,
      }),
    });
    renderResultList(target, data, "本地批量处理完成");
    await scanLocalFiles();
    setStatus("处理完成");
  } catch (error) {
    renderError(target, error.message);
    setStatus("处理失败", "error");
  }
});

document.querySelector("#image-ocr-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const target = document.querySelector("#image-ocr-results");
  setStatus("图片识别中", "busy");
  renderLoading(target, "正在提取图片中的文字。");
  try {
    const data = await requestJson("/api/image/ocr", { method: "POST", body: new FormData(event.currentTarget) });
    target.innerHTML = data.results.map((item) => `
      <div class="result-card">
        ${item.preview ? `<img alt="" src="data:${escapeHtml(item.mime || "image/png")};base64,${item.preview}">` : ""}
        <div>
          <div class="result-head">
            <strong>${escapeHtml(item.name)}</strong>
            ${statusBadge(item.status)}
          </div>
          ${item.engine ? `<p class="result-meta">Engine: ${escapeHtml(item.engine)}${item.paddle?.averageScore ? ` | Avg score: ${escapeHtml(item.paddle.averageScore.toFixed(3))}` : ""}</p>` : ""}
          ${item.text !== undefined ? `<textarea readonly>${escapeHtml(item.text)}</textarea>` : `<p class="result-meta">${escapeHtml(item.error)}</p>`}
        </div>
      </div>
    `).join("");
    animateItems(target);
    setStatus("处理完成");
  } catch (error) {
    renderError(target, error.message);
    setStatus("处理失败", "error");
  }
});

document.querySelector("#image-pdf-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const target = document.querySelector("#image-pdf-results");
  const formData = new FormData(event.currentTarget);
  formData.set("use_ocr", event.currentTarget.querySelector("[name='use_ocr']").checked ? "true" : "false");
  setStatus("PDF 生成中", "busy");
  renderLoading(target, "正在合成 PDF。");
  try {
    const data = await requestJson("/api/image/pdf", { method: "POST", body: formData });
    renderResultList(target, data, "图片合成 PDF 完成");
    setStatus("处理完成");
  } catch (error) {
    renderError(target, error.message);
    setStatus("处理失败", "error");
  }
});

document.querySelector("#merge-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const target = document.querySelector("#merge-results");
  const formData = new FormData(event.currentTarget);
  formData.set("use_ocr", event.currentTarget.querySelector("[name='use_ocr']").checked ? "true" : "false");
  setStatus("文档合并中", "busy");
  renderLoading(target, "正在合并文档。");
  try {
    const data = await requestJson("/api/merge", { method: "POST", body: formData });
    renderResultList(target, data, "文档合并完成");
    setStatus("处理完成");
  } catch (error) {
    renderError(target, error.message);
    setStatus("处理失败", "error");
  }
});

async function checkService() {
  try {
    const health = await requestJson("/api/health");
    setStatus(health.paddleocrVl?.available ? "服务在线 · VL 就绪" : "服务在线 · VL 未启动");
  } catch {
    setStatus("服务不可用", "error");
  }
}

if (window.gsap) {
  document.documentElement.dataset.motion = "gsap";
  const mm = window.gsap.matchMedia();
  mm.add("(prefers-reduced-motion: no-preference)", () => {
    window.gsap.from(".global-nav", {
      autoAlpha: 0,
      y: -10,
      duration: 0.42,
      ease: "power2.out",
    });
    window.gsap.from(".hero-copy > *, .hero-visual", {
      autoAlpha: 0,
      y: 18,
      duration: 0.58,
      stagger: 0.08,
      ease: "power2.out",
    });
    animatePanel(document.querySelector(".panel.is-active"));
  });
} else {
  document.documentElement.dataset.motion = "css";
}

checkService().then(scanLocalFiles);
