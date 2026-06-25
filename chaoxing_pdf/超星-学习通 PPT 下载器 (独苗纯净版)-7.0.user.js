// ==UserScript==
// @name         超星/学习通 PPT 下载器 (课件页触发版)
// @namespace    http://tampermonkey.net/
// @version      7.7
// @description  在超星课件页抓取 PNG 并合成为 PDF，也可联动本地 LocalOCR Studio 生成压缩双层 PDF。
// @author       Gemini / Codex
// @match        *://chaoxing.com/*
// @match        *://*.chaoxing.com/*
// @match        *://cldisk.com/*
// @match        *://*.cldisk.com/*
// @require      https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js
// @require      https://cdnjs.cloudflare.com/ajax/libs/gsap/3.12.5/gsap.min.js
// @run-at       document-idle
// @grant        GM_xmlhttpRequest
// @grant        GM_setValue
// @grant        GM_getValue
// @grant        GM_addValueChangeListener
// @grant        GM_registerMenuCommand
// @connect      *.chaoxing.com
// @connect      *.cldisk.com
// @connect      chaoxing.com
// @connect      cldisk.com
// @connect      localhost
// @connect      127.0.0.1
// ==/UserScript==

(function() {
    'use strict';

    const STORE_KEY = 'cx_ppt_courseware_info';
    const HOST_RE = /(^|\.)((chaoxing\.com)|(cldisk\.com))$/i;
    const STUDENT_PAGE_RE = /\/mycourse\/studentstudy\b/i;
    const PDF_MODULE_RE = /\/ananas\/modules\/pdf\/index\.html\b/i;
    const SCREEN_FILE_RE = /\/screen\/file_[a-z0-9]+/i;
    const PNG_PAGE_RE = /\/(?:thumb\/)?(\d+)\.png(?:[?#].*)?$/i;
    const SNIFF_TTL = 2 * 60 * 1000;
    const OCR_BASE_URL_KEY = 'cx_ppt_ocr_base_url';
    const OCR_OPTIMIZE_KEY = 'cx_ppt_ocr_optimize';
    const OCR_ENGINE_KEY = 'cx_ppt_ocr_engine';
    const OCR_PADDLE_LANG_KEY = 'cx_ppt_ocr_paddle_lang';
    const DEFAULT_OCR_BASE_URL = 'http://127.0.0.1:8502';
    const DEFAULT_OCR_OPTIMIZE = '2';
    const DEFAULT_OCR_ENGINE = 'tesseract';
    const DEFAULT_OCR_PADDLE_LANG = 'ch';
    const STYLE_ID = 'cx-ppt-downloader-styles';

    if (!isAllowedHost(location.hostname)) {
        return;
    }

    let uiTimer = null;
    let valueListenerReady = false;
    let latestSniff = readSniffInfo();

    registerOcrMenuCommand();

    waitForCoursewareContext(() => {
        sniffOnce();
        startSniffObserver();

        if (window.top !== window.self) {
            return;
        }

        waitForCoursewareUI();
        registerValueListener();
    });

    function isAllowedHost(hostname) {
        return HOST_RE.test(hostname);
    }

    function isCoursewareContext() {
        const path = location.pathname;
        if (STUDENT_PAGE_RE.test(path) || PDF_MODULE_RE.test(path) || SCREEN_FILE_RE.test(path)) {
            return true;
        }

        return hasCoursewareDomSignal();
    }

    function hasCoursewareDomSignal() {
        return Boolean(
            document.querySelector('iframe[src*="/ananas/modules/pdf/index.html"]') ||
            document.querySelector('iframe[src*="/screen/file_"]') ||
            document.querySelector('#panView') ||
            document.querySelector('.fileBox img[src$=".png"], .fileBox img[src*=".png?"]')
        );
    }

    function waitForCoursewareContext(onReady) {
        if (isCoursewareContext()) {
            onReady();
            return;
        }

        let ready = false;
        let tries = 0;
        const maxTries = window.top === window.self ? 120 : 60;

        const finish = () => {
            if (ready || !isCoursewareContext()) return false;
            ready = true;
            observer.disconnect();
            window.clearInterval(timer);
            onReady();
            return true;
        };

        const observer = new MutationObserver(finish);
        if (document.documentElement) {
            observer.observe(document.documentElement, {
                childList: true,
                subtree: true,
                attributes: true,
                attributeFilter: ['src']
            });
        }

        const timer = window.setInterval(() => {
            tries++;
            if (finish() || tries >= maxTries) {
                observer.disconnect();
                window.clearInterval(timer);
            }
        }, 500);
    }

    function waitForCoursewareUI() {
        let tries = 0;
        uiTimer = window.setInterval(() => {
            tries++;
            latestSniff = readSniffInfo();

            if (hasCoursewareDomSignal() || latestSniff.url) {
                window.clearInterval(uiTimer);
                forceCreateUI();
                return;
            }

            if (tries >= 40) {
                window.clearInterval(uiTimer);
            }
        }, 750);
    }

    function sniffOnce() {
        const images = Array.from(document.images || []);
        const pageImages = images
            .map(img => img.currentSrc || img.src)
            .filter(Boolean)
            .map(url => ({ url, match: url.match(PNG_PAGE_RE) }))
            .filter(item => item.match);

        if (!pageImages.length) return;

        pageImages.sort((a, b) => Number(a.match[1]) - Number(b.match[1]));
        const firstImage = pageImages[0];
        const normalizedFirstUrl = normalizeToFirstPage(firstImage.url);
        const pageCount = getDetectedPageCount(pageImages);
        const title = getCoursewareTitle();

        const info = {
            url: normalizedFirstUrl,
            pageCount,
            title,
            href: location.href,
            time: Date.now()
        };

        const oldInfo = readSniffInfo();
        if (oldInfo.url !== info.url || oldInfo.pageCount !== info.pageCount || oldInfo.title !== info.title) {
            GM_setValue(STORE_KEY, JSON.stringify(info));
        }
    }

    function startSniffObserver() {
        if (!document.documentElement) return;

        let pending = false;
        const scheduleSniff = () => {
            if (pending) return;
            pending = true;
            window.setTimeout(() => {
                pending = false;
                sniffOnce();
            }, 250);
        };

        const observer = new MutationObserver(scheduleSniff);
        observer.observe(document.documentElement, {
            childList: true,
            subtree: true,
            attributes: true,
            attributeFilter: ['src']
        });

        let retryCount = 0;
        const retryTimer = window.setInterval(() => {
            retryCount++;
            sniffOnce();
            if (retryCount >= 40 || readSniffInfo().url) {
                window.clearInterval(retryTimer);
            }
        }, 750);
    }

    function normalizeToFirstPage(url) {
        return url.replace(PNG_PAGE_RE, (full, pageNo) => full.replace(`${pageNo}.png`, '1.png'));
    }

    function getDetectedPageCount(pageImages) {
        const maxFromImages = Math.max(...pageImages.map(item => Number(item.match[1])));
        const maxFromDom = Math.max(
            Number(document.querySelector('#markDataStr')?.textContent?.match(/"totalPage"\s*:\s*(\d+)/)?.[1] || 0),
            Number(String(window.pagenum || '').match(/^\d+$/)?.[0] || 0),
            Number(document.body?.innerHTML?.match(/\bpagenum\s*=\s*eval\(["'](\d+)["']\)/)?.[1] || 0)
        );

        return Math.max(maxFromImages, maxFromDom) || 0;
    }

    function getCoursewareTitle() {
        const inputTitle = document.querySelector('#fileInfoNameInput')?.value?.trim();
        if (inputTitle) return inputTitle;

        const docTitle = document.title?.trim();
        return docTitle && docTitle !== '文档' ? docTitle : '超星课件';
    }

    function readSniffInfo() {
        try {
            const info = JSON.parse(GM_getValue(STORE_KEY, '{}') || '{}');
            if (info.time && Date.now() - info.time > SNIFF_TTL) {
                return {};
            }
            return info;
        } catch (err) {
            return {};
        }
    }

    function registerValueListener() {
        if (valueListenerReady) return;
        valueListenerReady = true;

        GM_addValueChangeListener(STORE_KEY, function(name, oldValue, newValue) {
            if (!newValue) return;

            try {
                latestSniff = JSON.parse(newValue);
            } catch (err) {
                latestSniff = {};
            }

            if (!document.getElementById('cx-ppt-downloader')) {
                forceCreateUI();
            }
            fillSniffedInfo(latestSniff);
        });
    }

    function injectPanelStyles() {
        if (document.getElementById(STYLE_ID)) return;

        const style = document.createElement('style');
        style.id = STYLE_ID;
        style.textContent = `
            #cx-ppt-downloader, #cx-ppt-downloader * {
                box-sizing: border-box;
            }

            #cx-ppt-downloader {
                --cx-red: #c5221f;
                --cx-blue: #1558d6;
                --cx-green: #188038;
                --cx-ink: #202124;
                --cx-muted: #5f6368;
                --cx-line: #dfe3e8;
                --cx-soft: #f8fafc;
                --cx-warn-bg: #fff7d6;
                --cx-warn-text: #6f4e00;
                --cx-radius: 8px;
            }

            #cx-ppt-downloader.cx-panel {
                position: fixed;
                top: 148px;
                right: 20px;
                z-index: 2147483647;
                display: flex;
                flex-direction: column;
                width: 372px;
                min-width: 304px;
                min-height: 260px;
                max-height: min(680px, calc(100dvh - 32px));
                overflow: auto;
                resize: both;
                border: 1px solid var(--cx-line);
                border-radius: var(--cx-radius);
                background: #ffffff;
                color: var(--cx-ink);
                box-shadow: 0 18px 48px rgba(32, 33, 36, 0.18), 0 2px 8px rgba(32, 33, 36, 0.08);
                font-family: "Microsoft YaHei", Arial, sans-serif;
                letter-spacing: 0;
                transform-origin: 100% 0;
            }

            #cx-ppt-downloader .cx-panel__header {
                display: flex;
                align-items: center;
                justify-content: space-between;
                gap: 10px;
                min-height: 44px;
                padding: 10px 12px;
                cursor: move;
                user-select: none;
                border-bottom: 1px solid rgba(255, 255, 255, 0.18);
                border-radius: 7px 7px 0 0;
                background: var(--cx-red);
                color: #ffffff;
            }

            #cx-ppt-downloader .cx-panel__title {
                display: flex;
                align-items: center;
                min-width: 0;
                gap: 8px;
                font-size: 14px;
                font-weight: 700;
                line-height: 1.25;
            }

            #cx-ppt-downloader .cx-panel__mark {
                width: 8px;
                height: 18px;
                border-radius: 999px;
                background: #ffffff;
                opacity: 0.88;
                flex: 0 0 auto;
            }

            #cx-ppt-downloader .cx-icon-btn {
                display: grid;
                place-items: center;
                width: 28px;
                height: 28px;
                flex: 0 0 28px;
                border: 0;
                border-radius: 6px;
                background: rgba(255, 255, 255, 0.16);
                color: #ffffff;
                cursor: pointer;
                font-size: 18px;
                line-height: 1;
            }

            #cx-ppt-downloader .cx-icon-btn:hover {
                background: rgba(255, 255, 255, 0.24);
            }

            #cx-ppt-downloader .cx-panel__body {
                display: flex;
                flex-direction: column;
                gap: 10px;
                padding: 14px;
                background: linear-gradient(180deg, #ffffff 0%, #fbfcfe 100%);
            }

            #cx-ppt-downloader .cx-note {
                color: var(--cx-muted);
                font-size: 12px;
                line-height: 1.55;
            }

            #cx-ppt-downloader .cx-field {
                display: flex;
                flex-direction: column;
                gap: 5px;
                min-width: 0;
            }

            #cx-ppt-downloader .cx-field--row {
                display: grid;
                grid-template-columns: 64px minmax(0, 1fr);
                align-items: center;
                gap: 8px;
            }

            #cx-ppt-downloader .cx-field__label {
                color: var(--cx-muted);
                font-size: 11px;
                font-weight: 700;
                line-height: 1.2;
                white-space: nowrap;
            }

            #cx-ppt-downloader input,
            #cx-ppt-downloader select {
                width: 100%;
                min-height: 34px;
                border: 1px solid var(--cx-line);
                border-radius: 6px;
                background: #ffffff;
                color: var(--cx-ink);
                font-size: 12px;
                line-height: 1.35;
                outline: none;
            }

            #cx-ppt-downloader input {
                padding: 8px 9px;
            }

            #cx-ppt-downloader select {
                padding: 7px 9px;
            }

            #cx-ppt-downloader input:focus,
            #cx-ppt-downloader select:focus {
                border-color: var(--cx-blue);
                box-shadow: 0 0 0 3px rgba(21, 88, 214, 0.14);
            }

            #cx-ppt-downloader .cx-btn {
                width: 100%;
                min-height: 38px;
                border: 0;
                border-radius: 6px;
                color: #ffffff;
                cursor: pointer;
                font-size: 13px;
                font-weight: 700;
                line-height: 1.25;
            }

            #cx-ppt-downloader .cx-btn:hover {
                filter: brightness(0.98);
            }

            #cx-ppt-downloader .cx-btn:active {
                transform: translateY(1px);
            }

            #cx-ppt-downloader .cx-btn:disabled {
                cursor: wait;
                filter: grayscale(0.24);
                opacity: 0.72;
            }

            #cx-ppt-downloader .cx-btn--primary {
                background: var(--cx-red);
            }

            #cx-ppt-downloader .cx-btn--ocr {
                background: var(--cx-blue);
            }

            #cx-ppt-downloader .cx-progress {
                height: 8px;
                overflow: hidden;
                border-radius: 999px;
                background: #e8eaed;
            }

            #cx-ppt-downloader .cx-progress__bar {
                width: 100%;
                height: 100%;
                border-radius: inherit;
                background: var(--cx-blue);
                transform-origin: 0 50%;
                transform: scaleX(0);
            }

            #cx-ppt-downloader .cx-status {
                min-height: 31px;
                padding: 8px;
                border-radius: 6px;
                background: var(--cx-warn-bg);
                color: var(--cx-warn-text);
                font-size: 12px;
                font-weight: 700;
                line-height: 1.35;
                text-align: center;
                word-break: break-word;
            }

            @media (max-width: 520px) {
                #cx-ppt-downloader.cx-panel {
                    top: 12px;
                    right: 12px;
                    left: 12px;
                    width: auto;
                    min-width: 0;
                    resize: vertical;
                }
            }

            @media (prefers-reduced-motion: reduce) {
                #cx-ppt-downloader .cx-progress__bar,
                #cx-ppt-downloader .cx-btn {
                    transition: none;
                }
            }
        `;

        document.head.appendChild(style);
    }

    function forceCreateUI() {
        if (document.getElementById('cx-ppt-downloader')) {
            fillSniffedInfo(latestSniff);
            return;
        }
        if (!document.body) return;

        injectPanelStyles();

        const panel = document.createElement('div');
        panel.id = 'cx-ppt-downloader';
        panel.className = 'cx-panel';

        panel.innerHTML = `
            <div id="cx-drag-header" class="cx-panel__header">
                <div class="cx-panel__title">
                    <span class="cx-panel__mark"></span>
                    <span>超星课件 PDF 下载器</span>
                </div>
                <button id="cx-close-btn" class="cx-icon-btn" title="关闭" aria-label="关闭面板">×</button>
            </div>
            <div class="cx-panel__body">
                <div id="cx-page-note" class="cx-note">
                    仅在检测到超星课件图片时显示。可自动嗅探，也可手动粘贴任意页的 .png 链接。
                </div>
                <label class="cx-field">
                    <span class="cx-field__label">图片地址</span>
                    <input type="text" id="cx-url-input" placeholder="等待嗅探或粘贴任意页 .png 链接">
                </label>
                <label class="cx-field">
                    <span class="cx-field__label">OCR 服务</span>
                    <input type="text" id="cx-ocr-base-url" title="本地 OCR Docker 服务地址" placeholder="http://127.0.0.1:8502">
                </label>
                <label class="cx-field cx-field--row">
                    <span class="cx-field__label">压缩等级</span>
                    <select id="cx-ocr-optimize" title="OCRmyPDF --optimize 等级，越高通常越小但更慢">
                        <option value="0">0 - 不额外压缩</option>
                        <option value="1">1 - 快速压缩</option>
                        <option value="2">2 - 均衡压缩</option>
                        <option value="3">3 - 最大压缩</option>
                    </select>
                </label>
                <label class="cx-field cx-field--row">
                    <span class="cx-field__label">OCR Engine</span>
                    <select id="cx-ocr-engine" title="LocalOCR Studio OCR engine">
                        <option value="tesseract">Tesseract / OCRmyPDF</option>
                        <option value="paddle">PaddleOCR High Accuracy</option>
                        <option value="paddle_vl">PaddleOCR-VL 1.6 Hybrid</option>
                    </select>
                </label>
                <label class="cx-field cx-field--row">
                    <span class="cx-field__label">Paddle Lang</span>
                    <select id="cx-ocr-paddle-lang" title="PaddleOCR language">
                        <option value="ch">Chinese Mixed</option>
                        <option value="en">English</option>
                    </select>
                </label>
                <button id="cx-download-btn" class="cx-btn cx-btn--primary">
                    开始下载并合并 PDF
                </button>
                <button id="cx-ocr-btn" class="cx-btn cx-btn--ocr">
                    OCR 双层 PDF（本地工具）
                </button>
                <div id="cx-progress-wrap" class="cx-progress" aria-hidden="true">
                    <div id="cx-progress-bar" class="cx-progress__bar"></div>
                </div>
                <div id="cx-status" class="cx-status">
                    就绪，等待课件图片地址...
                </div>
            </div>
        `;

        document.body.appendChild(panel);
        document.getElementById('cx-download-btn').onclick = startDownload;
        document.getElementById('cx-ocr-btn').onclick = startOcrDownload;
        document.getElementById('cx-ocr-base-url').value = getOcrBaseUrl();
        document.getElementById('cx-ocr-optimize').value = getOcrOptimizeLevel();
        document.getElementById('cx-ocr-engine').value = getOcrEngine();
        document.getElementById('cx-ocr-paddle-lang').value = getOcrPaddleLang();
        document.getElementById('cx-ocr-base-url').onchange = (event) => {
            const baseUrl = normalizeOcrBaseUrl(event.target.value);
            event.target.value = baseUrl;
            GM_setValue(OCR_BASE_URL_KEY, baseUrl);
        };
        document.getElementById('cx-ocr-optimize').onchange = (event) => {
            GM_setValue(OCR_OPTIMIZE_KEY, normalizeOptimizeLevel(event.target.value));
        };
        document.getElementById('cx-ocr-engine').onchange = (event) => {
            GM_setValue(OCR_ENGINE_KEY, normalizeOcrEngine(event.target.value));
        };
        document.getElementById('cx-ocr-paddle-lang').onchange = (event) => {
            GM_setValue(OCR_PADDLE_LANG_KEY, normalizePaddleLang(event.target.value));
        };
        document.getElementById('cx-close-btn').onclick = () => closePanel(panel);
        initDrag(panel);
        updateProgress(0);
        animatePanelEntrance(panel);
        fillSniffedInfo(latestSniff);
    }

    function fillSniffedInfo(info) {
        if (!info?.url) return;

        const inputEl = document.getElementById('cx-url-input');
        const btnEl = document.getElementById('cx-download-btn');
        const noteEl = document.getElementById('cx-page-note');

        if (inputEl && !btnEl?.disabled) {
            inputEl.value = info.url;
            updateStatus(`已自动嗅探到课件${info.pageCount ? `，共 ${info.pageCount} 页` : ''}`, '#155724', '#d4edda');
        }

        if (noteEl && info.title) {
            noteEl.textContent = `当前课件：${info.title}${info.pageCount ? `（${info.pageCount} 页）` : ''}`;
        }
    }

    function initDrag(panel) {
        const header = panel.querySelector('#cx-drag-header');
        let isDragging = false;
        let startX, startY, initialLeft, initialTop;

        header.addEventListener('mousedown', function(e) {
            if (e.target.closest('button')) return;

            isDragging = true;
            startX = e.clientX;
            startY = e.clientY;

            const rect = panel.getBoundingClientRect();
            initialLeft = rect.left;
            initialTop = rect.top;

            panel.style.right = 'auto';
            panel.style.bottom = 'auto';
            panel.style.left = initialLeft + 'px';
            panel.style.top = initialTop + 'px';

            document.addEventListener('mousemove', onMouseMove);
            document.addEventListener('mouseup', onMouseUp);
        });

        function onMouseMove(e) {
            if (!isDragging) return;
            e.preventDefault();

            const dx = e.clientX - startX;
            const dy = e.clientY - startY;
            panel.style.left = `${Math.max(0, initialLeft + dx)}px`;
            panel.style.top = `${Math.max(0, initialTop + dy)}px`;
        }

        function onMouseUp() {
            isDragging = false;
            document.removeEventListener('mousemove', onMouseMove);
            document.removeEventListener('mouseup', onMouseUp);
        }
    }

    async function startDownload() {
        const inputUrl = document.getElementById('cx-url-input').value.trim();
        const btn = document.getElementById('cx-download-btn');

        if (!inputUrl || !inputUrl.match(PNG_PAGE_RE)) {
            updateStatus('链接格式错误，请粘贴任意页 .png 图片链接', '#721c24', '#f8d7da');
            return;
        }

        const templates = buildImageTemplates(inputUrl);
        const knownPageCount = Number(latestSniff?.pageCount || 0);

        btn.disabled = true;
        btn.innerText = '正在打包，请勿关闭页面...';
        animateButtonBusy(btn);

        const { jsPDF } = window.jspdf;
        const pdf = new jsPDF();
        let width = 0;
        let height = 0;
        let failCount = 0;
        let pageIndex = 1;
        let savedPages = 0;
        let useThumb = false;

        while (true) {
            if (knownPageCount && pageIndex > knownPageCount) break;

            updateStatus(`正在抓取第 ${pageIndex}${knownPageCount ? ` / ${knownPageCount}` : ''} 页...`, '#856404', '#fff3cd');
            const currentUrl = getPageUrl(templates, pageIndex, useThumb);

            try {
                const imgData = await fetchImage(currentUrl);

                if (savedPages === 0) {
                    width = imgData.width;
                    height = imgData.height;
                    pdf.deletePage(1);
                }

                pdf.addPage([width, height], width > height ? 'l' : 'p');
                pdf.addImage(imgData.data, 'PNG', 0, 0, width, height);

                pageIndex++;
                savedPages++;
                failCount = 0;
            } catch (err) {
                if ((err.status === 404 || err.status === 403) && templates.isThumb && !useThumb) {
                    useThumb = true;
                    continue;
                }

                if (!knownPageCount && (err.status === 404 || err.status === 403)) {
                    failCount++;
                    if (failCount >= 2) break;
                    pageIndex++;
                    continue;
                }

                updateStatus(`第 ${pageIndex} 页抓取失败：${err.status || '网络异常'}`, '#721c24', '#f8d7da');
                break;
            }
        }

        if (savedPages === 0) {
            updateStatus('抓取失败，请检查链接是否已过期', '#721c24', '#f8d7da');
        } else {
            const filename = sanitizeFilename(latestSniff?.title || '超星课件') + '.pdf';
            updateStatus('下载完毕，正在生成 PDF 文件...', '#155724', '#d4edda');
            pdf.save(filename);
            updateStatus(`保存成功，共打包 ${savedPages} 页`, '#155724', '#d4edda');
        }

        window.setTimeout(() => {
            btn.disabled = false;
            btn.innerText = '开始下载并合并 PDF';
            animateButtonReady(btn);
        }, 3000);
    }

    async function startOcrDownload() {
        const inputUrl = document.getElementById('cx-url-input').value.trim();
        const btn = document.getElementById('cx-ocr-btn');
        const normalBtn = document.getElementById('cx-download-btn');

        if (!inputUrl || !inputUrl.match(PNG_PAGE_RE)) {
            updateStatus('链接格式错误，请粘贴任意页 .png 图片链接', '#721c24', '#f8d7da');
            return;
        }

        btn.disabled = true;
        normalBtn.disabled = true;
        btn.innerText = '正在发送到本地 OCR...';
        animateButtonBusy(btn);
        updateProgress(2);

        try {
            const ocrBaseUrl = await resolveReachableOcrBaseUrl(getOcrBaseUrlFromUI());
            const optimizeLevel = getOcrOptimizeLevelFromUI();
            const ocrEngine = getOcrEngineFromUI();
            const paddleLang = getOcrPaddleLangFromUI();

            const formData = new FormData();
            const filename = sanitizeFilename(latestSniff?.title || '超星课件') + '.pdf';
            const images = await collectImageBlobs(inputUrl, (pageIndex, total, savedCount) => {
                const done = Math.max(savedCount || 0, pageIndex - 1);
                if (total) {
                    updateProgress(5 + Math.min(35, Math.round((done / total) * 35)));
                } else {
                    updateProgress(Math.min(35, 5 + done));
                }
                updateStatus(`正在抓取 OCR 图片第 ${pageIndex}${total ? ` / ${total}` : ''} 页，已完成 ${savedCount || 0} 页...`, '#174ea6', '#d2e3fc');
            });

            if (!images.length) {
                throw new Error('没有抓取到可上传的课件图片。');
            }

            images.forEach((item) => {
                formData.append('files', item.blob, `${String(item.page).padStart(4, '0')}.png`);
            });
            formData.append('use_ocr', 'true');
            formData.append('optimize', optimizeLevel);
            formData.append('engine', ocrEngine);
            formData.append('paddle_lang', paddleLang);
            formData.append('output_name', filename);

            updateProgress(42);
            updateStatus(`已抓取 ${images.length} 页，正在提交本地 OCR（${getOcrEngineLabel(ocrEngine)}，压缩等级 ${optimizeLevel}）...`, '#174ea6', '#d2e3fc');
            const result = await submitOcrJobOrRunSync(ocrBaseUrl, formData, optimizeLevel, ocrEngine);
            if (!result.ok || !result.download) {
                throw new Error(result.error || '本地 OCR 工具没有返回下载地址。');
            }

            updateProgress(96);
            updateStatus('OCR 完成，正在下载双层 PDF...', '#155724', '#d4edda');
            const blob = await downloadBlob(`${ocrBaseUrl}${result.download}`);
            saveBlob(blob, result.name || filename);
            if (result.bundle) {
                updateStatus('双层 PDF 已保存，正在下载 PaddleOCR-VL 结构化结果包...', '#155724', '#d4edda');
                const bundleBlob = await downloadBlob(`${ocrBaseUrl}${result.bundle}`);
                const bundleName = decodeURIComponent(result.bundle.split('/').pop() || `${filename.replace(/\.pdf$/i, '')}.paddleocr-vl.zip`);
                saveBlob(bundleBlob, bundleName);
            }
            updateProgress(100);
            updateStatus(`${getOcrEngineLabel(ocrEngine)} 处理结果保存成功：${result.name || filename}`, '#155724', '#d4edda');
        } catch (err) {
            const message = String(err?.message || err || '未知错误');
            updateProgress(100, true);
            updateStatus(`OCR 失败：${message}`, '#721c24', '#f8d7da');
        } finally {
            window.setTimeout(() => {
                btn.disabled = false;
                normalBtn.disabled = false;
                btn.innerText = 'OCR 双层 PDF（本地工具）';
                animateButtonReady(btn);
                if (!document.getElementById('cx-status')?.innerText?.includes('处理结果保存成功')) {
                    updateProgress(0);
                }
            }, 3000);
        }
    }

    async function collectImageBlobs(inputUrl, onProgress) {
        const templates = buildImageTemplates(inputUrl);
        const knownPageCount = Number(latestSniff?.pageCount || 0);
        const images = [];
        let pageIndex = 1;
        let failCount = 0;
        let useThumb = false;

        while (true) {
            if (knownPageCount && pageIndex > knownPageCount) break;
            onProgress?.(pageIndex, knownPageCount, images.length);

            try {
                const blob = await fetchBlob(getPageUrl(templates, pageIndex, useThumb));
                images.push({ page: pageIndex, blob });
                onProgress?.(pageIndex, knownPageCount, images.length);
                pageIndex++;
                failCount = 0;
            } catch (err) {
                if ((err.status === 404 || err.status === 403) && templates.isThumb && !useThumb) {
                    useThumb = true;
                    continue;
                }

                if (!knownPageCount && (err.status === 404 || err.status === 403)) {
                    failCount++;
                    if (failCount >= 2) break;
                    pageIndex++;
                    continue;
                }

                throw new Error(`第 ${pageIndex} 页抓取失败：${err.status || '网络异常'}`);
            }
        }

        return images;
    }

    function buildImageTemplates(inputUrl) {
        const normalizedUrl = normalizeToFirstPage(inputUrl);
        const isThumb = normalizedUrl.includes('/thumb/');
        const highResUrl = isThumb ? normalizedUrl.replace('/thumb/', '/') : normalizedUrl;

        return {
            isThumb,
            thumbTemplate: normalizedUrl.replace(PNG_PAGE_RE, (full) => full.replace('1.png', '${page}.png')),
            highResTemplate: highResUrl.replace(PNG_PAGE_RE, (full) => full.replace('1.png', '${page}.png'))
        };
    }

    function getPageUrl(templates, pageIndex, useThumb) {
        return (useThumb ? templates.thumbTemplate : templates.highResTemplate).replace('${page}', pageIndex);
    }

    function getOcrBaseUrl() {
        return normalizeOcrBaseUrl(GM_getValue(OCR_BASE_URL_KEY, DEFAULT_OCR_BASE_URL));
    }

    function getOcrBaseUrlFromUI() {
        const input = document.getElementById('cx-ocr-base-url');
        const baseUrl = normalizeOcrBaseUrl(input?.value || getOcrBaseUrl());
        if (input) input.value = baseUrl;
        GM_setValue(OCR_BASE_URL_KEY, baseUrl);
        return baseUrl;
    }

    function normalizeOcrBaseUrl(url) {
        const trimmed = String(url || '').trim() || DEFAULT_OCR_BASE_URL;
        return trimmed.replace(/\/+$/, '');
    }

    function getOcrOptimizeLevel() {
        return normalizeOptimizeLevel(GM_getValue(OCR_OPTIMIZE_KEY, DEFAULT_OCR_OPTIMIZE));
    }

    function getOcrOptimizeLevelFromUI() {
        const select = document.getElementById('cx-ocr-optimize');
        const level = normalizeOptimizeLevel(select?.value || getOcrOptimizeLevel());
        if (select) select.value = level;
        GM_setValue(OCR_OPTIMIZE_KEY, level);
        return level;
    }

    function normalizeOptimizeLevel(value) {
        const level = String(value ?? DEFAULT_OCR_OPTIMIZE);
        return ['0', '1', '2', '3'].includes(level) ? level : DEFAULT_OCR_OPTIMIZE;
    }

    function getOcrEngine() {
        return normalizeOcrEngine(GM_getValue(OCR_ENGINE_KEY, DEFAULT_OCR_ENGINE));
    }

    function getOcrEngineFromUI() {
        const select = document.getElementById('cx-ocr-engine');
        const engine = normalizeOcrEngine(select?.value || getOcrEngine());
        if (select) select.value = engine;
        GM_setValue(OCR_ENGINE_KEY, engine);
        return engine;
    }

    function normalizeOcrEngine(value) {
        return ['paddle', 'paddle_vl'].includes(value) ? value : DEFAULT_OCR_ENGINE;
    }

    function getOcrEngineLabel(engine) {
        const normalized = normalizeOcrEngine(engine);
        if (normalized === 'paddle_vl') return 'PaddleOCR-VL 1.6';
        return normalized === 'paddle' ? 'PaddleOCR' : 'Tesseract/OCRmyPDF';
    }

    function getOcrPaddleLang() {
        return normalizePaddleLang(GM_getValue(OCR_PADDLE_LANG_KEY, DEFAULT_OCR_PADDLE_LANG));
    }

    function getOcrPaddleLangFromUI() {
        const select = document.getElementById('cx-ocr-paddle-lang');
        const lang = normalizePaddleLang(select?.value || getOcrPaddleLang());
        if (select) select.value = lang;
        GM_setValue(OCR_PADDLE_LANG_KEY, lang);
        return lang;
    }

    function normalizePaddleLang(value) {
        return value === 'en' ? 'en' : DEFAULT_OCR_PADDLE_LANG;
    }

    function registerOcrMenuCommand() {
        if (typeof GM_registerMenuCommand !== 'function') return;

        GM_registerMenuCommand('设置 LocalOCR Studio 服务地址', () => {
            const current = getOcrBaseUrl();
            const next = window.prompt('请输入 LocalOCR Studio 地址：', current);
            if (next === null) return;

            const baseUrl = normalizeOcrBaseUrl(next);
            GM_setValue(OCR_BASE_URL_KEY, baseUrl);

            const input = document.getElementById('cx-ocr-base-url');
            if (input) input.value = baseUrl;
            updateStatus(`OCR 服务地址已设为：${baseUrl}`, '#155724', '#d4edda');
        });
    }

    async function resolveReachableOcrBaseUrl(preferredBaseUrl) {
        const candidates = getOcrBaseUrlCandidates(preferredBaseUrl);
        const errors = [];

        for (const baseUrl of candidates) {
            updateStatus(`正在连接本地 OCR 服务：${baseUrl}`, '#174ea6', '#d2e3fc');
            try {
                await checkOcrServer(baseUrl);
                if (baseUrl !== preferredBaseUrl) {
                    const input = document.getElementById('cx-ocr-base-url');
                    if (input) input.value = baseUrl;
                    GM_setValue(OCR_BASE_URL_KEY, baseUrl);
                    updateStatus(`已自动切换 OCR 服务地址：${baseUrl}`, '#155724', '#d4edda');
                }
                return baseUrl;
            } catch (err) {
                errors.push(`${baseUrl}：${err?.message || err}`);
            }
        }

        throw new Error(`无法连接本地 OCR 服务。已尝试 ${candidates.join('、')}。${errors.join('；')}`);
    }

    function getOcrBaseUrlCandidates(preferredBaseUrl) {
        const candidates = [normalizeOcrBaseUrl(preferredBaseUrl)];
        const url = candidates[0];

        if (url === 'http://localhost:8502') {
            candidates.push('http://127.0.0.1:8502');
        } else if (url === 'http://127.0.0.1:8502') {
            candidates.push('http://localhost:8502');
        }

        return Array.from(new Set(candidates));
    }

    async function checkOcrServer(baseUrl) {
        try {
            await requestOk(`${baseUrl}/api/health`, 3000);
        } catch (err) {
            if (err?.status === 404) {
                await requestOk(`${baseUrl}/`, 3000);
                return;
            }
            throw err;
        }
    }

    function requestOk(url, timeout) {
        return new Promise((resolve, reject) => {
            GM_xmlhttpRequest({
                method: 'GET',
                url,
                timeout,
                onload: (res) => {
                    if (res.status >= 200 && res.status < 300) {
                        resolve();
                    } else {
                        const error = new Error(`HTTP ${res.status}`);
                        error.status = res.status;
                        reject(error);
                    }
                },
                ontimeout: () => reject(new Error('请求超时')),
                onerror: () => {
                    const error = new Error('浏览器或脚本管理器拦截了请求');
                    error.canFallbackToFetch = true;
                    reject(error);
                }
            });
        }).catch(async (err) => {
            if (!err?.canFallbackToFetch) throw err;
            await requestOkWithFetch(url, err);
        });
    }

    async function requestOkWithFetch(url, originalError) {
        let response;
        try {
            response = await fetch(url, {
                method: 'GET',
                mode: 'cors'
            });
        } catch (err) {
            throw new Error(`${originalError.message}，fetch 兜底也失败：${err?.message || err}`);
        }

        if (!response.ok) {
            const error = new Error(`HTTP ${response.status}`);
            error.status = response.status;
            throw error;
        }
    }

    async function submitOcrJobOrRunSync(baseUrl, formData, optimizeLevel, ocrEngine) {
        let job;
        try {
            job = await postFormJson(`${baseUrl}/api/image/pdf/job`, formData);
        } catch (err) {
            if (!String(err?.message || '').includes('HTTP 404')) {
                throw err;
            }

            updateProgress(50);
            updateStatus(`服务端暂无进度接口，正在同步 OCR（${getOcrEngineLabel(ocrEngine)}，等级 ${optimizeLevel}）...`, '#174ea6', '#d2e3fc');
            return postFormJson(`${baseUrl}/api/image/pdf`, formData);
        }

        if (!job.ok || !job.job_id) {
            throw new Error(job.error || '本地 OCR 工具没有返回任务编号。');
        }

        return pollOcrJob(baseUrl, job.job_id, ocrEngine);
    }

    async function pollOcrJob(baseUrl, jobId, ocrEngine) {
        let visualProgress = 50;

        while (true) {
            const job = await getJson(`${baseUrl}/api/image/pdf/job/${jobId}`);
            const status = job.status || 'running';
            const progress = Number(job.progress || visualProgress);

            if (status === 'done') {
                updateProgress(100);
                return job;
            }

            if (status === 'failed') {
                throw new Error(job.error || job.message || '本地 OCR 任务失败。');
            }

            visualProgress = Math.max(progress, Math.min(95, visualProgress + 2));
            updateProgress(visualProgress);
            updateStatus(job.message || `正在本地 OCR（${getOcrEngineLabel(ocrEngine)}），进度 ${Math.round(visualProgress)}%...`, '#174ea6', '#d2e3fc');
            await sleep(1500);
        }
    }

    function sleep(ms) {
        return new Promise(resolve => window.setTimeout(resolve, ms));
    }

    function postFormJson(url, formData) {
        return new Promise((resolve, reject) => {
            GM_xmlhttpRequest({
                method: 'POST',
                url,
                data: formData,
                timeout: 30 * 60 * 1000,
                onload: (res) => {
                    try {
                        const data = JSON.parse(res.responseText || '{}');
                        if (res.status >= 200 && res.status < 300 && data.ok !== false) {
                            resolve(data);
                        } else {
                            const error = new Error(data.error || `HTTP ${res.status}`);
                            error.status = res.status;
                            reject(error);
                        }
                    } catch (err) {
                        reject(new Error('本地 OCR 工具返回了非 JSON 响应。'));
                    }
                },
                ontimeout: () => reject(new Error('本地 OCR 超时，课件较大时可稍后重试。')),
                onerror: () => {
                    const error = new Error('提交到本地 OCR 工具失败。');
                    error.canFallbackToFetch = true;
                    reject(error);
                }
            });
        }).catch(async (err) => {
            if (!err?.canFallbackToFetch) throw err;
            return postFormJsonWithFetch(url, formData, err);
        });
    }

    async function postFormJsonWithFetch(url, formData, originalError) {
        let response;
        try {
            response = await fetch(url, {
                method: 'POST',
                mode: 'cors',
                body: formData
            });
        } catch (err) {
            throw new Error(`${originalError.message} fetch 兜底也失败：${err?.message || err}`);
        }

        let data = {};
        try {
            data = await response.json();
        } catch (err) {
            throw new Error('本地 OCR 工具返回了非 JSON 响应。');
        }

        if (response.ok && data.ok !== false) {
            return data;
        }

        throw new Error(data.error || `HTTP ${response.status}`);
    }

    function getJson(url) {
        return new Promise((resolve, reject) => {
            GM_xmlhttpRequest({
                method: 'GET',
                url,
                timeout: 30 * 1000,
                onload: (res) => {
                    try {
                        const data = JSON.parse(res.responseText || '{}');
                        if (res.status >= 200 && res.status < 300 && data.ok !== false) {
                            resolve(data);
                        } else {
                            const error = new Error(data.error || `HTTP ${res.status}`);
                            error.status = res.status;
                            reject(error);
                        }
                    } catch (err) {
                        reject(new Error('本地 OCR 工具返回了非 JSON 响应。'));
                    }
                },
                ontimeout: () => reject(new Error('读取 OCR 进度超时。')),
                onerror: () => {
                    const error = new Error('读取 OCR 进度失败。');
                    error.canFallbackToFetch = true;
                    reject(error);
                }
            });
        }).catch(async (err) => {
            if (!err?.canFallbackToFetch) throw err;
            return getJsonWithFetch(url, err);
        });
    }

    async function getJsonWithFetch(url, originalError) {
        let response;
        try {
            response = await fetch(url, { mode: 'cors' });
        } catch (err) {
            throw new Error(`${originalError.message} fetch 兜底也失败：${err?.message || err}`);
        }

        let data = {};
        try {
            data = await response.json();
        } catch (err) {
            throw new Error('本地 OCR 工具返回了非 JSON 响应。');
        }

        if (response.ok && data.ok !== false) {
            return data;
        }

        const error = new Error(data.error || `HTTP ${response.status}`);
        error.status = response.status;
        throw error;
    }

    function downloadBlob(url) {
        return new Promise((resolve, reject) => {
            GM_xmlhttpRequest({
                method: 'GET',
                url,
                responseType: 'blob',
                timeout: 5 * 60 * 1000,
                onload: (res) => {
                    if (res.status === 200) {
                        resolve(res.response);
                    } else {
                        reject(new Error(`下载 OCR 结果失败：HTTP ${res.status}`));
                    }
                },
                ontimeout: () => reject(new Error('下载 OCR 结果超时。')),
                onerror: () => {
                    const error = new Error('下载 OCR 结果失败。');
                    error.canFallbackToFetch = true;
                    reject(error);
                }
            });
        }).catch(async (err) => {
            if (!err?.canFallbackToFetch) throw err;
            return downloadBlobWithFetch(url, err);
        });
    }

    async function downloadBlobWithFetch(url, originalError) {
        let response;
        try {
            response = await fetch(url, { mode: 'cors' });
        } catch (err) {
            throw new Error(`${originalError.message} fetch 兜底也失败：${err?.message || err}`);
        }

        if (!response.ok) {
            throw new Error(`下载 OCR 结果失败：HTTP ${response.status}`);
        }

        return response.blob();
    }

    function saveBlob(blob, filename) {
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

    function sanitizeFilename(name) {
        return String(name).replace(/[\\/:*?"<>|]+/g, '_').replace(/\s+/g, ' ').trim() || '超星课件';
    }

    function updateStatus(text, color, bg) {
        const el = document.getElementById('cx-status');
        if (!el) return;

        el.innerText = text;
        el.style.color = color;
        el.style.background = bg;
        animateStatusRefresh(el);
    }

    function updateProgress(percent, isError = false) {
        const bar = document.getElementById('cx-progress-bar');
        if (!bar) return;

        const value = Math.max(0, Math.min(100, Number(percent) || 0));
        const scale = value / 100;

        if (isError) {
            bar.style.backgroundColor = '#d93025';
        } else if (value >= 100) {
            bar.style.backgroundColor = '#188038';
        } else {
            bar.style.backgroundColor = '#1558d6';
        }

        if (canAnimate()) {
            window.gsap.to(bar, {
                scaleX: scale,
                duration: 0.25,
                ease: 'power1.out',
                overwrite: 'auto'
            });
        } else {
            bar.style.transform = `scaleX(${scale})`;
        }
    }

    function canAnimate() {
        return Boolean(
            window.gsap &&
            !window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches
        );
    }

    function animatePanelEntrance(panel) {
        if (!canAnimate()) return;

        window.gsap.fromTo(panel, {
            autoAlpha: 0,
            y: -8,
            scale: 0.985
        }, {
            autoAlpha: 1,
            y: 0,
            scale: 1,
            duration: 0.24,
            ease: 'power2.out',
            overwrite: 'auto',
            clearProps: 'transform'
        });

        window.gsap.from(panel.querySelectorAll('.cx-note, .cx-field, .cx-btn, .cx-progress, .cx-status'), {
            autoAlpha: 0,
            y: 6,
            duration: 0.2,
            ease: 'power1.out',
            stagger: 0.025,
            delay: 0.04,
            overwrite: 'auto'
        });
    }

    function animateStatusRefresh(el) {
        if (!canAnimate()) return;

        window.gsap.fromTo(el, {
            autoAlpha: 0.82,
            y: -2
        }, {
            autoAlpha: 1,
            y: 0,
            duration: 0.16,
            ease: 'power1.out',
            overwrite: 'auto'
        });
    }

    function animateButtonBusy(button) {
        if (!button || !canAnimate()) return;

        window.gsap.to(button, {
            scale: 0.985,
            duration: 0.14,
            ease: 'power1.out',
            overwrite: 'auto'
        });
    }

    function animateButtonReady(button) {
        if (!button || !canAnimate()) return;

        window.gsap.to(button, {
            scale: 1,
            duration: 0.18,
            ease: 'power1.out',
            overwrite: 'auto',
            clearProps: 'transform'
        });
    }

    function closePanel(panel) {
        if (!panel) return;

        if (!canAnimate()) {
            panel.remove();
            return;
        }

        window.gsap.to(panel, {
            autoAlpha: 0,
            y: -6,
            scale: 0.985,
            duration: 0.16,
            ease: 'power1.in',
            overwrite: 'auto',
            onComplete: () => panel.remove()
        });
    }

    function fetchImage(url) {
        return new Promise((resolve, reject) => {
            GM_xmlhttpRequest({
                method: 'GET',
                url,
                responseType: 'blob',
                onload: function(res) {
                    if (res.status !== 200) {
                        reject({ status: res.status });
                        return;
                    }

                    const reader = new FileReader();
                    reader.onloadend = () => {
                        const img = new Image();
                        img.onload = () => resolve({
                            data: reader.result,
                            width: img.width * 0.264583,
                            height: img.height * 0.264583
                        });
                        img.onerror = () => reject({ status: 'format_error' });
                        img.src = reader.result;
                    };
                    reader.onerror = () => reject({ status: 'read_error' });
                    reader.readAsDataURL(res.response);
                },
                onerror: () => reject({ status: 'network_error' })
            });
        });
    }

    function fetchBlob(url) {
        return new Promise((resolve, reject) => {
            GM_xmlhttpRequest({
                method: 'GET',
                url,
                responseType: 'blob',
                onload: function(res) {
                    if (res.status === 200) {
                        resolve(res.response);
                    } else {
                        reject({ status: res.status });
                    }
                },
                onerror: () => reject({ status: 'network_error' })
            });
        });
    }
})();
