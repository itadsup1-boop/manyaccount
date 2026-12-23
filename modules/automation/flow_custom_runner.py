"""Generic user-defined workflow runner for the main Google Flow web interface.

Allows the user to paste HTML snippets and define an ordered list of standard browser
steps (`click`, `dblclick`, `fill_prompt`, `upload_model`, `upload_garment`,
`wait_seconds`, `wait_visible`, `wait_hidden`, `download_mp4`, `save_image`).

Uses standard, documented Playwright (Chrome) or Selenium (Mozilla Firefox) actions
without stealth/anti-detection modifications.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any, Callable
from urllib.parse import urlsplit

DEFAULT_MAIN_FLOW_URL = "https://flow.google.com/project/fd01a4a9-1a97-48bf-a3ff-6ab8762fa4a5"

DEFAULT_STEP_DELAY_SEC = 2.0

VALID_FLOW_ASPECT_RATIOS = (
    "9:16",
    "16:9",
    "1:1",
    "3:4",
    "4:3",
    "4:5",
    "5:4",
    "2:3",
    "3:2",
    "21:9",
    "4:1",
    "8:1",
    "1:4",
    "1:8",
)
VALID_FLOW_IMAGE_MODELS = (
    "Nano Banana 2 Lite",
    "Nano Banana 2.1",
    "Nano Banana 3",
)
DEFAULT_FLOW_IMAGE_MODEL = "Nano Banana 2.1"
VALID_FLOW_VIDEO_MODELS = (
    "Omni 1.2 Flash",
    "Veo 3.1 - Lite",
)
DEFAULT_FLOW_VIDEO_MODEL = "Omni 1.2 Flash"
DEFAULT_FLOW_IMAGE_OUTPUT_COUNT = 1
MIN_FLOW_VIDEO_CLIP_SECONDS = 3
MAX_FLOW_VIDEO_CLIP_SECONDS = 15
DEFAULT_FLOW_VIDEO_CLIP_SECONDS = 8
DEFAULT_MAX_ERROR_RETRIES = 5

_NON_RETRYABLE_ERROR_PATTERNS = (
    "hoạt động bất thường",
    "unusual activity",
    "tiện ích trình duyệt",
    "browser extension",
    "recaptcha",
    "captcha",
    "suspicious activity",
    "automated",
    "verify you are human",
    "not a robot",
    "xác minh",
    "quá nhiều yêu cầu",
    "too many requests",
    "rate limit",
    "hết tín dụng",
    "out of credits",
    "insufficient credits",
    "hạn mức",
    "quota",
    "vi phạm chính sách",
    "vi phạm các chính sách",
    "chính sách của chúng tôi",
    "violat",
    "policy",
    "guidelines",
    "nguyên tắc",
    "unsafe",
    "bị chặn",
    "blocked",
    "không được phép",
)

VALID_CUSTOM_ACTIONS = (
    "click",
    "dblclick",
    "focus_chat_box",
    "configure_image_settings",
    "configure_view_settings",
    "configure_video_mode",
    "fill_prompt",
    "fill_video_prompt",
    "upload_model",
    "upload_garment",
    "upload_generated_image",
    "select_asset_model",
    "select_asset_garment",
    "select_asset_generated",
    "select_voice",
    "wait_seconds",
    "wait_visible",
    "wait_hidden",
    "wait_download_image",
    "wait_download_video",
    "download_mp4",
    "save_image",
)

VIDEO_PHASE_ACTIONS = (
    "configure_video_mode",
    "upload_generated_image",
    "select_asset_generated",
    "select_voice",
    "fill_video_prompt",
    "wait_download_video",
)

# Exact 30 built-in voices in Google Flow's '+' -> 'Giọng nói' (<flow-add-menu-side-nav>) virtual list.
FLOW_VOICE_CATALOG: tuple[tuple[str, str, str], ...] = (
    ("Achernar", "Female, soft, high pitch", "Nữ, dịu nhẹ, tông cao"),
    ("Aoede", "Female, breezy, mid pitch", "Nữ, tự nhiên, tông vừa"),
    ("Autonoe", "Female, bright, mid pitch", "Nữ, tươi sáng, tông vừa"),
    ("Callirrhoe", "Female, easy-going, mid pitch", "Nữ, nhẹ nhàng dễ gần, tông vừa"),
    ("Despina", "Female, smooth, mid pitch", "Nữ, mượt mà, tông vừa"),
    ("Erinome", "Female, clear, mid pitch", "Nữ, rõ chữ, tông vừa"),
    ("Gacrux", "Female, mature, mid pitch", "Nữ, chững chạc, tông vừa"),
    ("Kore", "Female, firm, mid pitch", "Nữ, dứt khoát, tông vừa"),
    ("Laomedeia", "Female, upbeat, mid pitch", "Nữ, năng động vui tươi, tông vừa"),
    ("Leda", "Female, youthful, mid-high pitch", "Nữ, trẻ trung, tông cao vừa"),
    ("Pulcherrima", "Female, forward, mid pitch", "Nữ, tự tin nổi bật, tông vừa"),
    ("Sulafat", "Female, warm, mid pitch", "Nữ, ấm áp, tông vừa"),
    ("Vindemiatrix", "Female, gentle, mid pitch", "Nữ, êm dịu nhẹ nhàng, tông vừa"),
    ("Zephyr", "Female, bright, high pitch", "Nữ, trong trẻo tươi sáng, tông cao"),
    ("Achird", "Male, friendly, mid pitch", "Nam, thân thiện, tông vừa"),
    ("Algenib", "Male, gravelly, low pitch", "Nam, trầm khàn, tông thấp"),
    ("Algieba", "Male, easy-going, mid-low pitch", "Nam, thoải mái, tông trung thấp"),
    ("Alnilam", "Male, firm, mid-low pitch", "Nam, dứt khoát, tông trung thấp"),
    ("Charon", "Male, informative, lower pitch", "Nam, truyền đạt rõ ràng, tông trầm"),
    ("Enceladus", "Male, breathy, lower pitch", "Nam, nhẹ hơi trầm ấm, tông trầm"),
    ("Fenrir", "Male, excitable, younger pitch", "Nam, trẻ trung hào hứng"),
    ("Iapetus", "Male, clear, mid-low pitch", "Nam, rõ chữ, tông trung thấp"),
    ("Orus", "Male, firm, lower pitch", "Nam, trầm chắc chắn, tông trầm"),
    ("Puck", "Male, upbeat, mid pitch", "Nam, năng động vui tươi, tông vừa"),
    ("Rasalgethi", "Male, informative, mid pitch", "Nam, thuyết phục rõ ràng, tông vừa"),
    ("Sadachbia", "Male, lively, lower pitch", "Nam, sôi nổi, tông trầm"),
    ("Sadaltager", "Male, knowledgeable, mid pitch", "Nam, điềm đạm am hiểu, tông vừa"),
    ("Schedar", "Male, even, mid-low pitch", "Nam, đều giọng dễ nghe, tông trung thấp"),
    ("Umbriel", "Male, easy-going, lower pitch", "Nam, thư thái, tông trầm"),
    ("Zubenelgenubi", "Male, casual, mid-low pitch", "Nam, tự nhiên gần gũi, tông trung thấp"),
)
FLOW_VOICE_NAMES_BY_LOWER: dict[str, str] = {name.lower(): name for name, _, _ in FLOW_VOICE_CATALOG}


def extract_flow_voice_name(raw: Any) -> str:
    """Resolve a Flow voice title (e.g. 'Achernar') from either a label ('Achernar — Nữ...') or bare name."""
    text = str(raw or "").strip()
    if not text or text.lower() in {"none", "__none__", "auto", "default", "không chọn"}:
        return ""
    low = text.lower()
    if low in FLOW_VOICE_NAMES_BY_LOWER:
        return FLOW_VOICE_NAMES_BY_LOWER[low]
    # Format: "Achernar — Nữ, dịu nhẹ, tông cao" or "Achernar - Female, soft..."
    head = re.split(r"\s*(?:—|–|-|\(|:|\|)\s*", text, maxsplit=1)[0].strip()
    if head.lower() in FLOW_VOICE_NAMES_BY_LOWER:
        return FLOW_VOICE_NAMES_BY_LOWER[head.lower()]
    # Fallback: check if any known Flow voice appears as a standalone word
    for vlow, vname in FLOW_VOICE_NAMES_BY_LOWER.items():
        if re.search(rf"\b{re.escape(vlow)}\b", low):
            return vname
    # Allow user-entered custom short ASCII voice name (1–2 words, e.g. newly added Flow voice)
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{1,31}", head):
        return head
    return ""

MAIN_PROMPT_BOX_SELECTORS = [
    "div.prompt-box-content flow-base-prompt-box",
    "div.prompt-box-content .base-prompt-box",
    "flow-base-prompt-box",
]
MAIN_PROMPT_EDITOR_SELECTORS = [
    'div.prompt-box-content flow-base-prompt-box flow-rich-text-editor.prompt-input div.ProseMirror[role="textbox"]',
    'div.prompt-box-content div.ProseMirror[role="textbox"]',
    'flow-base-prompt-box flow-rich-text-editor.prompt-input div.ProseMirror[role="textbox"]',
]
ADD_MENU_TRIGGER_SELECTORS = [
    'div.prompt-box-content flow-base-prompt-box button.add-menu-trigger[aria-label="Thêm thành phần vào ô nhập câu lệnh"]',
    "div.prompt-box-content flow-base-prompt-box button.add-menu-trigger",
    "div.prompt-box-content button.add-menu-trigger",
    'button.add-menu-trigger[aria-label="Thêm thành phần vào ô nhập câu lệnh"]',
    "flow-agent-panel button.add-menu-trigger",
]
SETTINGS_TRIGGER_SELECTORS = [
    'div.prompt-box-content flow-base-prompt-box button.settings-trigger-button[aria-label="Điều kiện kích hoạt cài đặt"]',
    "div.prompt-box-content flow-base-prompt-box button.settings-trigger-button",
    "div.prompt-box-content button.settings-trigger-button",
    'button.settings-trigger-button[aria-label="Điều kiện kích hoạt cài đặt"]',
    "button.settings-trigger-button",
]
SETTINGS_OVERLAY_SELECTORS = [
    "div.cdk-overlay-pane flow-prompt-box-settings.settings-content-overlay",
    "div.cdk-overlay-pane flow-prompt-box-settings",
    "flow-prompt-box-settings",
]
AGENT_MODE_SWITCH_SELECTORS = [
    'div.prompt-box-content flow-agent-mode-switch button[aria-label="Tác nhân Flow"]',
    'div.prompt-box-content flow-agent-mode-switch button.switch',
    'flow-agent-mode-switch button[aria-label="Tác nhân Flow"]',
    'flow-agent-mode-switch button[aria-label="Flow Agent"]',
    "flow-agent-mode-switch button.switch",
]
MAIN_PROMPT_BOX_SEL = ", ".join(MAIN_PROMPT_BOX_SELECTORS)
MAIN_PROMPT_EDITOR_SEL = ", ".join(MAIN_PROMPT_EDITOR_SELECTORS)
ADD_MENU_TRIGGER_SEL = ", ".join(ADD_MENU_TRIGGER_SELECTORS)
SETTINGS_TRIGGER_SEL = ", ".join(SETTINGS_TRIGGER_SELECTORS)
SETTINGS_OVERLAY_SEL = ", ".join(SETTINGS_OVERLAY_SELECTORS)
ASSET_LIST_SEL = "flow-add-menu-asset-list"
ASSET_VIEWPORT_SEL = "flow-add-menu-asset-list cdk-virtual-scroll-viewport.asset-list-viewport, cdk-virtual-scroll-viewport.asset-list-viewport"
ASSET_ITEM_SEL = 'flow-add-menu-asset-list button.asset-item[role="option"]'

_ASSET_SCAN_JS = r"""
(targetName, prevSrcs, allowExisting, allowEmptySrc, itemSel, markAttr) => {
    const isVis = (el) => {
        if (!el) return false;
        const st = window.getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    };
    if (markAttr) {
        document.querySelectorAll('[' + markAttr + ']').forEach(n => n.removeAttribute(markAttr));
    }
    const targetLow = (targetName || '').trim().toLowerCase();
    const dotIdx = targetLow.lastIndexOf('.');
    const stemLow = dotIdx > 0 ? targetLow.slice(0, dotIdx) : targetLow;
    const ext = dotIdx > 0 ? targetLow.slice(dotIdx) : '';
    const wantImage = ['.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.avif'].includes(ext);
    const prevSet = new Set(Array.isArray(prevSrcs) ? prevSrcs : []);
    const sel = (itemSel && itemSel.trim()) ? itemSel.trim() : 'flow-add-menu-asset-list button.asset-item[role="option"]';
    let nodes = [];
    try { nodes = [...document.querySelectorAll(sel)].filter(isVis); } catch {}
    const matches = [];
    for (let i = 0; i < nodes.length; i++) {
        const btn = nodes[i];
        const titleEl = btn.querySelector('.asset-title');
        const title = (titleEl ? (titleEl.innerText || titleEl.textContent || '') : (btn.innerText || '')).replace(/\s+/g, ' ').trim();
        const tLow = title.toLowerCase();
        if (!tLow) continue;
        const subEl = btn.querySelector('.type-subtitle');
        const sub = (subEl ? (subEl.innerText || subEl.textContent || '') : '').replace(/\s+/g, ' ').trim().toLowerCase();
        if (wantImage && sub.includes('video')) continue;
        let score = 0;
        if (tLow === targetLow || (stemLow.length >= 3 && tLow === stemLow)) {
            score = 3;
        } else if (tLow.endsWith('…') || tLow.endsWith('...')) {
            const prefix = tLow.replace(/(…|\.\.\.)+$/, '').trim();
            if (prefix.length >= 6 && targetLow.startsWith(prefix)) score = 2;
        } else if (tLow.includes(targetLow) || (tLow.length >= 8 && targetLow.startsWith(tLow))) {
            score = 1;
        }
        if (score === 0) continue;
        const busy = Boolean(
            btn.getAttribute('aria-busy') === 'true' ||
            btn.disabled ||
            btn.querySelector('mat-spinner, mat-progress-spinner, .mat-mdc-progress-spinner, [role="progressbar"]')
        );
        const img = btn.querySelector('img.asset-thumbnail-image, img');
        const src = img ? (img.currentSrc || img.getAttribute('src') || '') : '';
        const isNew = Boolean(src) ? !prevSet.has(src) : true;
        matches.push({ btn, title, src, score, busy, isNew, idx: i });
    }
    const allSrcs = matches.map(m => m.src).filter(Boolean);
    const ready = matches.filter(m => !m.busy && (allowEmptySrc || Boolean(m.src)));
    const newReady = ready.filter(m => m.isNew);
    const pool = newReady.length ? newReady : (allowExisting ? ready : []);
    pool.sort((a, b) => (b.score - a.score) || (a.idx - b.idx));
    const best = pool.length ? pool[0] : null;
    if (best && markAttr) {
        best.btn.setAttribute(markAttr, '1');
    }
    return {
        found: Boolean(best),
        el: best ? best.btn : null,
        title: best ? best.title : '',
        src: best ? best.src : '',
        isNew: best ? best.isNew : false,
        matchCount: matches.length,
        busyCount: matches.filter(m => m.busy).length,
        allSrcs,
    };
}
"""

_GEN_ASSET_SCAN_JS = r"""
(targetSrc, targetLabel, prevIds, uploadedNames, allowFallback, itemSel, markAttr) => {
    const normUrl = (u) => {
        const s = String(u || '').trim();
        return s && s.includes('/asb/') ? s.replace(/=[a-z0-9,_-]+$/i, '') : s;
    };
    const isVis = (el) => {
        if (!el) return false;
        const st = window.getComputedStyle(el);
        if (!st || st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    };
    if (markAttr) {
        document.querySelectorAll('[' + markAttr + ']').forEach(n => n.removeAttribute(markAttr));
    }
    const wantSrc = String(targetSrc || '').trim();
    const wantNorm = normUrl(wantSrc);
    const wantLabel = String(targetLabel || '').replace(/\s+/g, ' ').trim().toLowerCase();
    const prevSet = new Set((Array.isArray(prevIds) ? prevIds : []).flatMap(v => {
        const s = String(v || '').trim();
        return s ? [s, normUrl(s)] : [];
    }));
    const upSet = new Set((Array.isArray(uploadedNames) ? uploadedNames : []).flatMap(v => {
        const s = String(v || '').replace(/\s+/g, ' ').trim().toLowerCase();
        if (!s) return [];
        const dot = s.lastIndexOf('.');
        return dot > 2 ? [s, s.slice(0, dot)] : [s];
    }));
    const sel = (itemSel && itemSel.trim()) ? itemSel.trim() : 'flow-add-menu-asset-list button.asset-item[role="option"]';
    let nodes = [];
    try { nodes = [...document.querySelectorAll(sel)].filter(isVis); } catch {}
    const cands = [];
    let busyCount = 0;
    for (let i = 0; i < nodes.length; i++) {
        const btn = nodes[i];
        const subEl = btn.querySelector('.type-subtitle');
        const sub = (subEl ? (subEl.innerText || subEl.textContent || '') : '').replace(/\s+/g, ' ').trim().toLowerCase();
        if (sub.includes('video')) continue;
        const titleEl = btn.querySelector('.asset-title');
        const title = (titleEl ? (titleEl.innerText || titleEl.textContent || '') : (btn.innerText || '')).replace(/\s+/g, ' ').trim();
        const tLow = title.toLowerCase();
        const busy = Boolean(
            btn.getAttribute('aria-busy') === 'true' ||
            btn.disabled ||
            btn.querySelector('mat-spinner, mat-progress-spinner, .mat-mdc-progress-spinner, [role="progressbar"]')
        );
        if (busy) {
            busyCount++;
            continue;
        }
        const img = btn.querySelector('img.asset-thumbnail-image, img');
        const src = img ? String(img.currentSrc || img.getAttribute('src') || '').trim() : '';
        const nSrc = normUrl(src);
        const isPrev = Boolean((src && prevSet.has(src)) || (nSrc && prevSet.has(nSrc)));
        const isUploaded = Boolean(tLow && upSet.has(tLow));
        let score = 0;
        let matchBy = '';
        if ((wantNorm && nSrc && nSrc === wantNorm) || (wantSrc && src && src === wantSrc)) {
            score = 100;
            matchBy = 'src';
        } else if (wantLabel && tLow && !isPrev && !isUploaded) {
            if (tLow === wantLabel) {
                score = 60;
                matchBy = 'label_exact';
            } else if (tLow.endsWith('…') || tLow.endsWith('...')) {
                const pref = tLow.replace(/(…|\.\.\.)+$/, '').trim();
                if (pref.length >= 6 && wantLabel.startsWith(pref)) {
                    score = 50;
                    matchBy = 'label_prefix';
                }
            } else if (wantLabel.length >= 8 && (tLow.includes(wantLabel) || wantLabel.includes(tLow))) {
                score = 40;
                matchBy = 'label_part';
            }
        }
        if (score === 0 && allowFallback && !isPrev && !isUploaded && Boolean(src)) {
            score = tLow.startsWith('flowgen_') ? 10 : 20;
            matchBy = 'newest';
        }
        if (score > 0) {
            cands.push({ btn, title, src, score, matchBy, idx: i });
        }
    }
    cands.sort((a, b) => (b.score - a.score) || (a.idx - b.idx));
    const best = cands.length ? cands[0] : null;
    if (best && markAttr) {
        best.btn.setAttribute(markAttr, '1');
    }
    return {
        found: Boolean(best),
        el: best ? best.btn : null,
        title: best ? best.title : '',
        src: best ? best.src : '',
        matchBy: best ? best.matchBy : '',
        busyCount,
        total: nodes.length,
    };
}
"""

_ATTACH_STATE_JS = r"""
() => {
    const isVis = (el) => {
        if (!el) return false;
        const st = window.getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    };
    const menuEl = document.querySelector('flow-add-menu-asset-list');
    const menuOpen = isVis(menuEl);
    const selectedCount = document.querySelectorAll('flow-add-menu-asset-list button.asset-item[aria-selected="true"]').length;
    const promptBox = (
        document.querySelector('div.prompt-box-content flow-base-prompt-box') ||
        document.querySelector('div.prompt-box-content .base-prompt-box') ||
        document.querySelector('flow-base-prompt-box') ||
        document.querySelector('flow-agent-panel .agent-panel-prompt-box')
    );
    const promptAttachCount = promptBox ? promptBox.querySelectorAll(
        'img, [class*="chip"], [class*="attachment"], [class*="thumbnail"], [class*="asset"], [class*="media"], [class*="voice"], .leading-items > *'
    ).length : 0;
    const promptText = promptBox ? String(promptBox.innerText || promptBox.textContent || '') : '';
    const genBtn = (
        (promptBox && promptBox.querySelector('button.generate-icon-button')) ||
        document.querySelector('div.prompt-box-content button.generate-icon-button') ||
        document.querySelector('flow-agent-panel button.generate-icon-button')
    );
    const genDisabled = genBtn ? Boolean(
        genBtn.disabled || genBtn.getAttribute('disabled') !== null || genBtn.classList.contains('mat-mdc-button-disabled')
    ) : null;
    return { menuOpen, selectedCount, promptAttachCount, promptText, genDisabled };
}
"""

_SIDE_NAV_TAB_JS = r"""
(targetMode, markAttr) => {
    const clean = (s) => String(s || '').replace(/\s+/g, ' ').trim();
    const isVis = (el) => {
        if (!el) return false;
        const st = window.getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    };
    if (markAttr) {
        document.querySelectorAll(`[${markAttr}]`).forEach(n => n.removeAttribute(markAttr));
    }
    const tabs = Array.from(document.querySelectorAll('flow-add-menu-side-nav mat-list-item[role="tab"], flow-add-menu-side-nav [role="tab"]'))
        .filter(isVis);
    if (!tabs.length) return { found: false, alreadyActive: false, label: '', voiceActive: false, el: null };

    const isVoiceTab = (t) => {
        const icon = clean(t.querySelector('mat-icon')?.textContent).toLowerCase();
        const title = clean(t.querySelector('.side-nav-list-item-title')?.textContent || t.innerText).toLowerCase();
        return icon === 'voice_selection' || title === 'giọng nói' || title === 'voice' || title === 'voices';
    };
    const isAllTab = (t) => {
        const icon = clean(t.querySelector('mat-icon')?.textContent).toLowerCase();
        const title = clean(t.querySelector('.side-nav-list-item-title')?.textContent || t.innerText).toLowerCase();
        return icon === 'dashboard' || title === 'tất cả' || title === 'all';
    };
    const isSelected = (t) => (
        String(t.getAttribute('aria-selected') || '').toLowerCase() === 'true'
        || t.classList.contains('side-nav-list-item-active')
    );

    const voiceTab = tabs.find(isVoiceTab) || null;
    const voiceActive = Boolean(voiceTab && isSelected(voiceTab));
    const wanted = targetMode === 'voice' ? voiceTab : (tabs.find(isAllTab) || null);
    if (!wanted) return { found: false, alreadyActive: false, label: '', voiceActive, el: null };
    if (markAttr) wanted.setAttribute(markAttr, '1');
    const lbl = clean(wanted.querySelector('.side-nav-list-item-title')?.textContent || wanted.innerText);
    return { found: true, alreadyActive: isSelected(wanted), label: lbl, voiceActive, el: wanted };
}
"""

_VOICE_SCAN_JS = r"""
(targetVoice, markAttr) => {
    const clean = (s) => String(s || '').replace(/\s+/g, ' ').trim();
    const isVis = (el) => {
        if (!el) return false;
        const st = window.getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    };
    if (markAttr) {
        document.querySelectorAll(`[${markAttr}]`).forEach(n => n.removeAttribute(markAttr));
    }
    const want = clean(targetVoice).toLowerCase();
    const btns = Array.from(document.querySelectorAll('flow-add-menu-asset-list button.asset-item[role="option"]')).filter(isVis);
    let voiceCount = 0;
    let exactMatch = null;
    let looseMatch = null;
    for (const btn of btns) {
        const isVoiceItem = Boolean(
            btn.querySelector('.asset-thumbnail-voice, mat-icon.voice-icon')
            || clean(btn.querySelector('mat-icon')?.textContent).toLowerCase() === 'voice_selection'
        );
        if (isVoiceItem) voiceCount += 1;
        const title = clean(btn.querySelector('.asset-title')?.textContent || '');
        const desc = clean(btn.querySelector('.asset-description')?.textContent || '');
        const tl = title.toLowerCase();
        if (!tl) continue;
        if (tl === want) {
            exactMatch = { btn, title, desc };
            break;
        }
        if (!looseMatch && (tl.startsWith(want) || tl.includes(want))) {
            looseMatch = { btn, title, desc };
        }
    }
    const hit = exactMatch || looseMatch;
    if (hit && markAttr) hit.btn.setAttribute(markAttr, '1');
    return {
        found: Boolean(hit),
        title: hit ? hit.title : '',
        description: hit ? hit.desc : '',
        isVoiceList: voiceCount > 0,
        itemCount: btns.length,
        el: hit ? hit.btn : null,
    };
}
"""

RESULT_GRID_VIEWPORT_SEL = "div.content-container cdk-virtual-scroll-viewport.tiles-container, cdk-virtual-scroll-viewport.tiles-container"
RESULT_IMAGE_TILE_SEL = "div.content-container flow-grid-tile-container"
RESULT_IMG_DL_BTN_SEL = 'flow-image-hotbar button.download-button[aria-label="Tải xuống"], flow-image-hotbar button.download-button, button.download-button[aria-label="Tải xuống"]'
RESULT_VID_HOVER_SEL = 'flow-video-tile > div.container.fluid, flow-video-tile div.container.fluid, div.container.fluid, flow-video-tile'
RESULT_VID_DL_BTN_SEL = 'flow-video-hotbar button.download-button[aria-label="Tải xuống"], flow-video-hotbar button.download-button, button.download-button[aria-label="Tải xuống"]'
RESULT_BATCH_DL_BTN_SEL = 'flow-batch-info .batch-toolbar button[aria-label="Tải xuống"]'
DETAIL_VID_DL_BTN_SEL = (
    'button[aria-label="Tải nội dung nghe nhìn xuống"], '
    'button[aria-label="Tải xuống nội dung nghe nhìn"], '
    'button[aria-label="Download media"]'
)
DETAIL_BACK_BTN_SEL = (
    'nav.nav-header button.back-button, '
    'button[aria-label="Nút quay lại để quay về trang trước"], '
    'nav[aria-label="Page navigation"] button.back-button, '
    'button.back-button[aria-label*="quay lại"], '
    'button.back-button[aria-label*="Back"]'
)
MENU_ITEM_SEL = (
    'div.cdk-overlay-container .mat-mdc-menu-panel button[role="menuitem"], '
    'div.cdk-overlay-container [role="menu"] [role="menuitem"], '
    '.mat-mdc-menu-panel.flow-menu-panel button[role="menuitem"]'
)

_COLLECT_GRID_MEDIA_IDS_JS = r"""
(mediaKind) => {
    const normUrl = (u) => {
        const s = String(u || '').trim();
        return s && s.includes('/asb/') ? s.replace(/=[a-z0-9,_-]+$/i, '') : s;
    };
    const kind = String(mediaKind || 'all').trim().toLowerCase();
    const ids = new Set();
    const add = (val) => {
        const s = String(val || '').trim();
        if (!s) return;
        ids.add(s);
        const n = normUrl(s);
        if (n) ids.add(n);
    };
    const sel = kind === 'video'
        ? (
            'flow-video-tile, flow-video-tile [data-media-id], ' +
            'flow-video-tile img, flow-video-tile video, flow-video-tile video source'
        )
        : (
            'div.content-container flow-image-tile img, ' +
            'div.content-container flow-video-tile img, ' +
            'div.content-container flow-video-tile video, ' +
            'div.content-container [data-media-id], ' +
            'div.tile-row flow-image-tile img, ' +
            'div.tile-row flow-video-tile img, ' +
            'div.tile-row flow-video-tile video, ' +
            'div.tile-row [data-media-id]'
        );
    document.querySelectorAll(sel).forEach(el => {
        add(el.getAttribute('data-media-id'));
        add(el.currentSrc || el.getAttribute('src'));
        add(el.getAttribute('poster'));
    });
    return [...ids];
}
"""

_PICK_VIDEO_MENU_ITEM_JS = r"""
(sel) => {
    const fold = (s) => String(s || '')
        .normalize('NFC')
        .replace(/\s+/g, ' ')
        .trim()
        .toLowerCase();
    const ascii = (s) => fold(s)
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .replace(/đ/g, 'd');
    const items = [...document.querySelectorAll(sel)].filter(e => {
        if (!e || e.disabled) return false;
        if (e.getAttribute('aria-disabled') === 'true') return false;
        if (e.classList && e.classList.contains('mat-mdc-menu-item-disabled')) return false;
        const st = window.getComputedStyle(e);
        const r = e.getBoundingClientRect();
        return Boolean(
            st &&
            st.display !== 'none' &&
            st.visibility !== 'hidden' &&
            parseFloat(st.opacity || '1') > 0.05 &&
            r &&
            r.width > 0 &&
            r.height > 0
        );
    });
    if (!items.length) return null;
    const score = (e) => {
        const lblEl = e.querySelector('.label');
        const capEl = e.querySelector('.caption');
        const raw = (lblEl || capEl)
            ? `${(lblEl && (lblEl.innerText || lblEl.textContent)) || ''} ${(capEl && (capEl.innerText || capEl.textContent)) || ''}`
            : (e.innerText || e.textContent || '');
        const a = ascii(raw);
        if (a.includes('gif')) return -100;
        const has720 = /\b720p\b/.test(a);
        const has360 = /\b360p\b/.test(a);
        const has1080 = /\b1080p\b/.test(a);
        const hasOrig = a.includes('kich thuoc goc') || /\bgoc\b/.test(a) || a.includes('original');
        const hasUpscaled = a.includes('da tang do phan giai') || a.includes('upscal');
        if (has720 && hasOrig) return 120;
        if (has720 && !hasUpscaled) return 100;
        if (has720) return 90;
        if (hasOrig) return 80;
        if (a.includes('mp4')) return 70;
        if (has1080) return 55;
        if (has360) return 45;
        if (a.includes('video')) return 35;
        return 10;
    };
    const viable = items.filter(e => score(e) >= 0);
    if (!viable.length) return null;
    viable.sort((a, b) => score(b) - score(a));
    return viable[0];
}
"""

_FIND_DETAIL_VID_DL_BTN_JS = r"""
(sel) => {
    const isVis = (el) => {
        if (!el || el.nodeType !== 1 || el.disabled) return false;
        const r = el.getBoundingClientRect();
        if (!r || r.width <= 0 || r.height <= 0) return false;
        const st = window.getComputedStyle(el);
        return Boolean(st && st.display !== 'none' && st.visibility !== 'hidden' && parseFloat(st.opacity || '1') > 0.05);
    };
    const inGrid = (el) => Boolean(el && el.closest && el.closest('flow-video-tile, flow-image-tile, flow-grid-tile-container, flow-batch-info'));
    if (sel) {
        const direct = [...document.querySelectorAll(sel)].filter(el => isVis(el) && !inGrid(el));
        if (direct.length) {
            direct.sort((a, b) => (a.getBoundingClientRect().top - b.getBoundingClientRect().top) || (b.getBoundingClientRect().right - a.getBoundingClientRect().right));
            return direct[0];
        }
    }
    const cands = [...document.querySelectorAll('button[aria-haspopup="menu"], button.mat-mdc-menu-trigger, button[flow-icon-button]')].filter(el => {
        if (!isVis(el) || inGrid(el)) return false;
        if (el.closest && el.closest('flow-chat-view, flow-agent-panel')) return false;
        const icons = [...el.querySelectorAll('mat-icon')].map(ic => String(ic.textContent || '').trim().toLowerCase());
        return icons.includes('download');
    });
    if (!cands.length) return null;
    cands.sort((a, b) => (a.getBoundingClientRect().top - b.getBoundingClientRect().top) || (b.getBoundingClientRect().right - a.getBoundingClientRect().right));
    return cands[0];
}
"""

_READ_DETAIL_VIDEO_URLS_JS = r"""
() => {
    const vids = [...document.querySelectorAll('video')].map(v => {
        const r = v.getBoundingClientRect();
        const s = v.querySelector('source[src]');
        const src = String(v.currentSrc || v.src || (s && s.src) || '').trim();
        const outsideGrid = !(v.closest && v.closest('flow-grid-tile-container, flow-video-tile'));
        const area = (r && r.width > 0 && r.height > 0) ? (r.width * r.height) : 0;
        return { src, outsideGrid, area };
    }).filter(x => x.src);
    vids.sort((a, b) => (Number(b.outsideGrid) - Number(a.outsideGrid)) || (b.area - a.area));
    const seen = new Set();
    const out = [];
    for (const v of vids) {
        if (!seen.has(v.src)) {
            seen.add(v.src);
            out.push(v.src);
        }
    }
    return out;
}
"""

_READ_FLOW_SNACKBAR_JS = r"""
() => {
    const isVis = (el) => {
        if (!el || el.nodeType !== 1) return false;
        const r = el.getBoundingClientRect();
        if (!r || r.width <= 0 || r.height <= 0) return false;
        let cur = el;
        while (cur && cur.nodeType === 1) {
            const st = window.getComputedStyle(cur);
            if (!st || st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') <= 0.05) {
                return false;
            }
            if (cur.classList && (cur.classList.contains('cdk-overlay-container') || cur.classList.contains('cdk-global-overlay-wrapper'))) {
                break;
            }
            cur = cur.parentElement;
        }
        return true;
    };
    const roots = [];
    const seenRoots = new Set();
    const addRoot = (el) => {
        if (!el || seenRoots.has(el)) return;
        seenRoots.add(el);
        roots.push(el);
    };
    document.querySelectorAll('flow-snackbar').forEach(addRoot);
    document.querySelectorAll('mat-snack-bar-container, .mat-mdc-snack-bar-container, [id^="mat-snack-bar-container-live-"]').forEach(el => {
        if (!el.querySelector('flow-snackbar')) {
            addRoot(el);
        }
    });
    const out = [];
    const seenKeys = new Set();
    for (const root of roots) {
        if (!isVis(root)) continue;
        const liveEl = (root.closest && root.closest('[id^="mat-snack-bar-container-live-"]')) || root;
        const liveId = String((liveEl && liveEl.id) || '').trim();
        const labelEl = root.querySelector('[matsnackbarlabel], .mdc-snackbar__label, .label') || root;
        const icons = [...labelEl.querySelectorAll('mat-icon')]
            .map(ic => String(ic.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase())
            .filter(Boolean);
        let text = '';
        try {
            const clone = labelEl.cloneNode(true);
            clone.querySelectorAll('mat-icon, button, [matsnackbaractions], .mat-mdc-snack-bar-actions').forEach(n => n.remove());
            text = String(clone.textContent || '').replace(/\s+/g, ' ').trim();
        } catch {
            text = String(labelEl.textContent || '').replace(/\s+/g, ' ').trim();
        }
        const hasSpinner = Boolean(
            root.querySelector('mat-spinner, mat-progress-spinner, [role="progressbar"], .spinner, .loading')
        ) || icons.some(ic => ['progress_activity', 'hourglass_empty', 'hourglass_top', 'sync', 'downloading'].includes(ic));
        if (!text && !icons.length && !hasSpinner) continue;
        const dedupeKey = liveId + '|' + text.toLowerCase();
        if (seenKeys.has(dedupeKey)) continue;
        seenKeys.add(dedupeKey);
        out.push({ id: liveId, text, icons, hasSpinner });
    }
    return out;
}
"""

_RESULT_VIDEO_SCAN_JS = r"""
(prevIds, tileSel, markAttr, pinnedKey = '', strict = false) => {
    const normUrl = (u) => {
        const s = String(u || '').trim();
        return s && s.includes('/asb/') ? s.replace(/=[a-z0-9,_-]+$/i, '') : s;
    };
    const isVis = (el) => {
        if (!el) return false;
        const st = window.getComputedStyle(el);
        if (!st || st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    };
    if (markAttr) {
        document.querySelectorAll('[' + markAttr + ']').forEach(n => n.removeAttribute(markAttr));
    }
    const prevSet = new Set((Array.isArray(prevIds) ? prevIds : []).flatMap(v => {
        const s = String(v || '').trim();
        return s ? [s, normUrl(s)] : [];
    }));
    const batches = [...document.querySelectorAll('div.content-container div.virtual-scroll-container > div.batch-container')];
    const tileRows = batches.length ? [] : [...document.querySelectorAll('div.content-container div.tile-row.virtual-item-container, div.tile-row.virtual-item-container')];
    const sel = (tileSel && tileSel.trim()) ? tileSel.trim() : 'div.content-container flow-grid-tile-container';
    let rawNodes = [];
    try { rawNodes = [...document.querySelectorAll(sel)]; } catch {}
    const seenVidTiles = new Set();
    const vidPairs = [];
    for (const n of rawNodes) {
        const vt = n.matches('flow-video-tile') ? n : n.querySelector('flow-video-tile');
        if (vt && !seenVidTiles.has(vt)) {
            seenVidTiles.add(vt);
            vidPairs.push({ tile: vt.closest('flow-grid-tile-container') || n, vidTile: vt });
        }
    }
    // Fallback: scan flow-video-tile directly in case tile is outside div.content-container
    for (const vt of [...document.querySelectorAll('flow-video-tile')]) {
        if (!seenVidTiles.has(vt)) {
            seenVidTiles.add(vt);
            vidPairs.push({ tile: vt.closest('flow-grid-tile-container') || vt, vidTile: vt });
        }
    }
    const pickRect = (el) => {
        if (!el || !el.getBoundingClientRect) return null;
        const r = el.getBoundingClientRect();
        return (r.width > 0 && r.height > 0) ? r : null;
    };
    const skip = { oldRow: 0, uploaded: 0, busy: 0, thumb: 0, small: 0, noKey: 0, prev: 0, err: 0 };
    const cands = [];
    let wakeTarget = null;
    let wakeHoverEl = null;
    for (let i = 0; i < vidPairs.length; i++) {
        const { tile, vidTile } = vidPairs[i];
        if (vidTile.querySelector('flow-error-tile')) { skip.err++; continue; }
        const batch = tile.closest('.batch-container');
        const batchIdx = batch && batches.length ? batches.indexOf(batch) : -1;
        if (batches.length && batchIdx >= 8) { skip.oldRow++; continue; }
        const row = !batch ? tile.closest('.tile-row') : null;
        const rowIdx = row && tileRows.length ? tileRows.indexOf(row) : -1;
        if (tileRows.length && rowIdx >= 8) { skip.oldRow++; continue; }
        const meta = (batch?.querySelector('flow-batch-info .metadata')?.innerText || batch?.querySelector('flow-batch-info .metadata')?.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
        if (meta.includes('video đã tải lên') || meta.includes('uploaded video') || meta.includes('uploaded media')) {
            skip.uploaded++;
            continue;
        }
        const vid = vidTile.querySelector('video');
        const vidAria = (vid?.getAttribute('aria-label') || '').trim().toLowerCase();
        const isGeneratedAria = vidAria.includes('video được tạo') || vidAria.includes('generated video');
        const vHotbar = vidTile.querySelector('flow-video-hotbar');
        const hasReuseBtn = Boolean(
            vidTile.querySelector('button.reuse-button, button[aria-label="Sử dụng lại câu lệnh"], button[aria-label="Reuse prompt"]') ||
            [...vidTile.querySelectorAll('flow-video-hotbar mat-icon')].some(ic => (ic.textContent || '').trim().toLowerCase() === 'redo')
        );
        if (!batch && vHotbar && vHotbar.querySelector('button.download-button') && !hasReuseBtn && !isGeneratedAria) {
            skip.uploaded++;
            continue;
        }
        // Only treat visible spinners or aria-busy as busy (ignore playback scrubber div.progress-bar & hidden recycled spinners)
        const spinners = [...tile.querySelectorAll('mat-spinner, mat-progress-spinner, .mat-mdc-progress-spinner, [role="progressbar"]')];
        const hasVisSpinner = spinners.some(sp => !sp.classList.contains('fluid-progress-bar') && isVis(sp));
        const busy = Boolean(
            tile.getAttribute('aria-busy') === 'true' ||
            vidTile.getAttribute('aria-busy') === 'true' ||
            hasVisSpinner
        );
        if (busy) { skip.busy++; continue; }

        let hoverEl = null;
        try { hoverEl = vidTile.querySelector(':scope > div.container.fluid'); } catch {}
        if (!hoverEl) hoverEl = vidTile.querySelector('div.container.fluid') || vidTile;
        const dlBtnSel = 'flow-video-hotbar button.download-button[aria-label="Tải xuống"], flow-video-hotbar button.download-button, button.download-button[aria-label="Tải xuống"]';
        const dlBtn = (hoverEl && hoverEl.querySelector(dlBtnSel)) || vidTile.querySelector(dlBtnSel);
        const dlBtnReady = Boolean(dlBtn && !dlBtn.disabled && dlBtn.getAttribute('disabled') === null);
        const thumb = vidTile.querySelector('img.thumbnail, img.fluid-media, img');
        const outerBox = tile.querySelector('div.container');
        const boxEl = (pickRect(hoverEl) && hoverEl)
            || (pickRect(vid) && vid)
            || (pickRect(outerBox) && outerBox)
            || (pickRect(thumb) && thumb)
            || (pickRect(vidTile) && vidTile)
            || tile;
        const sourceEl = vid ? vid.querySelector('source[src]') : null;
        const mediaId = (
            vidTile.getAttribute('data-media-id') ||
            (thumb && thumb.getAttribute('data-media-id')) ||
            (vid && vid.getAttribute('data-media-id')) ||
            ''
        ).trim();
        const posterSrc = vid ? (vid.getAttribute('poster') || '').trim() : '';
        const thumbSrc = ((thumb ? (thumb.currentSrc || thumb.getAttribute('src') || '') : '') || posterSrc).trim();
        const vidSrc = (vid ? (vid.currentSrc || vid.getAttribute('src') || (sourceEl && sourceEl.getAttribute('src')) || '') : '').trim();

        // If tile is still rendering (e.g. shows "42%" text without video src or download button), treat as busy
        const rawTxt = (vidTile.innerText || '').trim();
        if (!vidSrc && !dlBtnReady && /(^|\s)\d{1,3}%(\s|$)/.test(rawTxt)) {
            skip.busy++;
            continue;
        }
        if (thumb && (!thumb.complete || (thumb.naturalWidth || 0) < 40 || thumbSrc.startsWith('data:'))) {
            if (!vidSrc && !dlBtnReady) { skip.thumb++; continue; }
        }
        if (!thumb && vid && !dlBtnReady) {
            const vr = vid.getBoundingClientRect ? vid.getBoundingClientRect() : { width: 100, height: 100 };
            if (vr.width < 16 || vr.height < 16) { skip.small++; continue; }
        }
        const normThumb = normUrl(thumbSrc);
        const normVid = normUrl(vidSrc);
        const key = mediaId || normVid || normThumb;
        if (!key) {
            // Lazy-mounted tile (no <video> or <img> yet until hovered)
            if (dlBtnReady || isVis(boxEl)) {
                if (!wakeTarget) {
                    wakeTarget = tile;
                    wakeHoverEl = hoverEl || tile;
                }
            }
            skip.noKey++;
            continue;
        }
        // If vidSrc is present and NOT in prevSet, treat as NEW even if thumbSrc matches an earlier input image
        const vidIsKnown = Boolean(vidSrc) && (prevSet.has(vidSrc) || prevSet.has(normVid));
        const mediaIsKnown = Boolean(mediaId) && prevSet.has(mediaId);
        const thumbIsKnown = Boolean(thumbSrc) && (prevSet.has(thumbSrc) || prevSet.has(normThumb));
        if (pinnedKey && ![mediaId, normVid, normThumb].includes(pinnedKey)) continue;
        if (vidIsKnown || (strict && mediaIsKnown) || (!vidSrc && (mediaIsKnown || thumbIsKnown || prevSet.has(key)))) {
            skip.prev++;
            continue;
        }
        const rect = pickRect(boxEl) || { top: 9999, left: 9999 };
        const topBucket = Math.round((rect.top || 0) / 8) * 8;
        const singleInBatch = batch ? batch.querySelectorAll('flow-grid-tile-container').length === 1 : false;
        const batchDlBtn = singleInBatch ? batch.querySelector('flow-batch-info .batch-toolbar button[aria-label="Tải xuống"]') : null;
        const label = (tile.getAttribute('aria-label') || tile.querySelector('.footer-title')?.innerText || '').trim();
        cands.push({
            tile, vidTile, hoverEl, dlBtn: dlBtnReady ? dlBtn : null, batchDlBtn, mediaId, thumbSrc, vidSrc, key, label, meta,
            topBucket, left: rect.left || 0, idx: i,
        });
    }
    cands.sort((a, b) => (a.topBucket - b.topBucket) || (a.left - b.left) || (a.idx - b.idx));
    const best = cands.length ? cands[0] : null;
    if (best && markAttr) {
        best.tile.setAttribute(markAttr, '1');
    } else if (!best && wakeTarget && markAttr) {
        wakeTarget.setAttribute(markAttr, 'wake');
    }
    return {
        found: Boolean(best),
        hasWake: Boolean(!best && wakeTarget),
        wakeTile: !best ? wakeTarget : null,
        wakeHoverEl: !best ? wakeHoverEl : null,
        tile: best ? best.tile : null,
        vidTile: best ? best.vidTile : null,
        hoverEl: best ? best.hoverEl : null,
        dlBtn: best ? best.dlBtn : null,
        batchDlBtn: best ? best.batchDlBtn : null,
        key: best ? best.key : '',
        thumbSrc: best ? best.thumbSrc : '',
        vidSrc: best ? best.vidSrc : '',
        label: best ? best.label : '',
        meta: best ? best.meta : '',
        hasBatchDl: Boolean(best && best.batchDlBtn),
        diag: { tiles: rawNodes.length, vidTiles: vidPairs.length, skip },
    };
}
"""

_RESULT_IMAGE_SCAN_JS = r"""
(prevIds, uploadedNames, tileSel, markAttr) => {
    const normUrl = (u) => {
        const s = String(u || '').trim();
        return s && s.includes('/asb/') ? s.replace(/=[a-z0-9,_-]+$/i, '') : s;
    };
    if (markAttr) {
        document.querySelectorAll('[' + markAttr + ']').forEach(n => n.removeAttribute(markAttr));
    }
    const prevSet = new Set((Array.isArray(prevIds) ? prevIds : []).flatMap(v => {
        const s = String(v || '').trim();
        return s ? [s, normUrl(s)] : [];
    }));
    const upSet = new Set((Array.isArray(uploadedNames) ? uploadedNames : []).map(s => String(s || '').trim().toLowerCase()).filter(Boolean));
    const batches = [...document.querySelectorAll('div.content-container div.virtual-scroll-container > div.batch-container')];
    const tileRows = batches.length ? [] : [...document.querySelectorAll('div.content-container div.tile-row.virtual-item-container, div.tile-row.virtual-item-container')];
    const sel = (tileSel && tileSel.trim()) ? tileSel.trim() : 'div.content-container flow-grid-tile-container';
    let tiles = [];
    try { tiles = [...document.querySelectorAll(sel)]; } catch {}
    if (!tiles.length && tileRows.length) {
        tiles = [...document.querySelectorAll('div.tile-row.virtual-item-container flow-grid-tile-container')];
    }
    const cands = [];
    for (let i = 0; i < tiles.length; i++) {
        const tile = tiles[i];
        const imgTile = tile.matches('flow-image-tile') ? tile : tile.querySelector('flow-image-tile');
        if (!imgTile) continue;
        const batch = tile.closest('.batch-container');
        const batchIdx = batch && batches.length ? batches.indexOf(batch) : -1;
        // Newest batches/rows are pushed to the top of .virtual-scroll-container (under "Hôm nay")
        if (batches.length && batchIdx >= 3) continue;
        const row = !batch ? tile.closest('.tile-row') : null;
        const rowIdx = row && tileRows.length ? tileRows.indexOf(row) : -1;
        if (tileRows.length && rowIdx >= 4) continue;
        const groupIdx = batches.length ? (batchIdx < 0 ? 999 : batchIdx) : (tileRows.length ? (rowIdx < 0 ? 999 : rowIdx) : 999);
        const meta = (batch?.querySelector('flow-batch-info .metadata')?.innerText || batch?.querySelector('flow-batch-info .metadata')?.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
        if (meta.includes('ảnh đã tải lên') || meta.includes('uploaded image') || meta.includes('uploaded media')) {
            continue;
        }
        // In Grid (Lưới) mode there is no flow-batch-info: uploaded image tiles omit button.reuse-button
        const hotbar = imgTile.querySelector('flow-image-hotbar');
        const hasReuseBtn = Boolean(
            imgTile.querySelector('button.reuse-button, button[aria-label="Sử dụng lại câu lệnh"], button[aria-label="Reuse prompt"]') ||
            [...imgTile.querySelectorAll('flow-image-hotbar mat-icon')].some(ic => (ic.textContent || '').trim().toLowerCase() === 'redo')
        );
        if (!batch && hotbar && hotbar.querySelector('button.download-button') && !hasReuseBtn) {
            continue;
        }
        const label = (tile.getAttribute('aria-label') || tile.querySelector('.footer-title')?.innerText || '').trim().toLowerCase();
        if (label && upSet.has(label)) continue;
        const busy = Boolean(
            tile.getAttribute('aria-busy') === 'true' ||
            imgTile.getAttribute('aria-busy') === 'true' ||
            tile.querySelector('mat-spinner, mat-progress-spinner, .mat-mdc-progress-spinner, [role="progressbar"]')
        );
        if (busy) continue;
        const img = imgTile.querySelector('img[data-media-id], img.image, img');
        if (!img) continue;
        const mediaId = (img.getAttribute('data-media-id') || '').trim();
        const src = (img.currentSrc || img.getAttribute('src') || '').trim();
        const normSrc = normUrl(src);
        const key = mediaId || normSrc;
        if (!key) continue;
        if (prevSet.has(key) || (mediaId && prevSet.has(mediaId)) || (src && (prevSet.has(src) || prevSet.has(normSrc)))) continue;
        const r = img.getBoundingClientRect();
        if (r.width < 18 || r.height < 18) continue;
        if (!img.complete || (img.naturalWidth || 0) < 64) continue;
        const dlBtn = tile.querySelector('flow-image-hotbar button.download-button[aria-label="Tải xuống"], flow-image-hotbar button.download-button, button.download-button[aria-label="Tải xuống"], button[aria-label="Tải xuống"]');
        const singleInBatch = batch ? batch.querySelectorAll('flow-grid-tile-container').length === 1 : false;
        const batchDlBtn = singleInBatch ? batch.querySelector('flow-batch-info .batch-toolbar button[aria-label="Tải xuống"]') : null;
        cands.push({ tile, imgTile, img, dlBtn, batchDlBtn, mediaId, src, label, batchIdx: groupIdx, idx: i });
    }
    cands.sort((a, b) => (a.batchIdx - b.batchIdx) || (a.idx - b.idx));
    const best = cands.length ? cands[0] : null;
    if (best && markAttr) {
        best.tile.setAttribute(markAttr, '1');
    }
    return {
        found: Boolean(best),
        tile: best ? best.tile : null,
        img: best ? best.img : null,
        dlBtn: best ? best.dlBtn : null,
        batchDlBtn: best ? best.batchDlBtn : null,
        mediaId: best ? best.mediaId : '',
        src: best ? best.src : '',
        label: best ? best.label : '',
        hasBatchDl: Boolean(best && best.batchDlBtn),
    };
}
"""


_RESULT_ERROR_SCAN_JS = r"""
(mediaKind, markTileAttr, markBtnAttr) => {
    const isVis = (el) => {
        if (!el) return false;
        const st = window.getComputedStyle(el);
        if (!st || st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    };
    const isDisabled = (el) => Boolean(
        !el || el.disabled || el.getAttribute('disabled') !== null ||
        el.getAttribute('aria-disabled') === 'true' ||
        (el.classList && el.classList.contains('mat-mdc-button-disabled'))
    );
    const hasIcon = (el, name) => Boolean(
        el && [...el.querySelectorAll('mat-icon')].some(ic => (ic.textContent || '').trim().toLowerCase() === name)
    );
    const clearAttr = (attr) => {
        if (attr) document.querySelectorAll('[' + attr + ']').forEach(n => n.removeAttribute(attr));
    };
    clearAttr(markTileAttr);
    clearAttr(markBtnAttr);

    const kind = String(mediaKind || 'image').trim().toLowerCase();
    const root = document.querySelector('div.content-container') || document;
    const batches = [...root.querySelectorAll('div.virtual-scroll-container > div.batch-container')];
    const tileRows = batches.length ? [] : [...root.querySelectorAll('div.tile-row.virtual-item-container')];
    const hasBusy = [...root.querySelectorAll(
        'mat-spinner, mat-progress-spinner, .mat-mdc-progress-spinner, [role="progressbar"], [aria-busy="true"]'
    )].some(isVis);

    const nodes = [...root.querySelectorAll('flow-error-tile')].filter(el => {
        if (isVis(el)) return true;
        return isVis(el.querySelector('.error-tile'));
    });
    const cands = [];
    for (let i = 0; i < nodes.length; i++) {
        const errEl = nodes[i];
        const inImg = Boolean(errEl.closest('flow-image-tile'));
        const inVid = Boolean(errEl.closest('flow-video-tile'));
        if (kind === 'image' && inVid && !inImg) continue;
        if (kind === 'video' && inImg && !inVid) continue;
        const batch = errEl.closest('.batch-container');
        const batchIdx = batch && batches.length ? batches.indexOf(batch) : -1;
        if (batches.length && batchIdx >= 3) continue;
        const row = !batch ? errEl.closest('.tile-row') : null;
        const rowIdx = row && tileRows.length ? tileRows.indexOf(row) : -1;
        if (tileRows.length && rowIdx >= 4) continue;
        const titleEl = errEl.querySelector('.error-title');
        const msgEl = errEl.querySelector('.error-message-text') || errEl.querySelector('.error-subtitle');
        const title = titleEl ? (titleEl.innerText || titleEl.textContent || '').replace(/\s+/g, ' ').trim() : '';
        const message = msgEl ? (msgEl.innerText || msgEl.textContent || '').replace(/\s+/g, ' ').trim() : '';
        const fullText = [title, message].filter(Boolean).join(': ').trim() ||
            (errEl.innerText || errEl.textContent || '').replace(/\s+/g, ' ').trim();
        const btns = [...errEl.querySelectorAll('.buttons-container button, button')];
        const retryBtn = btns.find(b => {
            const lbl = (b.getAttribute('aria-label') || '').trim().toLowerCase();
            return lbl === 'thử lại' || lbl === 'retry' || lbl === 'try again';
        }) || btns.find(b => hasIcon(b, 'refresh')) || null;
        const hoverTarget = errEl.querySelector('.error-tile') || errEl;
        cands.push({
            hoverTarget,
            retryBtn,
            retryDisabled: isDisabled(retryBtn),
            title,
            message,
            fullText,
            batchIdx: batchIdx < 0 ? 999 : batchIdx,
            idx: i,
        });
    }
    cands.sort((a, b) => (a.batchIdx - b.batchIdx) || (a.idx - b.idx));
    const best = cands.length ? cands[0] : null;
    if (best && markTileAttr) best.hoverTarget.setAttribute(markTileAttr, '1');
    if (best && best.retryBtn && markBtnAttr) best.retryBtn.setAttribute(markBtnAttr, '1');
    return {
        count: cands.length,
        hasBusy,
        found: Boolean(best),
        errEl: best ? best.hoverTarget : null,
        retryBtn: best ? best.retryBtn : null,
        hasRetryBtn: Boolean(best && best.retryBtn),
        retryDisabled: best ? best.retryDisabled : true,
        title: best ? best.title : '',
        message: best ? best.message : '',
        fullText: best ? best.fullText : '',
    };
}
"""


def _is_non_retryable_flow_error(message: str) -> bool:
    """Return True for unusual-activity/anti-automation, CAPTCHA, rate-limit, quota, or policy blocks."""
    low = re.sub(r"\s+", " ", str(message or "")).strip().lower()
    if not low:
        return False
    return any(pat in low for pat in _NON_RETRYABLE_ERROR_PATTERNS)


_SETTINGS_DOM_JS = r"""
(op, payload, markAttr) => {
    const isVis = (el) => {
        if (!el) return false;
        const st = window.getComputedStyle(el);
        if (!st || st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    };
    const isDisabled = (el) => Boolean(
        !el || el.disabled || el.getAttribute('disabled') !== null ||
        el.getAttribute('aria-disabled') === 'true' ||
        (el.classList && el.classList.contains('mat-mdc-button-disabled'))
    );
    const cleanTextNoIcons = (el) => {
        if (!el) return '';
        const clone = el.cloneNode(true);
        clone.querySelectorAll('mat-icon, svg, .google-symbols').forEach(n => n.remove());
        return (clone.innerText || clone.textContent || '').replace(/\s+/g, ' ').trim();
    };
    const normModel = (s) => String(s || '')
        .replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\uFE0F]/gu, '')
        .replace(/\s+/g, ' ')
        .trim()
        .toLowerCase();
    const firstVis = (selectors, root) => {
        const base = root || document;
        for (const sel of selectors) {
            try {
                const list = [...base.querySelectorAll(sel)].filter(isVis);
                if (list.length) return list[0];
            } catch {}
        }
        return null;
    };
    const mark = (el) => {
        if (markAttr) {
            document.querySelectorAll('[' + markAttr + ']').forEach(n => n.removeAttribute(markAttr));
            if (el) el.setAttribute(markAttr, '1');
        }
        return el;
    };
    const getOverlay = () => {
        const direct = firstVis([
            'div.cdk-overlay-pane flow-prompt-box-settings.settings-content-overlay',
            'div.cdk-overlay-pane flow-prompt-box-settings',
            'flow-prompt-box-settings',
        ]);
        if (direct) return direct;
        const inner = firstVis([
            'div.cdk-overlay-pane flow-prompt-box-settings .settings-content',
            'flow-prompt-box-settings .settings-content',
        ]);
        return inner ? (inner.closest('flow-prompt-box-settings') || inner) : null;
    };
    const isSubmenuOpen = () => Boolean(firstVis([
        'div.cdk-overlay-container .aspect-ratio-menu-content',
        'div.cdk-overlay-pane .aspect-ratio-menu-content',
        'div.cdk-overlay-container .flow-model-picker-panel',
        'div.cdk-overlay-pane .flow-model-picker-panel',
        'div.cdk-overlay-container [role="menu"]',
        'div.cdk-overlay-pane [role="menu"]',
    ]));
    const getViewOverlay = () => {
        const direct = firstVis([
            'div.cdk-overlay-container flow-tile-view-settings.tile-view-settings',
            'div.cdk-overlay-pane flow-tile-view-settings.tile-view-settings',
            'div.cdk-overlay-pane flow-tile-view-settings',
            'flow-tile-view-settings',
        ]);
        if (direct) return direct;
        const inner = firstVis([
            'div.cdk-overlay-container flow-tile-view-settings .dropdown-content',
            'div.cdk-overlay-pane flow-tile-view-settings .dropdown-content',
            'flow-tile-view-settings .dropdown-content',
        ]);
        return inner ? (inner.closest('flow-tile-view-settings') || inner) : null;
    };
    const hasIcon = (el, name) => {
        if (!el) return false;
        return [...el.querySelectorAll('mat-icon')].some(ic => (ic.textContent || '').trim().toLowerCase() === name);
    };
    const getViewTrigger = () => {
        const allBtns = [...document.querySelectorAll('button')].filter(b => isVis(b) && !b.classList.contains('settings-trigger-button'));
        const byIconAndLabel = allBtns.find(b => {
            const lbl = (b.getAttribute('aria-label') || '').trim().toLowerCase();
            return hasIcon(b, 'settings_2') && (
                lbl === 'cài đặt' || lbl === 'settings' || lbl === 'view settings' || b.getAttribute('aria-haspopup') === 'menu'
            );
        });
        if (byIconAndLabel) return byIconAndLabel;
        const byTooltip = firstVis([
            'button[mattooltip="Xem chế độ cài đặt"]',
            'button[mattooltip="View settings"]',
        ]);
        if (byTooltip) return byTooltip;
        const byIcon = allBtns.find(b => hasIcon(b, 'settings_2'));
        if (byIcon) return byIcon;
        return firstVis([
            'button[aria-label="Cài đặt"][aria-haspopup="menu"]',
            'button[aria-label="Settings"][aria-haspopup="menu"]',
        ]);
    };
    const getTrigger = () => firstVis([
        'div.prompt-box-content flow-base-prompt-box button.settings-trigger-button[aria-label="Điều kiện kích hoạt cài đặt"]',
        'div.prompt-box-content flow-base-prompt-box button.settings-trigger-button',
        'div.prompt-box-content button.settings-trigger-button',
        'button.settings-trigger-button[aria-label="Điều kiện kích hoạt cài đặt"]',
        'button.settings-trigger-button',
    ]);
    const getAgentSwitch = () => {
        const selectors = [
            'div.prompt-box-content flow-agent-mode-switch button[aria-label="Tác nhân Flow"]',
            'div.prompt-box-content flow-agent-mode-switch button.switch',
            'flow-agent-mode-switch button[aria-label="Tác nhân Flow"]',
            'flow-agent-mode-switch button[aria-label="Flow Agent"]',
            'flow-agent-mode-switch button.switch',
        ];
        return firstVis(selectors);
    };
    const getEditor = () => firstVis([
        'div.prompt-box-content flow-base-prompt-box flow-rich-text-editor.prompt-input div.ProseMirror[role="textbox"]',
        'div.prompt-box-content div.ProseMirror[role="textbox"]',
        'flow-base-prompt-box flow-rich-text-editor.prompt-input div.ProseMirror[role="textbox"]',
    ]);
    const getAddMenuBtn = () => firstVis([
        'div.prompt-box-content flow-base-prompt-box button.add-menu-trigger[aria-label="Thêm thành phần vào ô nhập câu lệnh"]',
        'div.prompt-box-content flow-base-prompt-box button.add-menu-trigger',
        'div.prompt-box-content button.add-menu-trigger',
        'button.add-menu-trigger[aria-label="Thêm thành phần vào ô nhập câu lệnh"]',
        'flow-agent-panel button.add-menu-trigger',
    ]);

    if (markAttr) {
        document.querySelectorAll('[' + markAttr + ']').forEach(n => n.removeAttribute(markAttr));
    }
    const arg = (payload && typeof payload === 'object') ? payload : {};

    if (op === 'status') {
        const sw = getAgentSwitch();
        const trig = getTrigger();
        const ov = getOverlay();
        const ed = getEditor();
        const summaryEl = trig ? (trig.querySelector('.settings-summary') || trig) : null;
        const backdropOpen = [...document.querySelectorAll('div.cdk-overlay-container .cdk-overlay-backdrop, .cdk-overlay-backdrop')].some(el => {
            const st = window.getComputedStyle(el);
            if (!st || st.display === 'none' || st.visibility === 'hidden' || st.pointerEvents === 'none') return false;
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
        });
        const dialogOpen = Boolean(firstVis([
            'div.cdk-overlay-container mat-dialog-container',
            'div.cdk-overlay-container [role="dialog"]',
            'flow-asset-viewer',
            'flow-media-viewer',
        ]));
        return {
            hasEditor: Boolean(ed),
            hasTrigger: Boolean(trig),
            overlayOpen: Boolean(ov),
            submenuOpen: isSubmenuOpen(),
            hasViewTrigger: Boolean(getViewTrigger()),
            viewOverlayOpen: Boolean(getViewOverlay()),
            backdropOpen,
            dialogOpen,
            hasAgentSwitch: Boolean(sw),
            agentPressed: sw ? String(sw.getAttribute('aria-pressed') || '').toLowerCase() === 'true' : false,
            summary: summaryEl ? cleanTextNoIcons(summaryEl) : '',
        };
    }
    if (op === 'find_editor') {
        const ed = getEditor();
        return { found: Boolean(ed), el: mark(ed) };
    }
    if (op === 'find_add_menu') {
        const btn = getAddMenuBtn();
        return {
            found: Boolean(btn),
            disabled: isDisabled(btn),
            expanded: btn ? String(btn.getAttribute('aria-expanded') || '').toLowerCase() === 'true' : false,
            el: mark(btn),
        };
    }
    if (op === 'find_agent_switch') {
        const sw = getAgentSwitch();
        return {
            found: Boolean(sw),
            pressed: sw ? String(sw.getAttribute('aria-pressed') || '').toLowerCase() === 'true' : false,
            el: mark(sw),
        };
    }
    if (op === 'find_trigger') {
        const trig = getTrigger();
        return {
            found: Boolean(trig),
            disabled: isDisabled(trig),
            el: mark(trig),
        };
    }
    if (op === 'find_mode_button') {
        const ov = getOverlay();
        if (!ov) return { found: false, overlayOpen: false, checked: false, el: null };
        const want = String(arg.mode || 'image').trim().toLowerCase();
        let group = firstVis([
            'flow-toggles[aria-label="Chế độ"]',
            'flow-toggles[aria-label="Mode"]',
        ], ov);
        if (!group) {
            group = [...ov.querySelectorAll('flow-toggles')].find(t => {
                const lbl = (t.getAttribute('aria-label') || '').toLowerCase();
                return lbl.includes('chế độ') || lbl === 'mode';
            }) || ov.querySelector('flow-toggles');
        }
        const buttons = group ? [...group.querySelectorAll('button[role="radio"]')].filter(isVis) : [];
        let hit = null;
        for (const btn of buttons) {
            const txtEl = btn.querySelector('.toggle-text') || btn;
            const txt = cleanTextNoIcons(txtEl).toLowerCase();
            const iconEl = btn.querySelector('mat-icon');
            const icon = iconEl ? (iconEl.textContent || '').trim().toLowerCase() : '';
            if (want === 'image' && (txt === 'hình ảnh' || txt === 'image' || txt === 'ảnh' || icon === 'image')) {
                hit = btn;
                break;
            }
            if (want === 'video' && (txt === 'video' || icon === 'videocam')) {
                hit = btn;
                break;
            }
        }
        return {
            found: Boolean(hit),
            overlayOpen: true,
            checked: hit ? String(hit.getAttribute('aria-checked') || '').toLowerCase() === 'true' : false,
            disabled: isDisabled(hit),
            label: hit ? cleanTextNoIcons(hit) : '',
            el: mark(hit),
        };
    }
    if (op === 'find_ratio_trigger') {
        const ov = getOverlay();
        if (!ov) return { found: false, overlayOpen: false, current: '', el: null };
        let btn = firstVis([
            'flow-aspect-ratio-menu button.aspect-ratio-menu-trigger',
            'button.aspect-ratio-menu-trigger',
            'button[aria-label^="Tỷ lệ khung hình"]',
            'button[aria-label^="Aspect ratio"]',
        ], ov);
        const lblEl = btn ? btn.querySelector('.aspect-ratio-menu-trigger-label') : null;
        const current = lblEl ? cleanTextNoIcons(lblEl) : (btn ? cleanTextNoIcons(btn) : '');
        return {
            found: Boolean(btn),
            overlayOpen: true,
            current,
            expanded: btn ? String(btn.getAttribute('aria-expanded') || '').toLowerCase() === 'true' : false,
            el: mark(btn),
        };
    }
    if (op === 'find_ratio_option') {
        const want = String(arg.ratio || '').trim().toLowerCase();
        const panelGroups = [
            'div.cdk-overlay-container .aspect-ratio-menu-content',
            'div.cdk-overlay-pane .aspect-ratio-menu-content',
            '.aspect-ratio-menu-content',
            'div.cdk-overlay-container .mat-mdc-menu-content',
            'div.cdk-overlay-pane .mat-mdc-menu-content',
            'div.cdk-overlay-container [role="menu"]',
        ];
        const panels = [];
        for (const psel of panelGroups) {
            try {
                for (const p of [...document.querySelectorAll(psel)].filter(isVis)) {
                    if (!panels.includes(p)) panels.push(p);
                }
            } catch {}
        }
        let hit = null;
        const seen = [];
        for (const panel of panels) {
            const items = [...panel.querySelectorAll('button[role="menuitemradio"], button[mat-menu-item]')].filter(isVis);
            for (const btn of items) {
                const lblEl = btn.querySelector('.label') || btn;
                const lbl = cleanTextNoIcons(lblEl).trim();
                if (lbl && !seen.includes(lbl)) seen.push(lbl);
                if (lbl.toLowerCase() === want) {
                    hit = btn;
                    break;
                }
            }
            if (hit) break;
        }
        return {
            found: Boolean(hit),
            checked: hit ? String(hit.getAttribute('aria-checked') || '').toLowerCase() === 'true' : false,
            disabled: isDisabled(hit),
            available: seen.slice(0, 20),
            el: mark(hit),
        };
    }
    if (op === 'find_model_trigger') {
        const ov = getOverlay();
        if (!ov) return { found: false, overlayOpen: false, current: '', el: null };
        let btn = firstVis([
            'button[aria-label="Chọn nhóm mô hình"]',
            'button[aria-label="Choose model family"]',
            'button[aria-label="Select model"]',
        ], ov);
        if (!btn) {
            btn = [...ov.querySelectorAll('button')].filter(isVis).find(b => Boolean(b.querySelector('.model-select-trigger-content'))) || null;
        }
        const contentEl = btn ? (btn.querySelector('.model-select-trigger-content') || btn) : null;
        const rawLabel = contentEl ? cleanTextNoIcons(contentEl) : '';
        return {
            found: Boolean(btn),
            overlayOpen: true,
            currentRaw: rawLabel,
            currentNorm: normModel(rawLabel),
            expanded: btn ? String(btn.getAttribute('aria-expanded') || '').toLowerCase() === 'true' : false,
            el: mark(btn),
        };
    }
    if (op === 'find_model_option') {
        const wantNorm = normModel(arg.model || '');
        const panelGroups = [
            'div.cdk-overlay-container .flow-model-picker-panel',
            'div.cdk-overlay-pane .flow-model-picker-panel',
            '.flow-model-picker-panel',
            'div.cdk-overlay-container .mat-mdc-menu-panel[role="menu"]',
            'div.cdk-overlay-pane .mat-mdc-menu-panel[role="menu"]',
            'div.cdk-overlay-container [role="menu"]',
        ];
        const panels = [];
        for (const psel of panelGroups) {
            try {
                for (const p of [...document.querySelectorAll(psel)].filter(isVis)) {
                    if (!panels.includes(p)) panels.push(p);
                }
            } catch {}
        }
        let hit = null;
        const seen = [];
        for (const panel of panels) {
            const items = [...panel.querySelectorAll('button[role="menuitem"], button[mat-menu-item]')].filter(isVis);
            for (const btn of items) {
                const lblEl = btn.querySelector('.label') || btn;
                const rawLbl = cleanTextNoIcons(lblEl);
                const nLbl = normModel(rawLbl);
                if (rawLbl && !seen.includes(rawLbl)) seen.push(rawLbl);
                if (nLbl && nLbl === wantNorm) {
                    hit = btn;
                    break;
                }
            }
            if (hit) break;
        }
        return {
            found: Boolean(hit),
            disabled: isDisabled(hit),
            label: hit ? cleanTextNoIcons(hit.querySelector('.label') || hit) : '',
            available: seen.slice(0, 20),
            el: mark(hit),
        };
    }
    if (op === 'find_output_count_button') {
        const ov = getOverlay();
        if (!ov) return { found: false, overlayOpen: false, checked: false, el: null };
        const want = 'x' + String(arg.count || 1).trim().replace(/^x/i, '').toLowerCase();
        let group = firstVis([
            'flow-toggles[aria-label="Số lượng kết quả đầu ra"]',
            'flow-toggles[aria-label="Number of outputs"]',
        ], ov);
        if (!group) {
            group = [...ov.querySelectorAll('flow-toggles')].find(t => {
                const lbl = (t.getAttribute('aria-label') || '').toLowerCase();
                return lbl.includes('số lượng') || lbl.includes('output') || lbl.includes('count');
            }) || null;
        }
        const buttons = group ? [...group.querySelectorAll('button[role="radio"]')].filter(isVis) : [];
        let hit = null;
        const seen = [];
        for (const btn of buttons) {
            const txtEl = btn.querySelector('.toggle-text') || btn;
            const txt = cleanTextNoIcons(txtEl).trim().toLowerCase();
            if (txt) seen.push(txt);
            if (txt === want) {
                hit = btn;
                break;
            }
        }
        return {
            found: Boolean(hit),
            overlayOpen: true,
            checked: hit ? String(hit.getAttribute('aria-checked') || '').toLowerCase() === 'true' : false,
            disabled: isDisabled(hit),
            available: seen,
            el: mark(hit),
        };
    }
    if (op === 'find_duration_slider') {
        const ov = getOverlay();
        if (!ov) return { found: false, overlayOpen: false, el: null };
        const section = firstVis([
            '.duration-slider-section',
            'mat-slider.duration-slider',
        ], ov);
        const searchRoot = section || ov;
        let inp = firstVis([
            'mat-slider.duration-slider input[type="range"]',
            'input.mdc-slider__input[aria-label="Độ dài"]',
            'input.mdc-slider__input[aria-label="Duration"]',
            'input[type="range"][aria-label="Độ dài"]',
            'input[type="range"][aria-label="Duration"]',
            'mat-slider input[type="range"]',
            'input[type="range"]',
        ], searchRoot);
        if (!inp && section) {
            inp = section.querySelector('input[type="range"]');
        }
        const sliderHost = (inp && inp.closest('mat-slider')) || firstVis(['mat-slider.duration-slider', 'mat-slider'], searchRoot);
        const valEl = (section && section.querySelector('.duration-slider-value'))
            || ov.querySelector('.duration-slider-section .duration-slider-value')
            || ov.querySelector('.duration-slider-value');
        const valueText = valEl ? cleanTextNoIcons(valEl) : '';
        const secMatch = valueText.match(/(\d+)/);
        const currentSec = secMatch ? parseInt(secMatch[1], 10) : 0;
        const rectHost = sliderHost || inp;
        const rect = rectHost ? rectHost.getBoundingClientRect() : null;
        return {
            found: Boolean(inp),
            overlayOpen: true,
            disabled: isDisabled(inp),
            valueText,
            currentSec,
            rawValue: inp ? Number(inp.value) : 0,
            min: inp && inp.min !== '' ? Number(inp.min) : 0,
            max: inp && inp.max !== '' ? Number(inp.max) : 12,
            step: inp && inp.step !== '' ? Number(inp.step) : 1,
            sliderRect: rect ? { left: rect.left, top: rect.top, width: rect.width, height: rect.height } : null,
            el: mark(inp),
        };
    }
    if (op === 'set_duration_slider') {
        const ov = getOverlay();
        if (!ov) return { ok: false, overlayOpen: false };
        const section = firstVis(['.duration-slider-section', 'mat-slider.duration-slider'], ov) || ov;
        let inp = firstVis([
            'mat-slider.duration-slider input[type="range"]',
            'input.mdc-slider__input[aria-label="Độ dài"]',
            'input.mdc-slider__input[aria-label="Duration"]',
            'input[type="range"]',
        ], section) || section.querySelector('input[type="range"]');
        if (!inp || isDisabled(inp)) return { ok: false, overlayOpen: true };
        const minV = inp.min !== '' ? Number(inp.min) : 0;
        const maxV = inp.max !== '' ? Number(inp.max) : 12;
        const nextV = Math.max(minV, Math.min(maxV, Number(arg.value)));
        try { inp.focus(); } catch {}
        const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
        if (setter) setter.call(inp, String(nextV));
        else inp.value = String(nextV);
        inp.setAttribute('aria-valuetext', String(nextV));
        inp.dispatchEvent(new Event('input', { bubbles: true }));
        inp.dispatchEvent(new Event('change', { bubbles: true }));
        const valEl = section.querySelector('.duration-slider-value') || ov.querySelector('.duration-slider-value');
        const valueText = valEl ? cleanTextNoIcons(valEl) : '';
        const secMatch = valueText.match(/(\d+)/);
        return {
            ok: true,
            overlayOpen: true,
            rawValue: Number(inp.value),
            valueText,
            currentSec: secMatch ? parseInt(secMatch[1], 10) : 0,
        };
    }
    if (op === 'find_view_trigger') {
        const btn = getViewTrigger();
        return {
            found: Boolean(btn),
            disabled: isDisabled(btn),
            expanded: btn ? String(btn.getAttribute('aria-expanded') || '').toLowerCase() === 'true' : false,
            el: mark(btn),
        };
    }
    if (op === 'find_view_mode_button') {
        const ov = getViewOverlay();
        if (!ov) return { found: false, overlayOpen: false, checked: false, el: null };
        const want = String(arg.viewMode || 'grid').trim().toLowerCase();
        let group = firstVis([
            'flow-toggles[aria-label="Nút chuyển chế độ hiển thị"]',
            'flow-toggles[aria-label="View mode toggle"]',
            'flow-toggles[aria-label="Display mode toggle"]',
        ], ov);
        if (!group) {
            group = [...ov.querySelectorAll('flow-toggles')].find(t => {
                const lbl = (t.getAttribute('aria-label') || '').toLowerCase();
                return lbl.includes('chế độ hiển thị') || lbl.includes('view mode') || lbl.includes('display mode');
            }) || ov.querySelector('flow-toggles');
        }
        const buttons = group ? [...group.querySelectorAll('button[role="radio"]')].filter(isVis) : [];
        let hit = null;
        const seen = [];
        for (const btn of buttons) {
            const txtEl = btn.querySelector('.toggle-text') || btn;
            const raw = cleanTextNoIcons(txtEl).trim();
            const txt = raw.toLowerCase();
            if (raw) seen.push(raw);
            if ((want === 'grid' || want === 'lưới') && (txt === 'lưới' || txt === 'grid' || hasIcon(btn, 'dashboard'))) {
                hit = btn;
                break;
            }
            if ((want === 'grouped' || want === 'theo nhóm') && (txt === 'theo nhóm' || txt === 'grouped' || txt === 'group' || hasIcon(btn, 'campaign_all'))) {
                hit = btn;
                break;
            }
        }
        return {
            found: Boolean(hit),
            overlayOpen: true,
            checked: hit ? String(hit.getAttribute('aria-checked') || '').toLowerCase() === 'true' : false,
            disabled: isDisabled(hit),
            label: hit ? cleanTextNoIcons(hit.querySelector('.toggle-text') || hit) : '',
            available: seen,
            el: mark(hit),
        };
    }
    if (op === 'find_grid_size_button') {
        const ov = getViewOverlay();
        if (!ov) return { found: false, overlayOpen: false, checked: false, el: null };
        const wantRaw = String(arg.size || 'N').trim().toLowerCase();
        let aliases = [wantRaw];
        if (['n', 's', 'nhỏ', 'small'].includes(wantRaw)) aliases = ['n', 's', 'nhỏ', 'small'];
        else if (['tb', 'm', 'trung bình', 'medium'].includes(wantRaw)) aliases = ['tb', 'm', 'trung bình', 'medium'];
        else if (['l', 'lớn', 'large'].includes(wantRaw)) aliases = ['l', 'lớn', 'large'];
        let group = firstVis([
            'flow-toggles[aria-label="Nút chuyển kích thước lưới"]',
            'flow-toggles[aria-label="Grid size toggle"]',
            'flow-toggles[aria-label="Grid size"]',
        ], ov);
        if (!group) {
            const allGroups = [...ov.querySelectorAll('flow-toggles')];
            group = allGroups.find(t => {
                const lbl = (t.getAttribute('aria-label') || '').toLowerCase();
                return lbl.includes('kích thước lưới') || lbl.includes('grid size');
            }) || (allGroups.length >= 2 ? allGroups[1] : null);
        }
        const buttons = group ? [...group.querySelectorAll('button[role="radio"]')].filter(isVis) : [];
        let hit = null;
        const seen = [];
        for (const btn of buttons) {
            const txtEl = btn.querySelector('.toggle-text') || btn;
            const raw = cleanTextNoIcons(txtEl).trim();
            const txt = raw.toLowerCase();
            if (raw) seen.push(raw);
            if (aliases.includes(txt)) {
                hit = btn;
                break;
            }
        }
        return {
            found: Boolean(hit),
            overlayOpen: true,
            checked: hit ? String(hit.getAttribute('aria-checked') || '').toLowerCase() === 'true' : false,
            disabled: isDisabled(hit),
            label: hit ? cleanTextNoIcons(hit.querySelector('.toggle-text') || hit) : '',
            available: seen,
            el: mark(hit),
        };
    }
    return { found: false, error: 'unknown_op' };
}
"""


def normalize_flow_aspect_ratio(raw: Any, default: str = "9:16") -> str:
    val = str(raw or "").strip()
    return val if val in VALID_FLOW_ASPECT_RATIOS else default


def normalize_flow_image_model(raw: Any, default: str = DEFAULT_FLOW_IMAGE_MODEL) -> str:
    cleaned = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", str(raw or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return default
    for candidate in VALID_FLOW_IMAGE_MODELS:
        if candidate.lower() == cleaned.lower():
            return candidate
    return default


def normalize_flow_video_model(raw: Any, default: str = DEFAULT_FLOW_VIDEO_MODEL) -> str:
    cleaned = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", str(raw or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return default
    for candidate in VALID_FLOW_VIDEO_MODELS:
        if candidate.lower() == cleaned.lower():
            return candidate
    return default


def normalize_flow_output_count(raw: Any, default: int = DEFAULT_FLOW_IMAGE_OUTPUT_COUNT) -> int:
    s = str(raw or "").strip().lower().lstrip("x")
    try:
        n = int(s)
        if 1 <= n <= 4:
            return n
    except (TypeError, ValueError):
        pass
    return default


def normalize_flow_video_clip_seconds(raw: Any, default: int = DEFAULT_FLOW_VIDEO_CLIP_SECONDS) -> int:
    if raw is None or str(raw).strip() == "":
        return max(MIN_FLOW_VIDEO_CLIP_SECONDS, min(MAX_FLOW_VIDEO_CLIP_SECONDS, int(default)))
    m = re.search(r"(\d+)", str(raw))
    if not m:
        return max(MIN_FLOW_VIDEO_CLIP_SECONDS, min(MAX_FLOW_VIDEO_CLIP_SECONDS, int(default)))
    try:
        n = int(m.group(1))
    except (TypeError, ValueError):
        return max(MIN_FLOW_VIDEO_CLIP_SECONDS, min(MAX_FLOW_VIDEO_CLIP_SECONDS, int(default)))
    return max(MIN_FLOW_VIDEO_CLIP_SECONDS, min(MAX_FLOW_VIDEO_CLIP_SECONDS, n))


def _norm_model_key(raw: str) -> str:
    cleaned = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", str(raw or ""))
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def _has_valid_generated_image(path: str) -> bool:
    try:
        return bool(path and os.path.isfile(path) and os.path.getsize(path) > 2000)
    except OSError:
        return False


class _RootElementParser(HTMLParser):
    """Extract outer tag, attributes, and readable text from a pasted HTML snippet."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root_tag: str = ""
        self.root_attrs: dict[str, str] = {}
        self.text_parts: list[str] = []
        self._skip_depth: int = 0
        self._in_svg: int = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if not self.root_tag:
            self.root_tag = low
            self.root_attrs = attr_map
        if low in {"svg", "script", "style"}:
            self._skip_depth += 1
        elif low == "mat-icon" or "google-symbols" in attr_map.get("class", ""):
            # Skip icon font ligature text such as "upload" or "close"
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        low = tag.lower()
        if low in {"svg", "script", "style", "mat-icon"} and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        clean = re.sub(r"\s+", " ", data or "").strip()
        if clean:
            self.text_parts.append(clean)


def _css_escape_attr(val: str) -> str:
    return val.replace("\\", "\\\\").replace('"', '\\"')


def _pick_stable_classes(raw_class: str) -> list[str]:
    out: list[str] = []
    skip_prefixes = (
        "ng-",
        "_ng",
        "mat-",
        "mdc-",
        "cdk-",
        "hover:",
        "focus:",
        "active:",
        "disabled:",
        "sm:",
        "md:",
        "lg:",
    )
    tailwind_re = re.compile(
        r"^(w|h|min|max|p|px|py|pt|pb|pl|pr|m|mx|my|mt|mb|ml|mr|gap|space|text|bg|border|rounded|flex|grid|items|justify|inline|block|hidden|relative|absolute|fixed|top|bottom|left|right|inset|z|font|leading|tracking|opacity|shadow|cursor|transition|duration|overflow|aspect|object|col|row)-"
    )
    for tok in (raw_class or "").split():
        t = tok.strip()
        if not t or any(ch in t for ch in ("[", "]", "/", ":", "!", "(")):
            continue
        if t.startswith(skip_prefixes) or tailwind_re.match(t):
            continue
        if t in {"flex", "grid", "block", "inline", "hidden", "relative", "absolute", "rounded", "border", "truncate"}:
            continue
        if re.match(r"^[A-Za-z_-][A-Za-z0-9_-]{2,50}$", t):
            out.append(t)
    return out[:2]


def parse_html_to_selector(html_snippet: str) -> dict[str, str]:
    """Build a best-effort CSS selector and visible match text from a pasted HTML snippet."""
    raw = str(html_snippet or "").strip()
    if not raw:
        return {"tag": "", "selector": "", "match_text": "", "summary": ""}

    if "<" not in raw:
        # User pasted plain selector or plain button text
        return {
            "tag": "",
            "selector": raw if any(ch in raw for ch in (".", "#", "[", ">", "=")) else "",
            "match_text": "" if any(ch in raw for ch in (".", "#", "[", ">", "=")) else raw,
            "summary": raw[:80],
        }

    parser = _RootElementParser()
    try:
        parser.feed(raw)
    except Exception:
        pass

    tag = parser.root_tag or "*"
    attrs = parser.root_attrs
    match_text = " ".join(parser.text_parts).strip()
    if len(match_text) > 80:
        match_text = match_text[:80].strip()

    selector = ""
    if attrs.get("id") and not re.match(r"^(mat|cdk|ng)-", attrs["id"]):
        selector = f'#{_css_escape_attr(attrs["id"])}'
    elif attrs.get("data-testid"):
        selector = f'{tag}[data-testid="{_css_escape_attr(attrs["data-testid"])}"]'
    elif attrs.get("aria-label"):
        selector = f'{tag}[aria-label="{_css_escape_attr(attrs["aria-label"])}"]'
    elif attrs.get("alt") and tag == "img":
        selector = f'img[alt="{_css_escape_attr(attrs["alt"])}"]'
    elif attrs.get("placeholder"):
        ph = attrs["placeholder"][:40]
        selector = f'{tag}[placeholder*="{_css_escape_attr(ph)}"]'
    elif attrs.get("name") and tag in {"input", "textarea", "select", "button"}:
        selector = f'{tag}[name="{_css_escape_attr(attrs["name"])}"]'
    else:
        stable_cls = _pick_stable_classes(attrs.get("class", ""))
        if stable_cls:
            selector = f"{tag}." + ".".join(stable_cls)
        elif attrs.get("role"):
            selector = f'{tag}[role="{_css_escape_attr(attrs["role"])}"]'
        elif attrs.get("type") and tag == "input":
            selector = f'input[type="{_css_escape_attr(attrs["type"])}"]'
        elif tag != "*":
            selector = tag

    summary = f"<{tag}>"
    if selector:
        summary += f" → {selector}"
    if match_text:
        summary += f' ("{match_text}")'
    return {
        "tag": tag,
        "selector": selector,
        "match_text": match_text,
        "summary": summary,
    }


def _resolve_step_locator_parts(step: dict[str, Any]) -> tuple[str, str]:
    selector = str(step.get("selector") or "").strip()
    match_text = str(step.get("match_text") or "").strip()
    html_snippet = str(step.get("html_snippet") or "").strip()
    if (not selector and not match_text) and html_snippet:
        parsed = parse_html_to_selector(html_snippet)
        selector = parsed["selector"]
        match_text = parsed["match_text"]
    return selector, match_text


def _hold(seconds: float, check_abort: Callable[[], None]) -> None:
    rem = max(0.0, float(seconds or 0.0))
    deadline = time.time() + rem
    while time.time() < deadline:
        check_abort()
        time.sleep(min(0.5, max(0.05, deadline - time.time())))


def _same_url(url_a: str, url_b: str) -> bool:
    return str(url_a or "").strip().rstrip("/").lower() == str(url_b or "").strip().rstrip("/").lower()


def _compact_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).lower()


def _prompt_present(actual: str, expected: str) -> bool:
    exp = _compact_text(expected)
    if not exp:
        return True
    got = _compact_text(actual)
    sample = exp[: min(24, len(exp))]
    return sample in got


def _is_submit_generate_step(selector: str, match_text: str) -> bool:
    s = str(selector or "").lower()
    m = str(match_text or "").lower()
    return "generate-icon-button" in s or "bắt đầu tạo" in s or "bắt đầu tạo" in m


def _should_skip_step(
    step: dict[str, Any],
    *,
    model_path: str,
    garment_path: str,
    generated_image_path: str,
    has_video_prompt: bool,
    has_generated_asset: bool = False,
) -> str:
    req = str(step.get("requires") or "").strip().lower()
    if req == "model" and not (model_path and os.path.isfile(model_path)):
        return "không chọn Ảnh chính"
    if req == "garment" and not (garment_path and os.path.isfile(garment_path)):
        return "không chọn Ảnh phụ"
    if req in {"video_prompt", "video_prompt_and_image"} and not has_video_prompt:
        return "không nhập Prompt 2 (chỉ tạo ảnh)"
    if req == "generated_image" and not (has_generated_asset or _has_valid_generated_image(generated_image_path)):
        return "chưa có ảnh vừa tạo"
    if req == "any_media" and not (
        (model_path and os.path.isfile(model_path)) or (garment_path and os.path.isfile(garment_path))
    ):
        return "không chọn ảnh nào"
    return ""


def _step_requires_generated_image_hard(step: dict[str, Any]) -> bool:
    """Return True if this step belongs to the video phase and MUST fail when no image was generated."""
    req = str(step.get("requires") or "").strip().lower()
    act = str(step.get("action") or "").strip().lower()
    return req == "video_prompt_and_image" or (req == "video_prompt" and act in VIDEO_PHASE_ACTIONS)


def _detect_image_ext(data: bytes) -> str:
    if not data or len(data) < 12:
        return ""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    return ""


def _build_gen_image_path(download_dir: str, ext: str = ".png") -> str:
    clean = str(ext or ".png").strip().lower()
    if clean == ".jpeg":
        clean = ".jpg"
    if clean not in {".png", ".jpg", ".webp", ".gif"}:
        clean = ".png"
    return os.path.join(download_dir, f"FlowGen_{time.strftime('%H%M%S')}_{uuid.uuid4().hex[:4]}{clean}")


def _full_res_asb_candidates(src: str) -> list[str]:
    u = str(src or "").strip()
    if not u.startswith(("http://", "https://")):
        return []
    upgraded = re.sub(r"=s\d+(?:-[a-z0-9]+)*$", "=s0", u, flags=re.IGNORECASE)
    return [upgraded, u] if upgraded != u else [u]


def _wait_for_new_image_download(download_dir: str, before_files: set[str], timeout_sec: float = 30.0) -> str | None:
    if not download_dir or not os.path.isdir(download_dir):
        return None
    deadline = time.time() + max(1.0, float(timeout_sec or 30.0))
    last_sizes: dict[str, tuple[int, float]] = {}
    while time.time() < deadline:
        try:
            entries = os.listdir(download_dir)
        except OSError:
            time.sleep(0.5)
            continue
        for name in entries:
            if name in before_files or name.startswith("."):
                continue
            low = name.lower()
            if low.endswith((".part", ".crdownload", ".tmp")):
                continue
            if not low.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
                continue
            if f"{name}.part" in entries or f"{name}.crdownload" in entries:
                continue
            full = os.path.join(download_dir, name)
            try:
                sz = os.path.getsize(full)
            except OSError:
                continue
            if sz <= 2000:
                continue
            prev = last_sizes.get(name)
            now = time.time()
            if prev is not None and prev[0] == sz and (now - prev[1]) >= 0.5:
                return full
            if prev is None or prev[0] != sz:
                last_sizes[name] = (sz, now)
        time.sleep(0.35)
    return None


def _norm_asb_url(url: str) -> str:
    s = str(url or "").strip()
    if s and "/asb/" in s:
        return re.sub(r"=[a-z0-9,_-]+$", "", s, flags=re.IGNORECASE)
    return s


def _detect_video_ext(data: bytes) -> str:
    if not data or len(data) < 4:
        return ""
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return ".mov" if data[8:12] == b"qt  " else ".mp4"
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return ".webm"
    return ""


def _is_valid_video_file(path: str, min_bytes: int = 10000) -> str:
    if not path or not os.path.isfile(path):
        return ""
    try:
        if os.path.getsize(path) < min_bytes:
            return ""
        with open(path, "rb") as f:
            head = f.read(16)
    except OSError:
        return ""
    return _detect_video_ext(head)


def _resolve_video_save_path(save_path: str, ext: str = ".mp4") -> str:
    clean = str(ext or ".mp4").strip().lower()
    if clean not in {".mp4", ".webm", ".mov"}:
        clean = ".mp4"
    if clean == ".mp4":
        return save_path
    return re.sub(r"\.mp4$", clean, save_path, flags=re.IGNORECASE)


def _is_full_http_video_response(status: int, headers: dict[str, str], body_len: int) -> bool:
    if status == 200:
        return body_len >= 10000
    if status == 206:
        cr = ""
        for k, v in (headers or {}).items():
            if str(k).lower() == "content-range":
                cr = str(v or "").strip()
                break
        m = re.match(r"^bytes\s+(\d+)-(\d+)/(\d+)$", cr, flags=re.IGNORECASE)
        if m:
            start_b, end_b, total_b = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return start_b == 0 and total_b >= 10000 and (end_b - start_b + 1) == total_b and body_len == total_b
        return False
    return False


def _is_pw_target_closed(exc: BaseException | None, page=None) -> bool:
    if exc is not None:
        if type(exc).__name__ == "TargetClosedError":
            return True
        low = str(exc).lower()
        if any(
            k in low
            for k in (
                "target page, context or browser has been closed",
                "target closed",
                "browser has been closed",
                "page has been closed",
                "context or browser has been closed",
                "connection closed while reading from the driver",
            )
        ):
            return True
    if page is not None:
        try:
            is_closed_fn = getattr(page, "is_closed", None)
            if callable(is_closed_fn) and is_closed_fn():
                return True
        except Exception:
            return True
    return False


def _is_sel_session_closed(exc: BaseException) -> bool:
    if type(exc).__name__ in {"InvalidSessionIdException", "NoSuchWindowException"}:
        return True
    low = str(exc).lower()
    return any(
        k in low
        for k in (
            "invalid session id",
            "no such window",
            "browsing context has been discarded",
            "tried to run command without establishing a connection",
            "failed to decode response from marionette",
            "marionette",
            "chrome not reachable",
            "target window already closed",
        )
    )


def _snapshot_dirs(dirs: list[str]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for d in dirs:
        if d and os.path.isdir(d):
            ad = os.path.abspath(d)
            if ad not in out:
                try:
                    out[ad] = set(os.listdir(ad))
                except OSError:
                    pass
    return out


def _poll_new_video_in_dirs(
    before_map: dict[str, set[str]],
    last_sizes: dict[str, tuple[int, float]],
    *,
    min_stable_sec: float = 0.6,
) -> str | None:
    now = time.time()
    for d, before in before_map.items():
        try:
            entries = os.listdir(d)
        except OSError:
            continue
        for name in entries:
            if name in before or name.startswith("."):
                continue
            low = name.lower()
            if low.endswith((".part", ".crdownload", ".tmp")):
                continue
            if not low.endswith((".mp4", ".webm", ".mov")):
                continue
            if f"{name}.part" in entries or f"{name}.crdownload" in entries:
                continue
            full = os.path.join(d, name)
            try:
                sz = os.path.getsize(full)
            except OSError:
                continue
            if sz < 10000:
                continue
            prev = last_sizes.get(full)
            if min_stable_sec <= 0 or (prev is not None and prev[0] == sz and (now - prev[1]) >= min_stable_sec):
                if _is_valid_video_file(full, min_bytes=10000):
                    return full
            elif prev is None or prev[0] != sz:
                last_sizes[full] = (sz, now)
    return None


def _has_partial_download_in_dirs(watch_dirs: list[str]) -> bool:
    for d in watch_dirs:
        if not d:
            continue
        try:
            for name in os.listdir(d):
                if not name.startswith(".") and name.lower().endswith((".crdownload", ".part")):
                    return True
        except OSError:
            continue
    return False


FLOW_VIDEO_DL_BASE_WAIT_SEC = 30.0
FLOW_VIDEO_DL_MENU_WAIT_SEC = 60.0
FLOW_VIDEO_DL_MAX_WAIT_SEC = 180.0
FLOW_VIDEO_DL_SNACKBAR_GRACE_SEC = 20.0
FLOW_VIDEO_DL_BUSY_HOLD_SEC = 10.0
FLOW_VIDEO_DL_AFTER_SAVE_SNACKBAR_WAIT_SEC = 15.0
FLOW_VIDEO_DL_AFTER_SAVE_BUSY_WAIT_SEC = 45.0
FLOW_VIDEO_DL_PRE_CLICK_HOLD_SEC = 10.0

_SNACKBAR_VIDEO_DL_DONE_PHRASES = (
    "đã tải video của bạn xuống",
    "đã tải video xuống",
    "đã tải xuống video",
    "your video has been downloaded",
    "video has been downloaded",
    "video downloaded",
    "downloaded your video",
)
_SNACKBAR_VIDEO_DL_ERROR_PHRASES = (
    "không thể tải",
    "lỗi tải",
    "lỗi khi tải",
    "tải xuống thất bại",
    "tải video thất bại",
    "thất bại khi tải",
    "failed to download",
    "download failed",
    "couldn't download",
    "could not download",
    "unable to download",
    "error downloading",
)
_SNACKBAR_VIDEO_DL_BUSY_PHRASES = (
    "đang tải video",
    "đang tải xuống",
    "đang chuẩn bị tải",
    "đang chuẩn bị video",
    "đang xuất video",
    "đang nâng cấp",
    "downloading video",
    "downloading your video",
    "preparing download",
    "preparing your video",
    "preparing video",
    "exporting video",
    "upscaling",
)
_SNACKBAR_DONE_ICONS = {"check_circle", "check", "task_alt", "download_done"}
_SNACKBAR_ERROR_ICONS = {"error", "error_outline", "cancel", "warning", "report"}
_SNACKBAR_BUSY_ICONS = {"downloading", "progress_activity", "hourglass_empty", "hourglass_top", "sync"}


def _classify_flow_snackbar_item(item: dict[str, Any]) -> str:
    """Classify a visible Flow snackbar as 'done', 'busy', 'error', or 'other' for video download."""
    raw_text = re.sub(r"\s+", " ", str(item.get("text") or "")).strip()
    low = raw_text.lower()
    icons = {str(ic or "").strip().lower() for ic in (item.get("icons") or ()) if str(ic or "").strip()}
    has_spinner = bool(item.get("hasSpinner")) or bool(icons & _SNACKBAR_BUSY_ICONS)
    mentions_upload = any(w in low for w in ("tải lên", "đang lên", "upload")) or (
        "tải" in low and "lên" in low and "xuống" not in low
    )
    mentions_image_only = any(w in low for w in ("ảnh", "hình ảnh", "image", "photo")) and "video" not in low

    if any(p in low for p in _SNACKBAR_VIDEO_DL_ERROR_PHRASES):
        return "error"
    if (icons & _SNACKBAR_ERROR_ICONS) and ("tải" in low or "download" in low) and not mentions_upload:
        return "error"
    if not mentions_upload:
        if any(p in low for p in _SNACKBAR_VIDEO_DL_BUSY_PHRASES):
            return "busy"
        if has_spinner and (
            any(w in low for w in ("tải", "xuống", "chuẩn bị", "xuất", "nâng cấp", "download", "prepar", "export", "upscal"))
            or "downloading" in icons
        ):
            return "busy"
    if any(p in low for p in _SNACKBAR_VIDEO_DL_DONE_PHRASES):
        return "done"
    if (icons & _SNACKBAR_DONE_ICONS) and not mentions_upload and not mentions_image_only:
        if ("đã tải" in low and ("video" in low or "xuống" in low)) or (
            "download" in low and "video" in low and "đang" not in low and "prepar" not in low
        ):
            return "done"
    return "other"


class _FlowSnackbarTracker:
    """Tracks Google Flow download snackbars while ignoring pre-existing toasts and auto-dismissal."""

    def __init__(self) -> None:
        self.stale_keys: set[tuple[str, str]] = set()
        self.done: bool = False
        self.done_text: str = ""
        self.done_ts: float = 0.0
        self.busy: bool = False
        self.busy_text: str = ""
        self.last_busy_ts: float = 0.0
        self.error: bool = False
        self.error_text: str = ""
        self.last_busy_log_ts: float = 0.0

    def reset(self, items: list[dict[str, Any]] | None = None) -> None:
        self.done = False
        self.done_text = ""
        self.done_ts = 0.0
        self.busy = False
        self.busy_text = ""
        self.last_busy_ts = 0.0
        self.error = False
        self.error_text = ""
        self.last_busy_log_ts = 0.0
        self.snapshot_initial(items)

    @staticmethod
    def _item_key(item: dict[str, Any]) -> tuple[str, str]:
        item_id = str(item.get("id") or "").strip()
        norm_text = re.sub(r"\s+", " ", str(item.get("text") or "")).strip().lower()
        return (item_id, norm_text)

    def snapshot_initial(self, items: list[dict[str, Any]] | None) -> None:
        self.stale_keys = {self._item_key(it) for it in (items or ()) if isinstance(it, dict)}

    def update(self, items: list[dict[str, Any]] | None, now: float | None = None) -> tuple[bool, bool, bool]:
        """Update tracker from current visible snackbars; returns (newly_done, currently_busy, newly_error)."""
        ts = time.time() if now is None else float(now)
        valid = [it for it in (items or ()) if isinstance(it, dict)]
        cur_keys = {self._item_key(it) for it in valid}
        # Once a pre-existing toast disappears, allow a freshly emitted identical toast to be recognized.
        if self.stale_keys:
            self.stale_keys.intersection_update(cur_keys)

        prev_done = self.done
        prev_error = self.error
        cur_busy = False
        cur_busy_text = ""
        for it in valid:
            key = self._item_key(it)
            if key in self.stale_keys:
                continue
            kind = _classify_flow_snackbar_item(it)
            txt = re.sub(r"\s+", " ", str(it.get("text") or "")).strip()
            if kind == "done":
                self.done = True
                if not self.done_ts:
                    self.done_ts = ts
                if txt:
                    self.done_text = txt
            elif kind == "error":
                self.error = True
                if txt:
                    self.error_text = txt
            elif kind == "busy":
                cur_busy = True
                if txt:
                    cur_busy_text = txt
        self.busy = cur_busy
        if cur_busy:
            self.last_busy_ts = ts
            if cur_busy_text:
                self.busy_text = cur_busy_text
        return (self.done and not prev_done, cur_busy, self.error and not prev_error)

    def is_recently_busy(self, now: float | None = None, hold_sec: float | None = None) -> bool:
        if self.busy:
            return True
        if self.last_busy_ts <= 0:
            return False
        ts = time.time() if now is None else float(now)
        eff_hold = FLOW_VIDEO_DL_BUSY_HOLD_SEC if hold_sec is None else float(hold_sec)
        return (ts - self.last_busy_ts) < max(0.0, eff_hold)


def _poll_flow_snackbar_with_log(
    sb_tracker: _FlowSnackbarTracker,
    read_fn: Callable[[], list[dict[str, Any]]],
    log_progress: Callable[[str, str], None],
    fail_reasons: list[str] | None = None,
    waited_sec: float = 0.0,
) -> None:
    now_ts = time.time()
    newly_done, cur_busy, newly_err = sb_tracker.update(read_fn(), now=now_ts)
    if newly_done:
        log_progress(
            "TẢI VIDEO AI",
            f"Popup Flow xác nhận: '{sb_tracker.done_text or 'Đã tải video của bạn xuống!'}'",
        )
    if newly_err:
        err_note = sb_tracker.error_text or "Lỗi tải video"
        log_progress("TẢI VIDEO AI", f"⚠️ Flow báo lỗi tải: '{err_note[:100]}'")
        if fail_reasons is not None:
            fail_reasons.append(f"snackbar err={err_note[:60]}")
    if cur_busy and (now_ts - sb_tracker.last_busy_log_ts) >= 20.0:
        sb_tracker.last_busy_log_ts = now_ts
        b_txt = sb_tracker.busy_text or "Đang chuẩn bị/tải video"
        log_progress("TẢI VIDEO AI", f"Flow đang xử lý tải video: '{b_txt[:80]}' ({int(waited_sec)}s)...")


def _wait_flow_snackbar_after_save(
    *,
    sb_tracker: _FlowSnackbarTracker,
    read_fn: Callable[[], list[dict[str, Any]]],
    sleep_fn: Callable[[float], None],
    is_closed_fn: Callable[[BaseException | None], bool],
    check_abort: Callable[[], None],
    watch_dirs: list[str],
    saved_path: str,
    log_progress: Callable[[str, str], None],
    wait_sec: float | None = None,
    busy_wait_sec: float | None = None,
    poll_interval_sec: float = 0.3,
) -> bool:
    """Wait briefly after a downloaded file is saved until Flow shows its completion snackbar.

    Never discards `saved_path` if the browser closes after the file is already saved on disk.
    """
    eff_wait = FLOW_VIDEO_DL_AFTER_SAVE_SNACKBAR_WAIT_SEC if wait_sec is None else float(wait_sec)
    eff_busy_wait = FLOW_VIDEO_DL_AFTER_SAVE_BUSY_WAIT_SEC if busy_wait_sec is None else float(busy_wait_sec)
    fname = os.path.basename(saved_path)
    if not sb_tracker.done and not is_closed_fn(None):
        try:
            _poll_flow_snackbar_with_log(sb_tracker, read_fn, log_progress, waited_sec=0.0)
        except Exception as exc:
            if str(exc) == "USER_CANCEL":
                raise
            if is_closed_fn(exc):
                log_progress("TẢI VIDEO AI", f"⚠️ Trình duyệt đóng sau khi đã lưu xong {fname}, giữ nguyên file hợp lệ.")
                return False
    if sb_tracker.done:
        return True
    if is_closed_fn(None):
        return False

    log_progress(
        "TẢI VIDEO AI",
        f"Đã lưu {fname}, đang chờ popup Flow 'Đã tải video của bạn xuống!' trước khi tiếp tục...",
    )
    start_ts = time.time()
    while not sb_tracker.done:
        now_ts = time.time()
        waited = now_ts - start_ts
        limit = (
            eff_busy_wait
            if sb_tracker.is_recently_busy(now_ts) or _has_partial_download_in_dirs(watch_dirs)
            else eff_wait
        )
        if waited >= limit:
            log_progress(
                "TẢI VIDEO AI",
                f"Hết {int(limit)}s chưa thấy popup 'Đã tải video của bạn xuống!' (file {fname} đã lưu hợp lệ), tiếp tục...",
            )
            return False
        check_abort()
        if is_closed_fn(None):
            log_progress("TẢI VIDEO AI", f"⚠️ Trình duyệt đóng sau khi đã lưu xong {fname}, giữ nguyên file hợp lệ.")
            return False
        try:
            _poll_flow_snackbar_with_log(sb_tracker, read_fn, log_progress, waited_sec=waited)
        except Exception as exc:
            if str(exc) == "USER_CANCEL":
                raise
            if is_closed_fn(exc):
                log_progress("TẢI VIDEO AI", f"⚠️ Trình duyệt đóng sau khi đã lưu xong {fname}, giữ nguyên file hợp lệ.")
                return False
        if sb_tracker.done:
            return True
        if sb_tracker.error:
            return False
        try:
            sleep_fn(poll_interval_sec)
        except Exception as exc:
            if str(exc) == "USER_CANCEL":
                raise
            if is_closed_fn(exc):
                log_progress("TẢI VIDEO AI", f"⚠️ Trình duyệt đóng sau khi đã lưu xong {fname}, giữ nguyên file hợp lệ.")
                return False
    return True


def _pw_fetch_video_direct(page, vid_url: str, save_path: str, download_video_fetch_fn) -> tuple[str, str]:
    u = str(vid_url or "").strip()
    if not u:
        return "", ""
    out_dir = os.path.dirname(os.path.abspath(save_path))
    os.makedirs(out_dir, exist_ok=True)
    reasons: list[str] = []

    if u.startswith(("http://", "https://")):
        ctx = getattr(page, "context", None)
        req = getattr(ctx, "request", None) if ctx is not None else None
        if req is not None:
            tmp_dest = os.path.join(out_dir, f".tmp_flowvid_{uuid.uuid4().hex[:6]}")
            resp = None
            try:
                resp = req.get(u, timeout=60000, headers={"Referer": "https://flow.google.com/"})
                status = int(getattr(resp, "status", 0) or 0)
                headers = dict(getattr(resp, "headers", None) or {})
                ctype = ""
                for k, v in headers.items():
                    if str(k).lower() == "content-type":
                        ctype = str(v or "").lower()
                        break
                if status in (200, 206) and not ctype.startswith(("text/", "image/", "application/json")):
                    raw = resp.body()
                    ext = _detect_video_ext(raw)
                    if ext and _is_full_http_video_response(status, headers, len(raw)):
                        with open(tmp_dest, "wb") as f:
                            f.write(raw)
                        dest = _resolve_video_save_path(save_path, ext)
                        os.replace(tmp_dest, dest)
                        return dest, ""
                    reasons.append(f"req status={status} ext={ext or 'none'} bytes={len(raw)}")
                else:
                    reasons.append(f"req status={status} ctype={ctype or 'n/a'}")
            except Exception as exc:
                if _is_pw_target_closed(exc, page):
                    raise
                reasons.append(f"req err={type(exc).__name__}")
            finally:
                if resp is not None:
                    try:
                        resp.dispose()
                    except Exception:
                        pass
                if os.path.exists(tmp_dest):
                    try:
                        os.remove(tmp_dest)
                    except OSError:
                        pass

    if download_video_fetch_fn is not None and u.startswith(("http://", "https://", "blob:")):
        tmp_dest = os.path.join(out_dir, f".tmp_flowvid_{uuid.uuid4().hex[:6]}")
        try:
            ok = download_video_fetch_fn(page, u, tmp_dest)
            ext = _is_valid_video_file(tmp_dest, min_bytes=10000) if ok else ""
            if ext:
                dest = _resolve_video_save_path(save_path, ext)
                os.replace(tmp_dest, dest)
                return dest, ""
            reasons.append("fetch invalid/empty")
        except Exception as exc:
            if _is_pw_target_closed(exc, page):
                raise
            reasons.append(f"fetch err={type(exc).__name__}")
        finally:
            if os.path.exists(tmp_dest):
                try:
                    os.remove(tmp_dest)
                except OSError:
                    pass

    return "", "; ".join(reasons)


# =========================================================================
# Playwright (Chrome) execution backend
# =========================================================================

def _pw_is_disabled(el) -> bool:
    try:
        return bool(
            el.evaluate(
                """e => Boolean(
                    e.disabled ||
                    e.getAttribute('disabled') !== null ||
                    e.getAttribute('aria-disabled') === 'true' ||
                    (e.classList && e.classList.contains('mat-mdc-button-disabled'))
                )"""
            )
        )
    except Exception:
        return True


def _pw_page_has_ui(page, first_selector: str, first_text: str) -> bool:
    if first_selector or first_text:
        _, el = _pw_find_element(page, first_selector, first_text)
        if el is not None:
            return True
    try:
        return bool(
            page.evaluate(
                "() => Boolean(document.body && ((document.body.innerText || '').trim().length > 20 || document.querySelectorAll('button, [role=\"textbox\"]').length > 0))"
            )
        )
    except Exception:
        return False


def _pw_open_start_url(
    page,
    start_url: str,
    first_selector: str,
    first_text: str,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    current_url = ""
    try:
        if not page.is_closed():
            current_url = page.url or ""
    except Exception:
        current_url = ""
    if _same_url(current_url, start_url) and _pw_page_has_ui(page, first_selector, first_text):
        return

    for attempt in range(1, 4):
        check_abort()
        log_progress(
            "MỞ GOOGLE FLOW",
            f"Đang mở giao diện chính (lần {attempt}/3): {start_url}",
        )
        try:
            if attempt == 1 or not _same_url(page.url or "", start_url):
                page.goto(start_url, timeout=35000, wait_until="domcontentloaded")
            else:
                page.reload(timeout=35000, wait_until="domcontentloaded")
        except Exception:
            pass
        deadline = time.time() + 15.0
        while time.time() < deadline:
            check_abort()
            if "accounts.google.com" in (page.url or "").lower():
                raise RuntimeError("Chưa đăng nhập Google Flow trên Chrome! Hãy mở Chrome đăng nhập trước.")
            if _pw_page_has_ui(page, first_selector, first_text):
                return
            time.sleep(0.6)
        log_progress("TẢI LẠI TRANG", f"Chưa thấy giao diện sau 15s (lần {attempt}/3), đang tải lại...")
    if "accounts.google.com" in (page.url or "").lower():
        raise RuntimeError("Chưa đăng nhập Google Flow trên Chrome! Hãy mở Chrome đăng nhập trước.")


_PW_SETTINGS_MARK = "data-ag-flow-cfg"


def _pw_clear_mark(page, mark_attr: str = _PW_SETTINGS_MARK) -> None:
    if not mark_attr:
        return
    try:
        page.evaluate(
            "(attr) => document.querySelectorAll('[' + attr + ']').forEach(n => n.removeAttribute(attr))",
            mark_attr,
        )
    except Exception:
        pass


def _pw_settings_op(page, op: str, payload: dict[str, Any] | None = None, mark_attr: str = "") -> dict[str, Any]:
    try:
        res = page.evaluate(
            f"""([op, payload, markAttr]) => {{
                const r = ({_SETTINGS_DOM_JS})(op, payload, markAttr) || {{}};
                const out = {{}};
                for (const [k, v] of Object.entries(r)) {{
                    if (k !== 'el') out[k] = v;
                }}
                return out;
            }}""",
            [op, payload or {}, mark_attr],
        )
        return dict(res) if isinstance(res, dict) else {}
    except Exception:
        return {}


def _pw_click_marked(page, mark_attr: str = _PW_SETTINGS_MARK, timeout_ms: int = 6000) -> bool:
    try:
        loc = page.locator(f'[{mark_attr}="1"]').first
        if loc.count() == 0:
            return False
        try:
            loc.scroll_into_view_if_needed(timeout=min(4000, timeout_ms))
        except Exception:
            pass
        try:
            loc.click(timeout=timeout_ms)
            return True
        except Exception:
            try:
                loc.click(force=True, timeout=timeout_ms)
                return True
            except Exception:
                try:
                    loc.dispatch_event("click")
                    return True
                except Exception:
                    return False
    except Exception:
        return False
    finally:
        _pw_clear_mark(page, mark_attr)


def _pw_ensure_add_menu_open(page, check_abort: Callable[[], None]) -> None:
    _, lst = _pw_find_element(page, ASSET_LIST_SEL, "")
    if lst is not None:
        return
    res = _pw_settings_op(page, "find_add_menu", mark_attr=_PW_SETTINGS_MARK)
    if res.get("found") and not res.get("disabled"):
        if res.get("expanded"):
            _pw_clear_mark(page, _PW_SETTINGS_MARK)
            return
        if _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=5000):
            _pw_wait_for_element(page, ASSET_LIST_SEL, "", 6.0, check_abort)
        return
    _pw_clear_mark(page, _PW_SETTINGS_MARK)
    _, btn = _pw_find_element(page, ADD_MENU_TRIGGER_SEL, "")
    if btn is None:
        return
    try:
        expanded = str(btn.get_attribute("aria-expanded") or "").lower()
    except Exception:
        expanded = ""
    if expanded != "true":
        try:
            btn.click(timeout=5000)
        except Exception:
            return
        _pw_wait_for_element(page, ASSET_LIST_SEL, "", 6.0, check_abort)


def _pw_close_settings_if_open(page) -> None:
    for _ in range(3):
        st = _pw_settings_op(page, "status")
        if not st.get("submenuOpen") and not st.get("overlayOpen") and not st.get("viewOverlayOpen"):
            return
        try:
            page.keyboard.press("Escape")
            page.wait_for_timeout(250)
        except Exception:
            break
    st = _pw_settings_op(page, "status")
    if st.get("overlayOpen"):
        trig = _pw_settings_op(page, "find_trigger", mark_attr=_PW_SETTINGS_MARK)
        if trig.get("found") and not trig.get("disabled"):
            _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=4000)
            try:
                page.wait_for_timeout(250)
            except Exception:
                pass
        else:
            _pw_clear_mark(page, _PW_SETTINGS_MARK)


def _pw_disable_agent_mode_if_on(
    page,
    step_delay: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    sw = _pw_settings_op(page, "find_agent_switch", mark_attr=_PW_SETTINGS_MARK)
    if sw.get("found") and sw.get("pressed"):
        log_progress("CÀI ĐẶT FLOW", "Đang tắt chế độ 'Tác nhân Flow' để dùng ô nhập chính...")
        if _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=5000):
            _hold(step_delay, check_abort)
        return
    _pw_clear_mark(page, _PW_SETTINGS_MARK)


def _pw_focus_chat_box(
    page,
    timeout_sec: float,
    step_delay: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    deadline = time.time() + max(2.0, float(timeout_sec or 30.0))
    while time.time() < deadline:
        check_abort()
        st = _pw_settings_op(page, "status")
        if st.get("agentPressed"):
            _pw_disable_agent_mode_if_on(page, step_delay, log_progress, check_abort)
            continue
        ed = _pw_settings_op(page, "find_editor", mark_attr=_PW_SETTINGS_MARK)
        if ed.get("found"):
            if _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=5000):
                log_progress("Ô NHẬP FLOW", "Đã chọn phần chat chính (ProseMirror).")
                return
        else:
            _pw_clear_mark(page, _PW_SETTINGS_MARK)
        time.sleep(0.4)
    raise RuntimeError(
        f"Hết {int(timeout_sec)}s không tìm thấy ô nhập chat chính (div.prompt-box-content flow-base-prompt-box)."
    )


def _pw_dismiss_stray_overlays(page, *, include_close_btn: bool = False) -> None:
    for _ in range(2):
        st = _pw_settings_op(page, "status")
        if st.get("overlayOpen"):
            return
        if not (st.get("submenuOpen") or st.get("viewOverlayOpen") or st.get("backdropOpen") or st.get("dialogOpen")):
            break
        try:
            page.keyboard.press("Escape")
            page.wait_for_timeout(250)
        except Exception:
            break
    if include_close_btn:
        st = _pw_settings_op(page, "status")
        if not st.get("hasTrigger"):
            close_sel = (
                'mat-dialog-container button[aria-label="Đóng"], mat-dialog-container button[aria-label="Close"], '
                'button[aria-label="Đóng"], button[aria-label="Close"], '
                'button[aria-label="Quay lại"], button[aria-label="Back"]'
            )
            _, btn = _pw_find_element(page, close_sel, "")
            if btn is not None:
                try:
                    btn.click(timeout=3000)
                    page.wait_for_timeout(300)
                except Exception:
                    pass


def _pw_ensure_settings_open(
    page,
    timeout_sec: float,
    step_delay: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    if _pw_settings_op(page, "status").get("overlayOpen"):
        return
    _pw_dismiss_stray_overlays(page)
    _pw_disable_agent_mode_if_on(page, step_delay, log_progress, check_abort)
    deadline = time.time() + max(2.0, float(timeout_sec or 30.0))
    miss_count = 0
    while time.time() < deadline:
        check_abort()
        st = _pw_settings_op(page, "status")
        if st.get("overlayOpen"):
            return
        if st.get("submenuOpen") or st.get("viewOverlayOpen") or st.get("backdropOpen") or st.get("dialogOpen"):
            _pw_dismiss_stray_overlays(page, include_close_btn=(miss_count >= 2))
        trig = _pw_settings_op(page, "find_trigger", mark_attr=_PW_SETTINGS_MARK)
        if trig.get("found") and not trig.get("disabled"):
            miss_count = 0
            if _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=5000):
                open_deadline = time.time() + min(6.0, max(2.0, deadline - time.time()))
                while time.time() < open_deadline:
                    check_abort()
                    if _pw_settings_op(page, "status").get("overlayOpen"):
                        _hold(step_delay, check_abort)
                        return
                    time.sleep(0.25)
                # Click may have been absorbed by a transparent backdrop/menu; press Escape once and retry
                _pw_dismiss_stray_overlays(page)
        else:
            _pw_clear_mark(page, _PW_SETTINGS_MARK)
            miss_count += 1
            if miss_count in {2, 4}:
                try:
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(250)
                except Exception:
                    pass
                _pw_dismiss_stray_overlays(page, include_close_btn=(miss_count >= 4))
        time.sleep(0.4)
    st = _pw_settings_op(page, "status")
    cur_url = ""
    try:
        cur_url = str(page.url or "")
    except Exception:
        pass
    raise RuntimeError(
        f"Hết {int(timeout_sec)}s không mở được popup cài đặt (button.settings-trigger-button) "
        f"[trigger={st.get('hasTrigger')}, menu={st.get('submenuOpen')}, backdrop={st.get('backdropOpen')}, dialog={st.get('dialogOpen')}, url={cur_url}]."
    )


def _pw_select_flow_model(
    page,
    *,
    target_model: str,
    model_kind_label: str,
    delay: float,
    timeout_sec: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    _pw_ensure_settings_open(page, timeout_sec, delay, log_progress, check_abort)
    mod_trig: dict[str, Any] = {}
    img_model_keys = {_norm_model_key(m) for m in VALID_FLOW_IMAGE_MODELS}
    t0 = time.time()
    mod_deadline = t0 + 4.0
    while time.time() < mod_deadline:
        check_abort()
        mod_trig = _pw_settings_op(page, "find_model_trigger", mark_attr=_PW_SETTINGS_MARK)
        if mod_trig.get("found"):
            cur_k = str(mod_trig.get("currentNorm") or _norm_model_key(mod_trig.get("currentRaw") or ""))
            if model_kind_label == "video" and cur_k in img_model_keys and (time.time() - t0) < 1.5:
                time.sleep(0.25)
                continue
            break
        time.sleep(0.25)
    if not mod_trig.get("found"):
        _pw_clear_mark(page, _PW_SETTINGS_MARK)
        raise RuntimeError(f"Không tìm thấy nút chọn nhóm mô hình {model_kind_label} trong popup cài đặt.")
    want_mod_key = _norm_model_key(target_model)
    cur_mod_key = str(mod_trig.get("currentNorm") or _norm_model_key(mod_trig.get("currentRaw") or ""))
    if cur_mod_key == want_mod_key:
        _pw_clear_mark(page, _PW_SETTINGS_MARK)
        log_progress("CÀI ĐẶT FLOW", f"Model {model_kind_label} đã là '{target_model}'.")
        _hold(delay, check_abort)
        return
    if not _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=5000):
        raise RuntimeError(f"Không thể mở menu chọn mô hình {model_kind_label}.")
    _hold(delay, check_abort)
    mopt: dict[str, Any] = {}
    mopt_deadline = time.time() + 6.0
    while time.time() < mopt_deadline:
        check_abort()
        mopt = _pw_settings_op(page, "find_model_option", {"model": target_model}, mark_attr=_PW_SETTINGS_MARK)
        if mopt.get("found"):
            break
        time.sleep(0.25)
    if not mopt.get("found"):
        _pw_clear_mark(page, _PW_SETTINGS_MARK)
        avail = ", ".join(mopt.get("available") or [])
        raise RuntimeError(f"Không tìm thấy model {model_kind_label} '{target_model}' (có sẵn: {avail or 'trống'}).")
    if not _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=5000):
        raise RuntimeError(f"Không thể bấm chọn model {model_kind_label} '{target_model}'.")
    _hold(delay, check_abort)
    _pw_ensure_settings_open(page, timeout_sec, delay, log_progress, check_abort)
    mod_chk = _pw_settings_op(page, "find_model_trigger")
    got_mod_key = str(mod_chk.get("currentNorm") or _norm_model_key(mod_chk.get("currentRaw") or ""))
    if got_mod_key != want_mod_key:
        raise RuntimeError(
            f"Chọn model {model_kind_label} '{target_model}' chưa áp dụng (hiện tại: '{mod_chk.get('currentRaw') or ''}')."
        )
    log_progress("CÀI ĐẶT FLOW", f"Đã chọn model {model_kind_label}: {target_model}.")


def _estimate_duration_slider_raw(
    cur_sec: int,
    raw_val: float,
    min_v: float,
    max_v: float,
    step: float,
    target_sec: int,
) -> float:
    st = step if step and step > 0 else 1.0
    if cur_sec > 0:
        est = raw_val + (target_sec - cur_sec) * st
    elif target_sec >= MAX_FLOW_VIDEO_CLIP_SECONDS:
        est = max_v
    else:
        est = min_v + max(0, target_sec - MIN_FLOW_VIDEO_CLIP_SECONDS) * st
    snapped = min_v + round((est - min_v) / st) * st
    return max(min_v, min(max_v, snapped))


def _pw_select_flow_video_duration(
    page,
    *,
    target_seconds: int,
    delay: float,
    timeout_sec: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    target_sec = normalize_flow_video_clip_seconds(target_seconds)
    _pw_ensure_settings_open(page, timeout_sec, delay, log_progress, check_abort)
    d_res: dict[str, Any] = {}
    d_deadline = time.time() + 3.5
    while time.time() < d_deadline:
        check_abort()
        d_res = _pw_settings_op(page, "find_duration_slider", mark_attr=_PW_SETTINGS_MARK)
        if d_res.get("found"):
            break
        time.sleep(0.25)
    if not d_res.get("found"):
        _pw_clear_mark(page, _PW_SETTINGS_MARK)
        if target_sec != DEFAULT_FLOW_VIDEO_CLIP_SECONDS:
            log_progress(
                "CÀI ĐẶT FLOW",
                f"Không thấy thanh trượt 'Độ dài' (model hiện tại có thể cố định thời lượng) — giữ mặc định Flow.",
            )
        return
    if d_res.get("disabled"):
        _pw_clear_mark(page, _PW_SETTINGS_MARK)
        cur_sec = int(d_res.get("currentSec") or 0)
        if cur_sec and cur_sec != target_sec:
            log_progress("CÀI ĐẶT FLOW", f"Thanh trượt 'Độ dài' đang bị khóa ở '{cur_sec} giây'.")
        return
    cur_sec = int(d_res.get("currentSec") or 0)
    if cur_sec == target_sec:
        _pw_clear_mark(page, _PW_SETTINGS_MARK)
        log_progress("CÀI ĐẶT FLOW", f"Độ dài video mỗi cảnh đã là '{target_sec} giây'.")
        _hold(delay, check_abort)
        return

    min_v = float(d_res.get("min") if d_res.get("min") is not None else 0)
    max_v = float(d_res.get("max") if d_res.get("max") is not None else 12)
    step = float(d_res.get("step") or 1)
    raw_v = float(d_res.get("rawValue") if d_res.get("rawValue") is not None else 0)
    est_raw = _estimate_duration_slider_raw(cur_sec, raw_v, min_v, max_v, step, target_sec)

    # Strategy 1: Native range input setter + input/change events (Angular MatSlider)
    _pw_settings_op(page, "set_duration_slider", {"value": est_raw})
    time.sleep(0.25)
    check = _pw_settings_op(page, "find_duration_slider", mark_attr=_PW_SETTINGS_MARK)
    cur_sec = int(check.get("currentSec") or 0)

    # Strategy 2: Trusted keyboard End/Home + ArrowRight/ArrowLeft steps on focused range input
    if cur_sec != target_sec:
        try:
            loc = page.locator(f'[{_PW_SETTINGS_MARK}="1"]').first
            if loc.count() > 0:
                loc.focus(timeout=3000)
                if est_raw >= max_v:
                    page.keyboard.press("End")
                    time.sleep(0.15)
                elif est_raw <= min_v:
                    page.keyboard.press("Home")
                    time.sleep(0.15)
                stuck = 0
                for _ in range(20):
                    check_abort()
                    st = _pw_settings_op(page, "find_duration_slider")
                    c_now = int(st.get("currentSec") or 0)
                    if c_now == target_sec or c_now <= 0:
                        cur_sec = c_now
                        break
                    prev = c_now
                    page.keyboard.press("ArrowRight" if c_now < target_sec else "ArrowLeft")
                    time.sleep(0.08)
                    st2 = _pw_settings_op(page, "find_duration_slider")
                    cur_sec = int(st2.get("currentSec") or 0)
                    if cur_sec == target_sec:
                        break
                    stuck = stuck + 1 if cur_sec == prev else 0
                    if stuck >= 2:
                        break
        except Exception:
            pass

    # Strategy 3: Real mouse click on mat-slider track at exact ratio + arrow fine-tune
    if cur_sec != target_sec:
        st = _pw_settings_op(page, "find_duration_slider", mark_attr=_PW_SETTINGS_MARK)
        rect = st.get("sliderRect") or {}
        if rect and float(rect.get("width") or 0) > 10 and max_v > min_v:
            ratio = max(0.0, min(1.0, (est_raw - min_v) / (max_v - min_v)))
            # Keep click slightly inside track padding (16px each side on MDC slider)
            w = float(rect["width"])
            pad = min(16.0, w * 0.1)
            cx = float(rect["left"]) + pad + max(0.0, w - 2.0 * pad) * ratio
            cy = float(rect["top"]) + float(rect.get("height") or 20) / 2.0
            try:
                page.mouse.click(cx, cy)
                time.sleep(0.2)
                for _ in range(16):
                    check_abort()
                    st2 = _pw_settings_op(page, "find_duration_slider")
                    c_now = int(st2.get("currentSec") or 0)
                    if c_now == target_sec or c_now <= 0:
                        cur_sec = c_now
                        break
                    prev = c_now
                    page.keyboard.press("ArrowRight" if c_now < target_sec else "ArrowLeft")
                    time.sleep(0.08)
                    cur_sec = int(_pw_settings_op(page, "find_duration_slider").get("currentSec") or 0)
                    if cur_sec == target_sec or cur_sec == prev:
                        break
            except Exception:
                pass

    _pw_clear_mark(page, _PW_SETTINGS_MARK)
    _hold(delay, check_abort)
    _pw_ensure_settings_open(page, timeout_sec, delay, log_progress, check_abort)
    final_st = _pw_settings_op(page, "find_duration_slider")
    final_sec = int(final_st.get("currentSec") or 0)
    if final_sec and final_sec != target_sec:
        raise RuntimeError(
            f"Đổi độ dài video sang '{target_sec} giây' chưa áp dụng (hiện tại trên Flow: '{final_st.get('valueText') or final_sec}')."
        )
    log_progress("CÀI ĐẶT FLOW", f"Đã đổi độ dài video mỗi cảnh thành: {final_sec or target_sec} giây.")


def _pw_configure_flow_settings(
    page,
    *,
    mode: str,
    aspect_ratio: str = "",
    image_model: str = "",
    video_model: str = "",
    video_clip_seconds: int = DEFAULT_FLOW_VIDEO_CLIP_SECONDS,
    image_output_count: int = DEFAULT_FLOW_IMAGE_OUTPUT_COUNT,
    step_delay: float = DEFAULT_STEP_DELAY_SEC,
    timeout_sec: float = 30.0,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    want_mode = "video" if str(mode or "").strip().lower() == "video" else "image"
    mode_label = "Video" if want_mode == "video" else "Hình ảnh"
    delay = max(0.0, float(step_delay if step_delay is not None else DEFAULT_STEP_DELAY_SEC))
    try:
        _pw_disable_agent_mode_if_on(page, delay, log_progress, check_abort)
        _pw_ensure_settings_open(page, timeout_sec, delay, log_progress, check_abort)

        # 1. Verify / select mode toggle (Hình ảnh vs Video)
        m_res = _pw_settings_op(page, "find_mode_button", {"mode": want_mode}, mark_attr=_PW_SETTINGS_MARK)
        if not m_res.get("found"):
            _pw_clear_mark(page, _PW_SETTINGS_MARK)
            raise RuntimeError(f"Không tìm thấy nút chế độ '{mode_label}' trong popup cài đặt Flow.")
        if m_res.get("checked"):
            _pw_clear_mark(page, _PW_SETTINGS_MARK)
            log_progress("CÀI ĐẶT FLOW", f"Chế độ '{mode_label}' đã được chọn sẵn.")
        else:
            if m_res.get("disabled") or not _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=5000):
                _pw_clear_mark(page, _PW_SETTINGS_MARK)
                raise RuntimeError(f"Không thể bấm chuyển sang chế độ '{mode_label}'.")
            log_progress("CÀI ĐẶT FLOW", f"Đã bấm chọn chế độ '{mode_label}'.")
        _hold(delay, check_abort)
        _pw_ensure_settings_open(page, timeout_sec, delay, log_progress, check_abort)
        m_chk = _pw_settings_op(page, "find_mode_button", {"mode": want_mode})
        if not m_chk.get("checked"):
            raise RuntimeError(f"Xác nhận thất bại: chế độ '{mode_label}' chưa chuyển sang trạng thái đã chọn.")

        if want_mode == "image":
            target_ratio = normalize_flow_aspect_ratio(aspect_ratio or "9:16")
            target_model = normalize_flow_image_model(image_model or DEFAULT_FLOW_IMAGE_MODEL)
            target_count = normalize_flow_output_count(image_output_count)

            # 2. Aspect ratio
            _pw_ensure_settings_open(page, timeout_sec, delay, log_progress, check_abort)
            r_trig: dict[str, Any] = {}
            r_deadline = time.time() + 4.0
            while time.time() < r_deadline:
                check_abort()
                r_trig = _pw_settings_op(page, "find_ratio_trigger", mark_attr=_PW_SETTINGS_MARK)
                if r_trig.get("found"):
                    break
                time.sleep(0.25)
            if not r_trig.get("found"):
                _pw_clear_mark(page, _PW_SETTINGS_MARK)
                raise RuntimeError("Không tìm thấy nút chọn tỷ lệ khung hình trong popup cài đặt.")
            cur_ratio = str(r_trig.get("current") or "").strip()
            if cur_ratio.lower() == target_ratio.lower():
                _pw_clear_mark(page, _PW_SETTINGS_MARK)
                log_progress("CÀI ĐẶT FLOW", f"Tỷ lệ khung hình đã là '{target_ratio}'.")
                _hold(delay, check_abort)
            else:
                if not _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=5000):
                    raise RuntimeError("Không thể mở menu tỷ lệ khung hình.")
                _hold(delay, check_abort)
                opt: dict[str, Any] = {}
                opt_deadline = time.time() + 6.0
                while time.time() < opt_deadline:
                    check_abort()
                    opt = _pw_settings_op(page, "find_ratio_option", {"ratio": target_ratio}, mark_attr=_PW_SETTINGS_MARK)
                    if opt.get("found"):
                        break
                    time.sleep(0.25)
                if not opt.get("found"):
                    _pw_clear_mark(page, _PW_SETTINGS_MARK)
                    avail = ", ".join(opt.get("available") or [])
                    raise RuntimeError(f"Không tìm thấy tỷ lệ khung hình '{target_ratio}' (có sẵn: {avail or 'trống'}).")
                if not _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=5000):
                    raise RuntimeError(f"Không thể bấm chọn tỷ lệ khung hình '{target_ratio}'.")
                _hold(delay, check_abort)
                _pw_ensure_settings_open(page, timeout_sec, delay, log_progress, check_abort)
                r_chk = _pw_settings_op(page, "find_ratio_trigger")
                if str(r_chk.get("current") or "").strip().lower() != target_ratio.lower():
                    raise RuntimeError(
                        f"Chọn tỷ lệ '{target_ratio}' chưa áp dụng (hiện tại: '{r_chk.get('current') or ''}')."
                    )
                log_progress("CÀI ĐẶT FLOW", f"Đã chọn tỷ lệ khung hình: {target_ratio}.")

            # 3. Image model
            _pw_select_flow_model(
                page,
                target_model=target_model,
                model_kind_label="ảnh",
                delay=delay,
                timeout_sec=timeout_sec,
                log_progress=log_progress,
                check_abort=check_abort,
            )

            # 4. Output count (x1 - x4)
            _pw_ensure_settings_open(page, timeout_sec, delay, log_progress, check_abort)
            cnt_res: dict[str, Any] = {}
            cnt_deadline = time.time() + 4.0
            while time.time() < cnt_deadline:
                check_abort()
                cnt_res = _pw_settings_op(
                    page, "find_output_count_button", {"count": target_count}, mark_attr=_PW_SETTINGS_MARK
                )
                if cnt_res.get("found"):
                    break
                time.sleep(0.25)
            if not cnt_res.get("found"):
                _pw_clear_mark(page, _PW_SETTINGS_MARK)
                avail = ", ".join(cnt_res.get("available") or [])
                raise RuntimeError(f"Không tìm thấy nút số lượng đầu ra 'x{target_count}' (có sẵn: {avail or 'trống'}).")
            if cnt_res.get("checked"):
                _pw_clear_mark(page, _PW_SETTINGS_MARK)
                log_progress("CÀI ĐẶT FLOW", f"Số lượng kết quả đầu ra đã là 'x{target_count}'.")
                _hold(delay, check_abort)
            else:
                if cnt_res.get("disabled") or not _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=5000):
                    _pw_clear_mark(page, _PW_SETTINGS_MARK)
                    raise RuntimeError(f"Không thể bấm chọn số lượng đầu ra 'x{target_count}'.")
                _hold(delay, check_abort)
                _pw_ensure_settings_open(page, timeout_sec, delay, log_progress, check_abort)
                cnt_chk = _pw_settings_op(page, "find_output_count_button", {"count": target_count})
                if not cnt_chk.get("checked"):
                    raise RuntimeError(f"Chọn số lượng đầu ra 'x{target_count}' chưa áp dụng.")
                log_progress("CÀI ĐẶT FLOW", f"Đã chọn số lượng đầu ra: x{target_count}.")
        else:
            if str(video_model or "").strip():
                target_video_model = normalize_flow_video_model(video_model)
                _pw_select_flow_model(
                    page,
                    target_model=target_video_model,
                    model_kind_label="video",
                    delay=delay,
                    timeout_sec=timeout_sec,
                    log_progress=log_progress,
                    check_abort=check_abort,
                )
            _pw_select_flow_video_duration(
                page,
                target_seconds=normalize_flow_video_clip_seconds(video_clip_seconds),
                delay=delay,
                timeout_sec=timeout_sec,
                log_progress=log_progress,
                check_abort=check_abort,
            )
    finally:
        _pw_clear_mark(page, _PW_SETTINGS_MARK)
        _pw_close_settings_if_open(page)
    summary = str(_pw_settings_op(page, "status").get("summary") or "").strip()
    if summary:
        log_progress("CÀI ĐẶT FLOW", f"Xong cấu hình ({mode_label}): {summary}")


def _pw_close_view_settings_if_open(page) -> None:
    for _ in range(2):
        if not _pw_settings_op(page, "status").get("viewOverlayOpen"):
            return
        try:
            page.keyboard.press("Escape")
            page.wait_for_timeout(250)
        except Exception:
            break
    if _pw_settings_op(page, "status").get("viewOverlayOpen"):
        trig = _pw_settings_op(page, "find_view_trigger", mark_attr=_PW_SETTINGS_MARK)
        if trig.get("found") and not trig.get("disabled"):
            _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=4000)
            try:
                page.wait_for_timeout(250)
            except Exception:
                pass
        else:
            _pw_clear_mark(page, _PW_SETTINGS_MARK)


def _pw_ensure_view_settings_open(
    page,
    timeout_sec: float,
    step_delay: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    if _pw_settings_op(page, "status").get("viewOverlayOpen"):
        return
    deadline = time.time() + max(2.0, float(timeout_sec or 30.0))
    while time.time() < deadline:
        check_abort()
        if _pw_settings_op(page, "status").get("viewOverlayOpen"):
            return
        trig = _pw_settings_op(page, "find_view_trigger", mark_attr=_PW_SETTINGS_MARK)
        if trig.get("found") and not trig.get("disabled"):
            if _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=5000):
                open_deadline = time.time() + min(8.0, max(2.0, deadline - time.time()))
                while time.time() < open_deadline:
                    check_abort()
                    if _pw_settings_op(page, "status").get("viewOverlayOpen"):
                        _hold(step_delay, check_abort)
                        return
                    time.sleep(0.25)
        else:
            _pw_clear_mark(page, _PW_SETTINGS_MARK)
        time.sleep(0.4)
    raise RuntimeError(
        f"Hết {int(timeout_sec)}s không mở được menu cài đặt hiển thị (nút 'Cài đặt' / settings_2)."
    )


def _pw_configure_view_settings(
    page,
    *,
    view_mode: str = "grid",
    grid_size: str = "N",
    step_delay: float = DEFAULT_STEP_DELAY_SEC,
    timeout_sec: float = 30.0,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    want_view = "grouped" if str(view_mode or "").strip().lower() in {"grouped", "theo nhóm"} else "grid"
    view_label = "Theo nhóm" if want_view == "grouped" else "Lưới"
    want_size = str(grid_size or "N").strip() or "N"
    delay = max(0.0, float(step_delay if step_delay is not None else DEFAULT_STEP_DELAY_SEC))
    try:
        _pw_close_settings_if_open(page)
        _pw_ensure_view_settings_open(page, timeout_sec, delay, log_progress, check_abort)

        # 1. Chế độ xem -> Lưới
        vm_res = _pw_settings_op(page, "find_view_mode_button", {"viewMode": want_view}, mark_attr=_PW_SETTINGS_MARK)
        if not vm_res.get("found"):
            _pw_clear_mark(page, _PW_SETTINGS_MARK)
            avail = ", ".join(vm_res.get("available") or [])
            raise RuntimeError(f"Không tìm thấy nút chế độ xem '{view_label}' (có sẵn: {avail or 'trống'}).")
        if vm_res.get("checked"):
            _pw_clear_mark(page, _PW_SETTINGS_MARK)
            log_progress("CÀI ĐẶT HIỂN THỊ", f"Chế độ xem '{view_label}' đã được chọn sẵn.")
        else:
            if vm_res.get("disabled") or not _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=5000):
                _pw_clear_mark(page, _PW_SETTINGS_MARK)
                raise RuntimeError(f"Không thể bấm chọn chế độ xem '{view_label}'.")
            log_progress("CÀI ĐẶT HIỂN THỊ", f"Đã chọn chế độ xem: {view_label}.")
        _hold(delay, check_abort)
        _pw_ensure_view_settings_open(page, timeout_sec, delay, log_progress, check_abort)
        vm_chk = _pw_settings_op(page, "find_view_mode_button", {"viewMode": want_view})
        if not vm_chk.get("checked"):
            raise RuntimeError(f"Xác nhận thất bại: chế độ xem '{view_label}' chưa được chọn.")

        # 2. Kích thước lưới -> N
        if want_view == "grid":
            gs_res: dict[str, Any] = {}
            gs_deadline = time.time() + 4.0
            while time.time() < gs_deadline:
                check_abort()
                gs_res = _pw_settings_op(page, "find_grid_size_button", {"size": want_size}, mark_attr=_PW_SETTINGS_MARK)
                if gs_res.get("found"):
                    break
                time.sleep(0.25)
            if not gs_res.get("found"):
                _pw_clear_mark(page, _PW_SETTINGS_MARK)
                avail = ", ".join(gs_res.get("available") or [])
                raise RuntimeError(f"Không tìm thấy nút kích thước lưới '{want_size}' (có sẵn: {avail or 'trống'}).")
            if gs_res.get("checked"):
                _pw_clear_mark(page, _PW_SETTINGS_MARK)
                log_progress("CÀI ĐẶT HIỂN THỊ", f"Kích thước lưới '{want_size}' đã được chọn sẵn.")
            else:
                if gs_res.get("disabled") or not _pw_click_marked(page, _PW_SETTINGS_MARK, timeout_ms=5000):
                    _pw_clear_mark(page, _PW_SETTINGS_MARK)
                    raise RuntimeError(f"Không thể bấm chọn kích thước lưới '{want_size}'.")
                log_progress("CÀI ĐẶT HIỂN THỊ", f"Đã chọn kích thước lưới: {want_size}.")
            _hold(delay, check_abort)
            _pw_ensure_view_settings_open(page, timeout_sec, delay, log_progress, check_abort)
            gs_chk = _pw_settings_op(page, "find_grid_size_button", {"size": want_size})
            if not gs_chk.get("checked"):
                raise RuntimeError(f"Xác nhận thất bại: kích thước lưới '{want_size}' chưa được chọn.")
    finally:
        _pw_clear_mark(page, _PW_SETTINGS_MARK)
        _pw_close_view_settings_if_open(page)
    log_progress("CÀI ĐẶT HIỂN THỊ", f"Xong cài đặt hiển thị: {view_label} · kích thước {want_size}.")


def _pw_close_add_menu_if_open(page) -> None:
    _, lst = _pw_find_element(page, ASSET_LIST_SEL, "")
    if lst is None:
        return
    try:
        page.keyboard.press("Escape")
        page.wait_for_timeout(250)
    except Exception:
        pass


def _pw_snapshot_assets(page, target_name: str, item_sel: str = ASSET_ITEM_SEL) -> dict[str, Any]:
    try:
        res = page.evaluate(
            f"""(args) => {{
                const r = ({_ASSET_SCAN_JS})(...args);
                return {{ allSrcs: r.allSrcs, matchCount: r.matchCount }};
            }}""",
            [target_name, [], True, True, item_sel, ""],
        )
        return {"srcs": list(res.get("allSrcs") or []), "had_match": int(res.get("matchCount") or 0) > 0}
    except Exception:
        return {"srcs": [], "had_match": False}


def _pw_step_asset_scroll(page, reset: bool = False) -> bool:
    try:
        return bool(
            page.evaluate(
                """([sel, reset]) => {
                    const vp = document.querySelector(sel);
                    if (!vp) return false;
                    if (reset) { vp.scrollTop = 0; vp.dispatchEvent(new Event('scroll')); return false; }
                    const maxScroll = Math.max(0, vp.scrollHeight - vp.clientHeight);
                    if (maxScroll <= 4) return false;
                    const next = vp.scrollTop + Math.max(180, vp.clientHeight - 48);
                    if (vp.scrollTop >= maxScroll - 4) { vp.scrollTop = 0; vp.dispatchEvent(new Event('scroll')); return false; }
                    vp.scrollTop = Math.min(maxScroll, next);
                    vp.dispatchEvent(new Event('scroll'));
                    return true;
                }""",
                [ASSET_VIEWPORT_SEL, reset],
            )
        )
    except Exception:
        return False


def _pw_ensure_all_assets_tab(page, check_abort: Callable[[], None]) -> None:
    """If the Add Menu sidebar is currently left on 'Giọng nói', switch back to 'Tất cả' before picking images."""
    mark_attr = "data-ag-sidenav-tab"
    try:
        res = page.evaluate(
            f"""(args) => {{
                const r = ({_SIDE_NAV_TAB_JS})(...args);
                return {{ found: r.found, alreadyActive: r.alreadyActive, voiceActive: r.voiceActive }};
            }}""",
            ["all", mark_attr],
        ) or {}
        if res.get("voiceActive") and res.get("found") and not res.get("alreadyActive"):
            loc = page.locator(f'[{mark_attr}="1"]').first
            if loc.count() > 0:
                loc.scroll_into_view_if_needed(timeout=3000)
                loc.click(timeout=5000)
                page.wait_for_timeout(450)
    except Exception:
        pass
    finally:
        try:
            page.evaluate(f"() => document.querySelectorAll('[{mark_attr}]').forEach(n => n.removeAttribute('{mark_attr}'))")
        except Exception:
            pass


def _pw_select_flow_voice(
    page,
    voice_name: str,
    *,
    step_delay_sec: float,
    timeout_sec: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> str:
    """Open '+' add menu -> click 'Giọng nói' tab -> scroll virtual list & double-click the chosen Flow voice."""
    want_voice = extract_flow_voice_name(voice_name) or str(voice_name or "").strip()
    if not want_voice:
        return ""
    _pw_ensure_add_menu_open(page, check_abort)
    if _pw_wait_for_element(page, ASSET_LIST_SEL, "", min(15.0, timeout_sec), check_abort)[1] is None:
        raise RuntimeError(f"Không thấy menu thêm thành phần để chọn giọng nói '{want_voice}'.")

    tab_mark = "data-ag-voice-tab"
    tab_deadline = time.time() + min(15.0, max(5.0, timeout_sec))
    tab_ok = False
    while time.time() < tab_deadline:
        check_abort()
        try:
            res = page.evaluate(
                f"""(args) => {{
                    const r = ({_SIDE_NAV_TAB_JS})(...args);
                    return {{ found: r.found, alreadyActive: r.alreadyActive, label: r.label }};
                }}""",
                ["voice", tab_mark],
            ) or {}
            if res.get("found"):
                if not res.get("alreadyActive"):
                    loc = page.locator(f'[{tab_mark}="1"]').first
                    if loc.count() > 0:
                        loc.scroll_into_view_if_needed(timeout=4000)
                        loc.click(timeout=6000)
                        _hold(min(1.5, max(0.4, step_delay_sec)), check_abort)
                tab_ok = True
                break
        except Exception as exc:
            if _is_pw_target_closed(exc, page):
                raise RuntimeError("Trình duyệt Chrome / tab Google Flow đã bị đóng trong lúc mở mục Giọng nói.") from exc
        finally:
            try:
                page.evaluate(f"() => document.querySelectorAll('[{tab_mark}]').forEach(n => n.removeAttribute('{tab_mark}'))")
            except Exception:
                pass
        time.sleep(0.4)

    if not tab_ok:
        raise RuntimeError("Không tìm thấy mục 'Giọng nói' trong thanh danh mục (+) của Google Flow.")

    item_mark = "data-ag-voice-pick"
    deadline = time.time() + max(15.0, float(timeout_sec or 30.0))
    _pw_step_asset_scroll(page, reset=True)
    time.sleep(0.35)
    scroll_wraps = 0

    while time.time() < deadline:
        check_abort()
        try:
            res = page.evaluate(
                f"""(args) => {{
                    const r = ({_VOICE_SCAN_JS})(...args);
                    return {{
                        found: r.found,
                        title: r.title,
                        description: r.description,
                        isVoiceList: r.isVoiceList,
                        itemCount: r.itemCount,
                    }};
                }}""",
                [want_voice, item_mark],
            ) or {}
        except Exception as exc:
            if _is_pw_target_closed(exc, page):
                raise RuntimeError(f"Trình duyệt Chrome / tab Google Flow đã bị đóng trong lúc chọn giọng '{want_voice}'.") from exc
            res = {"found": False}

        if res.get("found"):
            matched_title = str(res.get("title") or want_voice)
            matched_desc = str(res.get("description") or "")
            try:
                loc = page.locator(f'[{item_mark}="1"]').first
                before_state = page.evaluate(_ATTACH_STATE_JS) or {}
                before_txt = str(before_state.get("promptText") or "").lower()
                attached = False
                for _ in range(3):
                    check_abort()
                    if loc.count() == 0:
                        break
                    loc.scroll_into_view_if_needed(timeout=4000)
                    page.wait_for_timeout(150)
                    loc.dblclick(timeout=6000)
                    for _chk in range(6):
                        page.wait_for_timeout(250)
                        after_state = page.evaluate(_ATTACH_STATE_JS) or {}
                        after_txt = str(after_state.get("promptText") or "").lower()
                        if (
                            (before_state.get("menuOpen") and not after_state.get("menuOpen"))
                            or after_state.get("selectedCount", 0) > before_state.get("selectedCount", 0)
                            or after_state.get("promptAttachCount", 0) > before_state.get("promptAttachCount", 0)
                            or (matched_title.lower() in after_txt and matched_title.lower() not in before_txt)
                        ):
                            attached = True
                            break
                    if attached:
                        break
                _pw_close_add_menu_if_open(page)
                desc_suffix = f" ({matched_desc})" if matched_desc else ""
                log_progress("CHỌN GIỌNG FLOW", f"Đã vào mục 'Giọng nói' và double-click chọn giọng: {matched_title}{desc_suffix}")
                return matched_title
            except Exception:
                time.sleep(0.35)
            finally:
                try:
                    page.evaluate(f"() => document.querySelectorAll('[{item_mark}]').forEach(n => n.removeAttribute('{item_mark}'))")
                except Exception:
                    pass
            continue

        scrolled = _pw_step_asset_scroll(page, reset=False)
        if not scrolled:
            scroll_wraps += 1
            if scroll_wraps >= 3:
                break
        time.sleep(0.35)

    _pw_close_add_menu_if_open(page)
    raise RuntimeError(f"Không tìm thấy giọng nói '{want_voice}' trong danh sách 'Giọng nói' của Google Flow.")


def _pw_select_asset_by_filename(
    page,
    target_name: str,
    item_sel: str,
    snapshot: dict[str, Any],
    timeout_sec: float,
    check_abort: Callable[[], None],
) -> str:
    _pw_ensure_add_menu_open(page, check_abort)
    if _pw_wait_for_element(page, ASSET_LIST_SEL, "", min(15.0, timeout_sec), check_abort)[1] is None:
        raise RuntimeError("Không thấy danh sách thành phần (flow-add-menu-asset-list) để chọn ảnh.")
    _pw_ensure_all_assets_tab(page, check_abort)

    prev_srcs = list(snapshot.get("srcs") or [])
    had_match = bool(snapshot.get("had_match", False))
    mark_attr = "data-ag-asset-pick"
    start = time.time()
    deadline = start + max(15.0, float(timeout_sec or 45.0))
    _pw_step_asset_scroll(page, reset=True)
    last_scroll_ts = start

    while time.time() < deadline:
        check_abort()
        elapsed = time.time() - start
        allow_existing = (not had_match) or elapsed >= 10.0
        allow_empty_src = (not had_match) and elapsed >= 3.0
        try:
            res = page.evaluate(
                f"""(args) => {{
                    const r = ({_ASSET_SCAN_JS})(...args);
                    return {{ found: r.found, title: r.title, src: r.src, isNew: r.isNew, matchCount: r.matchCount, busyCount: r.busyCount }};
                }}""",
                [target_name, prev_srcs, allow_existing, allow_empty_src, item_sel, mark_attr],
            )
        except Exception as exc:
            if _is_pw_target_closed(exc, page):
                raise RuntimeError("Trình duyệt Chrome / tab Google Flow đã bị đóng hoặc dừng đột ngột trong lúc chọn ảnh đã tải lên.") from exc
            res = {"found": False}

        if res.get("found"):
            matched_title = str(res.get("title") or target_name)
            try:
                loc = page.locator(f'[{mark_attr}="1"]').first
                before_state = page.evaluate(_ATTACH_STATE_JS)
                for _ in range(3):
                    check_abort()
                    if loc.count() == 0:
                        break
                    loc.scroll_into_view_if_needed(timeout=4000)
                    page.wait_for_timeout(150)
                    loc.dblclick(timeout=6000)
                    for _chk in range(6):
                        page.wait_for_timeout(250)
                        after_state = page.evaluate(_ATTACH_STATE_JS)
                        if (
                            (before_state.get("menuOpen") and not after_state.get("menuOpen"))
                            or after_state.get("selectedCount", 0) > before_state.get("selectedCount", 0)
                            or after_state.get("promptAttachCount", 0) > before_state.get("promptAttachCount", 0)
                            or (before_state.get("genDisabled") is True and after_state.get("genDisabled") is False)
                        ):
                            return matched_title
                # After 3 clean double-clicks on the matched asset, return cleanly if still matched
                return matched_title
            except Exception:
                time.sleep(0.4)
            finally:
                try:
                    page.evaluate(f"() => document.querySelectorAll('[{mark_attr}]').forEach(n => n.removeAttribute('{mark_attr}'))")
                except Exception:
                    pass
            continue

        if elapsed >= 4.0 and (time.time() - last_scroll_ts) >= 1.2:
            _pw_step_asset_scroll(page, reset=False)
            last_scroll_ts = time.time()
        time.sleep(0.5)

    raise RuntimeError(f"Hết {int(timeout_sec)}s không tìm thấy ảnh '{target_name}' trong danh sách thành phần.")


def _pw_select_generated_asset(
    page,
    *,
    target_src: str,
    target_label: str,
    prev_ids: set[str],
    uploaded_names: list[str],
    item_sel: str,
    timeout_sec: float,
    check_abort: Callable[[], None],
) -> tuple[str, str]:
    """Select the freshly AI-generated image directly from Flow's add-menu asset list without re-uploading."""
    _pw_ensure_add_menu_open(page, check_abort)
    if _pw_wait_for_element(page, ASSET_LIST_SEL, "", min(15.0, timeout_sec), check_abort)[1] is None:
        raise RuntimeError("Không thấy danh sách thành phần (flow-add-menu-asset-list) để chọn ảnh AI vừa tạo.")
    _pw_ensure_all_assets_tab(page, check_abort)

    mark_attr = "data-ag-gen-pick"
    start = time.time()
    deadline = start + max(15.0, float(timeout_sec or 45.0))
    _pw_step_asset_scroll(page, reset=True)
    last_scroll_ts = start

    while time.time() < deadline:
        check_abort()
        elapsed = time.time() - start
        allow_fallback = elapsed >= 3.0
        try:
            res = page.evaluate(
                f"""(args) => {{
                    const r = ({_GEN_ASSET_SCAN_JS})(...args);
                    return {{ found: r.found, title: r.title, src: r.src, matchBy: r.matchBy, busyCount: r.busyCount, total: r.total }};
                }}""",
                [target_src, target_label, list(prev_ids), list(uploaded_names), allow_fallback, item_sel, mark_attr],
            )
        except Exception as exc:
            if _is_pw_target_closed(exc, page):
                raise RuntimeError("Trình duyệt Chrome / tab Google Flow đã bị đóng hoặc dừng đột ngột trong lúc chọn ảnh AI vừa tạo.") from exc
            res = {"found": False}

        if isinstance(res, dict) and res.get("found"):
            matched_title = str(res.get("title") or target_label or "ảnh AI mới nhất")
            match_by = str(res.get("matchBy") or "match")
            try:
                loc = page.locator(f'[{mark_attr}="1"]').first
                before_state = page.evaluate(_ATTACH_STATE_JS)
                for _ in range(3):
                    check_abort()
                    if loc.count() == 0:
                        break
                    loc.scroll_into_view_if_needed(timeout=4000)
                    page.wait_for_timeout(150)
                    loc.dblclick(timeout=6000)
                    for _chk in range(6):
                        page.wait_for_timeout(250)
                        after_state = page.evaluate(_ATTACH_STATE_JS)
                        if (
                            (before_state.get("menuOpen") and not after_state.get("menuOpen"))
                            or after_state.get("selectedCount", 0) > before_state.get("selectedCount", 0)
                            or after_state.get("promptAttachCount", 0) > before_state.get("promptAttachCount", 0)
                            or (before_state.get("genDisabled") is True and after_state.get("genDisabled") is False)
                        ):
                            return matched_title, match_by
                return matched_title, match_by
            except Exception as exc_c:
                if _is_pw_target_closed(exc_c, page):
                    raise RuntimeError("Trình duyệt Chrome / tab Google Flow đã bị đóng hoặc dừng đột ngột trong lúc chọn ảnh AI vừa tạo.") from exc_c
                time.sleep(0.4)
            finally:
                try:
                    page.evaluate(f"() => document.querySelectorAll('[{mark_attr}]').forEach(n => n.removeAttribute('{mark_attr}'))")
                except Exception:
                    pass
            continue

        if elapsed >= 4.0 and (time.time() - last_scroll_ts) >= 1.2:
            _pw_step_asset_scroll(page, reset=False)
            last_scroll_ts = time.time()
        time.sleep(0.5)

    hint = target_label or target_src[:48] or "ảnh AI mới nhất"
    raise RuntimeError(f"Hết {int(timeout_sec)}s không tìm thấy ảnh AI vừa tạo ('{hint}') trong danh sách thành phần.")


def _pw_scroll_grid_top(page) -> bool:
    try:
        return bool(
            page.evaluate(
                "(sel) => { const vp = document.querySelector(sel); if (vp && vp.scrollTop > 4) { vp.scrollTop = 0; return true; } return false; }",
                RESULT_GRID_VIEWPORT_SEL,
            )
        )
    except Exception:
        return False


def _pw_collect_grid_media_ids(page, media_kind: str = "all") -> set[str]:
    try:
        if _pw_scroll_grid_top(page):
            page.wait_for_timeout(180)
        vals = page.evaluate(_COLLECT_GRID_MEDIA_IDS_JS, media_kind) or []
        return {str(v) for v in vals if v}
    except Exception:
        return set()


def _compute_error_baseline(
    *,
    count: int,
    baseline: int,
    initial_count: int,
    retries: int,
    has_busy: bool,
    last_retry_ts: float,
    now_ts: float,
) -> int:
    if count < baseline:
        return count
    if (
        retries > 0
        and not has_busy
        and count > initial_count
        and last_retry_ts > 0.0
        and (now_ts - last_retry_ts) >= 8.0
    ):
        return initial_count
    return baseline


def _pw_scan_result_error(page, media_kind: str, mark_tile: str = "", mark_btn: str = "") -> dict[str, Any]:
    try:
        res = page.evaluate(
            f"""([kind, mt, mb]) => {{
                const r = ({_RESULT_ERROR_SCAN_JS})(kind, mt, mb) || {{}};
                return {{
                    count: Number(r.count || 0),
                    hasBusy: Boolean(r.hasBusy),
                    found: Boolean(r.found),
                    hasRetryBtn: Boolean(r.hasRetryBtn),
                    retryDisabled: Boolean(r.retryDisabled),
                    title: String(r.title || ''),
                    message: String(r.message || ''),
                    fullText: String(r.fullText || ''),
                }};
            }}""",
            [media_kind, mark_tile, mark_btn],
        )
        return dict(res) if isinstance(res, dict) else {}
    except Exception:
        return {}


def _pw_count_result_errors(page, media_kind: str) -> int:
    return int(_pw_scan_result_error(page, media_kind).get("count") or 0)


def _pw_handle_result_error(
    page,
    *,
    media_kind: str,
    initial_count: int,
    baseline: int,
    retries: int,
    max_retries: int,
    last_retry_ts: float,
    step_delay_sec: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> tuple[bool, int, int, float]:
    tile_mark = "data-ag-err-tile"
    btn_mark = "data-ag-err-retry"
    try:
        res = _pw_scan_result_error(page, media_kind, tile_mark, btn_mark)
        count = int(res.get("count") or 0)
        has_busy = bool(res.get("hasBusy"))
        now_ts = time.time()
        next_baseline = _compute_error_baseline(
            count=count,
            baseline=baseline,
            initial_count=initial_count,
            retries=retries,
            has_busy=has_busy,
            last_retry_ts=last_retry_ts,
            now_ts=now_ts,
        )
        if not res.get("found") or count <= next_baseline:
            return False, next_baseline, retries, last_retry_ts

        kind_vi = "video" if media_kind == "video" else "ảnh"
        err_text = str(res.get("fullText") or res.get("message") or res.get("title") or "Không thành công").strip()
        if _is_non_retryable_flow_error(err_text):
            raise RuntimeError(
                f"Google Flow dừng do cảnh báo/chặn (không tự thử lại): {err_text}"
            )
        if max_retries <= 0 or retries >= max_retries:
            raise RuntimeError(
                f"Google Flow báo lỗi tạo {kind_vi} (đã thử lại {retries}/{max_retries} lần): {err_text}"
            )
        if not res.get("hasRetryBtn") or res.get("retryDisabled"):
            raise RuntimeError(
                f"Google Flow báo lỗi tạo {kind_vi} (không có nút Thử lại khả dụng): {err_text}"
            )

        next_retries = retries + 1
        log_progress(
            "THỬ LẠI FLOW",
            f"Kết quả tạo {kind_vi} báo lỗi tạm thời ({err_text[:120]}) — hover và bấm 'Thử lại' ({next_retries}/{max_retries})...",
        )
        tile_loc = page.locator(f'[{tile_mark}="1"]').first
        if tile_loc.count() > 0:
            try:
                tile_loc.scroll_into_view_if_needed(timeout=4000)
                tile_loc.hover(timeout=4000)
                page.wait_for_timeout(250)
            except Exception:
                pass
        if not _pw_click_marked(page, btn_mark, timeout_ms=5000):
            raise RuntimeError(
                f"Không thể bấm nút 'Thử lại' trên ô lỗi tạo {kind_vi}: {err_text}"
            )
        if step_delay_sec > 0:
            _hold(step_delay_sec, check_abort)
        return True, max(next_baseline, count), next_retries, time.time()
    finally:
        _pw_clear_mark(page, tile_mark)
        _pw_clear_mark(page, btn_mark)


def _pw_wait_and_download_image(
    page,
    *,
    tile_sel: str,
    prev_ids: set[str],
    uploaded_names: list[str],
    download_dir: str,
    timeout_sec: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
    prev_error_count: int = 0,
    max_error_retries: int = DEFAULT_MAX_ERROR_RETRIES,
    step_delay_sec: float = DEFAULT_STEP_DELAY_SEC,
    skip_download: bool = False,
    meta_out: dict[str, str] | None = None,
) -> tuple[str, str]:
    mark_attr = "data-ag-res-tile"
    start = time.time()
    win_sec = max(20.0, float(timeout_sec or 180.0))
    deadline = start + win_sec
    last_log = start
    init_err_count = max(0, int(prev_error_count or 0))
    err_baseline = init_err_count
    err_retries = 0
    last_retry_ts = 0.0
    _pw_scroll_grid_top(page)

    while time.time() < deadline:
        check_abort()
        elapsed = time.time() - start
        if elapsed - (last_log - start) >= 15.0:
            log_progress("CHỜ ẢNH AI", f"Đang chờ ảnh mới tạo xong... ({int(elapsed)}s/{int(timeout_sec)}s)")
            last_log = time.time()
        try:
            res = page.evaluate(
                f"""(args) => {{
                    const r = ({_RESULT_IMAGE_SCAN_JS})(...args);
                    return {{ found: r.found, mediaId: r.mediaId, src: r.src, label: r.label, hasBatchDl: r.hasBatchDl }};
                }}""",
                [list(prev_ids), list(uploaded_names), tile_sel, mark_attr],
            )
        except Exception as exc:
            if _is_pw_target_closed(exc, page):
                raise RuntimeError("Trình duyệt Chrome / tab Google Flow đã bị đóng hoặc dừng đột ngột trong lúc chờ tải ảnh.") from exc
            res = {"found": False}

        if not res.get("found"):
            retried, err_baseline, err_retries, last_retry_ts = _pw_handle_result_error(
                page,
                media_kind="image",
                initial_count=init_err_count,
                baseline=err_baseline,
                retries=err_retries,
                max_retries=max_error_retries,
                last_retry_ts=last_retry_ts,
                step_delay_sec=step_delay_sec,
                log_progress=log_progress,
                check_abort=check_abort,
            )
            if retried:
                deadline = time.time() + win_sec
                continue
            _pw_scroll_grid_top(page)
            time.sleep(1.0)
            continue

        media_id = str(res.get("mediaId") or "")
        src = str(res.get("src") or "")
        label = str(res.get("label") or "").strip()
        if meta_out is not None:
            meta_out.update({
                "media_id": media_id,
                "src": src,
                "norm_src": _norm_asb_url(src),
                "label": label,
                "key": media_id or src,
            })
        if skip_download:
            _pw_clear_mark(page, mark_attr)
            lbl_note = f", '{label[:40]}'" if label else ""
            log_progress(
                "CHỜ ẢNH AI",
                f"Phát hiện ảnh AI mới (id={media_id[:8] or 'n/a'}{lbl_note}) — dùng trực tiếp trên Flow (không tải về/upload lại).",
            )
            return "", (media_id or src)
        log_progress("TẢI ẢNH AI", f"Phát hiện ảnh mới (id={media_id[:8] or 'n/a'}), đang tải bản gốc...")
        saved_path = ""
        # Primary: fetch full-resolution authenticated URL (=s0 then original src) directly
        # without clicking tiny Grid tiles (avoids accidentally opening lightbox or leaving menu backdrops open).
        if src:
            for cand_url in _full_res_asb_candidates(src):
                try:
                    resp = page.context.request.get(cand_url, timeout=30000)
                    if resp.ok:
                        raw = resp.body()
                        ext = _detect_image_ext(raw)
                        if ext and len(raw) > 2000:
                            dest = _build_gen_image_path(download_dir, ext)
                            with open(dest, "wb") as f:
                                f.write(raw)
                            saved_path = dest
                            break
                except Exception:
                    continue

        # Fallback: hover tile and click Flow's own download button (without blind force-click onto narrow tiles)
        if not saved_path:
            captured: list[Any] = []

            def _on_dl(dl) -> None:
                captured.append(dl)

            page.on("download", _on_dl)
            try:
                tile_loc = page.locator(f'[{mark_attr}="1"]').first
                if tile_loc.count() > 0:
                    tile_loc.scroll_into_view_if_needed(timeout=4000)
                    try:
                        tile_loc.hover(timeout=4000)
                    except Exception:
                        pass
                    page.wait_for_timeout(250)
                    dl_btn = tile_loc.locator(RESULT_IMG_DL_BTN_SEL).first
                    if dl_btn.count() > 0:
                        try:
                            dl_btn.click(timeout=4000)
                        except Exception:
                            try:
                                dl_btn.dispatch_event("click")
                            except Exception:
                                pass
                        for _ in range(6):
                            if captured:
                                break
                            page.wait_for_timeout(250)
                        menu_clicked = False
                        if not captured:
                            menu_item = page.locator(MENU_ITEM_SEL).first
                            try:
                                if menu_item.count() > 0 and menu_item.is_visible():
                                    menu_item.click(timeout=4000)
                                    menu_clicked = True
                            except Exception:
                                pass
                        dl_wait = time.time() + (22.0 if menu_clicked else 12.0)
                        while not captured and time.time() < dl_wait:
                            check_abort()
                            page.wait_for_timeout(300)
                    if not captured and res.get("hasBatchDl"):
                        batch_btn = tile_loc.locator('xpath=ancestor::div[contains(@class,"batch-container")][1]').locator(RESULT_BATCH_DL_BTN_SEL).first
                        try:
                            if batch_btn.count() > 0:
                                batch_btn.dispatch_event("click")
                                dl_wait2 = time.time() + 14.0
                                while not captured and time.time() < dl_wait2:
                                    check_abort()
                                    page.wait_for_timeout(300)
                        except Exception:
                            pass
                if captured:
                    dl_obj = captured[-1]
                    ext = os.path.splitext(dl_obj.suggested_filename or "")[1] or ".png"
                    dest = _build_gen_image_path(download_dir, ext)
                    dl_obj.save_as(dest)
                    if os.path.exists(dest) and os.path.getsize(dest) > 2000:
                        saved_path = dest
            except Exception:
                pass
            finally:
                try:
                    page.remove_listener("download", _on_dl)
                except Exception:
                    pass
                _pw_dismiss_stray_overlays(page)

        if not saved_path:
            try:
                img_loc = page.locator(f'[{mark_attr}="1"] flow-image-tile img').first
                if img_loc.count() > 0:
                    dest = _build_gen_image_path(download_dir, ".png")
                    img_loc.screenshot(path=dest, timeout=15000)
                    if os.path.exists(dest) and os.path.getsize(dest) > 2000:
                        saved_path = dest
            except Exception:
                pass

        try:
            page.evaluate(f"() => document.querySelectorAll('[{mark_attr}]').forEach(n => n.removeAttribute('{mark_attr}'))")
        except Exception:
            pass

        if saved_path:
            return saved_path, (media_id or src)
        time.sleep(1.5)

    raise RuntimeError(f"Hết {int(timeout_sec)}s chưa thấy ảnh AI mới tạo xong trong khu vực kết quả.")


def _pw_resolve_video_hover_loc(tile_loc):
    for sel in (
        "flow-video-tile > div.container.fluid",
        "flow-video-tile div.container.fluid",
        "div.container.fluid",
        "flow-video-tile",
    ):
        try:
            sub = tile_loc.locator(sel).first
            if sub.count() > 0:
                return sub
        except Exception:
            continue
    return tile_loc


def _pw_hover_video_container(page, tile_loc, closed_msg: str, *, wait_ms: int = 350):
    hover_loc = _pw_resolve_video_hover_loc(tile_loc)
    scrolled = False
    if hasattr(hover_loc, "evaluate"):
        try:
            hover_loc.evaluate("el => el.scrollIntoView({block: 'center', inline: 'nearest'})")
            scrolled = True
        except Exception as exc:
            if _is_pw_target_closed(exc, page):
                raise RuntimeError(closed_msg) from exc
    if not scrolled:
        try:
            hover_loc.scroll_into_view_if_needed(timeout=4000)
        except Exception as exc:
            if _is_pw_target_closed(exc, page):
                raise RuntimeError(closed_msg) from exc
    hovered = False
    try:
        hover_loc.hover(timeout=4000)
        hovered = True
    except Exception as exc:
        if _is_pw_target_closed(exc, page):
            raise RuntimeError(closed_msg) from exc
        try:
            box = hover_loc.bounding_box(timeout=2000) if hasattr(hover_loc, "bounding_box") else None
            if box and box.get("width", 0) > 0 and box.get("height", 0) > 0 and hasattr(page, "mouse"):
                page.mouse.move(box["x"] + box["width"] / 2.0, box["y"] + box["height"] / 2.0, steps=6)
                hovered = True
        except Exception as exc2:
            if _is_pw_target_closed(exc2, page):
                raise RuntimeError(closed_msg) from exc2
    if wait_ms > 0:
        page.wait_for_timeout(wait_ms)
    return hover_loc, hovered


@dataclass
class _FlowVideoTarget:
    # The grid thumbnail, preview and editor player can have different URLs.
    grid_key: str = ""
    edit_path: str = ""
    player_id: str = ""
    width: int = 0
    height: int = 0
    duration: float = 0.0


def _player_identity(url: str) -> str:
    parts = urlsplit(url)
    if parts.hostname == "flow-content.google" and parts.path.startswith("/video/"):
        return parts.path
    return _norm_asb_url(url)


def _validate_flow_mp4(path: str, target: _FlowVideoTarget) -> tuple[bool, str]:
    """Check the actual video stream and decode to EOF before publishing a clip."""
    if _is_valid_video_file(path) != ".mp4":
        return False, "file rỗng hoặc không phải MP4"
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "V:0", "-show_entries",
             "stream=width,height,duration:format=duration", "-of", "json", path],
            capture_output=True, text=True, check=True, timeout=15,
        )
        info = json.loads(probe.stdout)
        video = info["streams"][0]
        w, h = int(video["width"]), int(video["height"])
        duration = float(video.get("duration") or info["format"]["duration"])
        if min(w, h) < 720 or w < target.width or h < target.height:
            return False, f"độ phân giải thấp hơn yêu cầu ({w}x{h})"
        if not math.isfinite(duration) or duration <= 0:
            return False, "thời lượng không hợp lệ"
        if target.duration and abs(duration - target.duration) > 0.35:
            return False, f"thời lượng {duration:.2f}s khác trình phát {target.duration:.2f}s"
        decode = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-progress", "pipe:1",
             "-i", path, "-map", "0:V:0", "-map", "0:a?", "-f", "null", "-"],
            capture_output=True, text=True, check=True, timeout=90,
        )
        frames = re.findall(r"^frame=\s*(\d+)", decode.stdout, re.M)
        if not frames or int(frames[-1]) < 1 or decode.stderr.strip():
            return False, "không giải mã được toàn bộ video"
        return True, f"{w}x{h}, {duration:.2f}s, {frames[-1]} frame"
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, IndexError) as exc:
        return False, f"kiểm tra FFprobe/FFmpeg thất bại ({type(exc).__name__})"


def _publish_flow_mp4(candidate, save_path, target, method, log_progress, check_abort) -> bool:
    check_abort()
    valid, detail = _validate_flow_mp4(candidate, target)
    check_abort()
    if not valid:
        log_progress("TẢI VIDEO AI", f"Bỏ qua bản {method}: {detail}.")
        return False
    os.replace(candidate, save_path)
    log_progress("TẢI VIDEO AI", f"Đã lưu MP4 {method} ({detail}): {os.path.basename(save_path)}")
    return True


def _pw_player_snapshot(page, *, detail: bool, check_abort) -> dict[str, Any]:
    """Only accept a visible detail player, or the specifically marked grid tile."""
    deadline = time.monotonic() + 4
    while True:
        check_abort()
        result = page.evaluate(
            """detail => {
                const players = [...document.querySelectorAll('video')].filter(v => {
                    const r = v.getBoundingClientRect();
                    if (!r.width || !r.height || getComputedStyle(v).visibility === 'hidden') return false;
                    return detail ? !v.closest('flow-grid-tile-container,flow-video-tile')
                                  : !!v.closest('[data-ag-res-vid="1"]');
                });
                if (players.length !== 1) return {count: players.length};
                const v = players[0];
                return {count: 1, url: v.currentSrc || v.src || v.querySelector('source')?.src || '',
                        width: v.videoWidth, height: v.videoHeight,
                        duration: Number.isFinite(v.duration) ? v.duration : 0};
            }""",
            detail,
        )
        if result.get("url") and result.get("width") and result.get("duration"):
            return result
        if time.monotonic() >= deadline:
            return result
        page.wait_for_timeout(150)


def _pw_try_player_mp4(page, player, target, save_path, fetch_fn, log_progress, check_abort):
    url = player.get("url") or ""
    if not url or not player.get("duration") or not player.get("width"):
        return False
    check_abort()
    with tempfile.TemporaryDirectory(prefix=".flow-player-", dir=os.path.dirname(os.path.abspath(save_path))) as tmp:
        candidate, reason = _pw_fetch_video_direct(page, url, os.path.join(tmp, "clip.mp4"), fetch_fn)
        if candidate:
            return _publish_flow_mp4(candidate, save_path, target, "từ trình phát", log_progress, check_abort)
        log_progress("TẢI VIDEO AI", f"Không tải được từ trình phát ({reason or 'không có dữ liệu'}).")
        return False


def _pw_save_button_download(page, button, target, save_path, log_progress, check_abort):
    """Accept only the current page's download event, never a file from a shared folder."""
    captured = []
    menu_clicked = False
    tracker = _FlowSnackbarTracker()

    def read_snackbars():
        return page.evaluate(_READ_FLOW_SNACKBAR_JS) or []

    def on_download(download):
        captured.append(download)

    tracker.snapshot_initial(read_snackbars())
    page.on("download", on_download)
    try:
        check_abort()
        button.click(timeout=5000)
        start = time.monotonic()
        next_menu = start
        while not captured:
            check_abort()
            now = time.monotonic()
            if _is_pw_target_closed(None, page):
                raise RuntimeError(_PW_CLOSED_MSG)
            if not menu_clicked and now >= next_menu:
                next_menu = now + 0.5
                label = page.evaluate(
                    f"""sel => {{
                        const item = ({_PICK_VIDEO_MENU_ITEM_JS})(sel);
                        if (!item) return '';
                        const text = (item.innerText || item.textContent || '').normalize('NFC');
                        if (/upscal|tăng độ phân giải|credits?|tín dụng/i.test(text)) return '';
                        item.setAttribute('data-ag-dl-menu','1');
                        return text;
                    }}""",
                    MENU_ITEM_SEL,
                )
                if label and not captured:
                    page.locator('[data-ag-dl-menu="1"]').click(timeout=4000)
                    menu_clicked = True
                    log_progress("TẢI VIDEO AI", f"Đã chọn mục tải: {label.strip()[:60]}")
            if captured:
                break
            _poll_flow_snackbar_with_log(tracker, read_snackbars, log_progress, waited_sec=now - start)
            limit = FLOW_VIDEO_DL_MENU_WAIT_SEC if menu_clicked else FLOW_VIDEO_DL_BASE_WAIT_SEC
            if tracker.is_recently_busy(time.time()):
                limit = FLOW_VIDEO_DL_MAX_WAIT_SEC
            if tracker.error or now - start >= limit:
                raise RuntimeError("Flow không trả file qua nút tải. Không gửi lại prompt.")
            page.wait_for_timeout(250)

        # Save immediately: querying the DOM here can lose the download on tab close.
        with tempfile.TemporaryDirectory(prefix=".flow-button-", dir=os.path.dirname(os.path.abspath(save_path))) as tmp:
            candidate = os.path.join(tmp, "clip.mp4")
            try:
                captured[0].save_as(candidate)
            except Exception as exc:
                # Chrome can exit between the final write and Playwright's acknowledgement.
                if not _is_pw_target_closed(exc, page) or not os.path.isfile(candidate):
                    raise
                if not _publish_flow_mp4(candidate, save_path, target, "khôi phục từ nút Download", log_progress, check_abort):
                    raise
                return
            if not _publish_flow_mp4(candidate, save_path, target, "từ nút Download", log_progress, check_abort):
                raise RuntimeError("File từ nút Download không đạt kiểm tra video.")
    finally:
        try:
            page.remove_listener("download", on_download)
        except Exception:
            pass
        _pw_clear_mark(page, "data-ag-dl-menu")
        log_progress("TẢI VIDEO AI", f"Download: menu={int(menu_clicked)}, dl_event={len(captured)}.")


def _pw_detail_download_button(page):
    found = page.evaluate(
        f"""sel => {{
            const el = ({_FIND_DETAIL_VID_DL_BTN_JS})(sel);
            if (!el) return false;
            el.setAttribute('data-ag-detail-dl', '1');
            return true;
        }}""",
        DETAIL_VID_DL_BTN_SEL,
    )
    return page.locator('[data-ag-detail-dl="1"]').first if found else None


def _bind_flow_player(target, player, edit_path, previous):
    if player.get("count", 0) > 1:
        raise RuntimeError("Có nhiều trình phát cùng hiển thị, chưa xác định được đúng clip.")
    url = player.get("url") or ""
    identity = _player_identity(url)
    if target.edit_path and edit_path != target.edit_path:
        raise RuntimeError("Trang chi tiết đã đổi video. Dừng để tránh lấy nhầm.")
    if identity and identity in previous:
        raise RuntimeError("Trình phát đang mở video đã tải ở cảnh trước.")
    if target.player_id and identity and target.player_id != identity:
        raise RuntimeError("ID video khác với lần tải trước.")
    target.edit_path = edit_path
    if identity and not url.startswith("blob:"):
        target.player_id = identity
    target.width = player.get("width") or target.width
    target.height = player.get("height") or target.height
    target.duration = player.get("duration") or target.duration


def _pw_download_selected(page, tile, hover, target, previous, save_path, fetch_fn,
                          log_progress, check_abort, *, has_batch_download):
    stage = "mở chi tiết"
    events = []
    ctx = page.context
    listeners = [
        (page, "crash", lambda *_: events.append("page_crash")),
        (page, "close", lambda *_: events.append("page_close")),
        (ctx, "close", lambda *_: events.append("context_close")),
    ]
    if ctx.browser:
        listeners.append((ctx.browser, "disconnected", lambda *_: events.append("browser_disconnected")))
    project_url = page.url
    in_detail = False
    try:
        for obj, event, fn in listeners:
            obj.on(event, fn)
        for attempt in range(2):
            check_abort()
            try:
                if attempt:
                    tile.locator("flow-video-tile video, flow-video-tile img.thumbnail").first.click(
                        timeout=3000, force=True,
                    )
                else:
                    hover.click(timeout=4000)
            except Exception as exc:
                if _is_pw_target_closed(exc, page):
                    raise
            for _ in range(16):
                check_abort()
                if (page.locator(DETAIL_BACK_BTN_SEL).first.is_visible()
                        or _pw_detail_download_button(page) is not None):
                    in_detail = True
                    break
                page.wait_for_timeout(250)
            if in_detail:
                break

        stage = "đọc trình phát"
        player = _pw_player_snapshot(page, detail=in_detail, check_abort=check_abort)
        edit_path = urlsplit(page.url).path if in_detail else ""
        _bind_flow_player(target, player, edit_path, previous)
        stage = "tải từ trình phát"
        if _pw_try_player_mp4(page, player, target, save_path, fetch_fn, log_progress, check_abort):
            return player["url"]

        stage = "nút Download"
        log_progress("TẢI VIDEO AI", "Chuyển sang nút Download của video đã chọn.")
        if in_detail:
            if urlsplit(page.url).path != edit_path:
                raise RuntimeError("Trang chi tiết đã thay đổi trước khi bấm tải.")
            button = _pw_detail_download_button(page)
        else:
            button = tile.locator(RESULT_VID_DL_BTN_SEL).first
            if not button.count() and has_batch_download:
                batch = tile.locator('xpath=ancestor::div[contains(@class,"batch-container")][1]')
                button = batch.locator(RESULT_BATCH_DL_BTN_SEL).first
        if button is None or not button.count():
            raise RuntimeError("Không tìm thấy nút Download trên video đã chọn.")
        _pw_save_button_download(page, button, target, save_path, log_progress, check_abort)
        return player.get("url") or ""
    except Exception as exc:
        if str(exc) == "USER_CANCEL":
            raise
        if events or _is_pw_target_closed(exc, page):
            detail = ", ".join(events) or "target_closed"
            log_progress("TẢI VIDEO AI", f"Chrome gián đoạn ở bước {stage}: {detail}, {type(exc).__name__}.")
            raise RuntimeError(_PW_CLOSED_MSG) from exc
        raise
    finally:
        for obj, event, fn in listeners:
            try:
                obj.remove_listener(event, fn)
            except Exception:
                pass
        if not _is_pw_target_closed(None, page):
            _pw_clear_mark(page, "data-ag-detail-dl")
            try:
                _pw_dismiss_stray_overlays(page)
                if in_detail and urlsplit(page.url).path != urlsplit(project_url).path:
                    back = page.locator(DETAIL_BACK_BTN_SEL).first
                    if back.is_visible():
                        back.click(timeout=4000)
                        page.wait_for_url(project_url, timeout=4000)
                    else:
                        page.goto(project_url, wait_until="domcontentloaded", timeout=15000)
            except Exception as exc:
                if urlsplit(page.url).path != urlsplit(project_url).path:
                    log_progress("TẢI VIDEO AI", f"Chưa quay lại được lưới video ({type(exc).__name__}).")


def _pw_wait_and_download_video(
    page,
    *,
    tile_sel: str,
    prev_ids: set[str],
    save_path: str,
    timeout_sec: float,
    download_video_fetch_fn,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
    prev_error_count: int = 0,
    max_error_retries: int = DEFAULT_MAX_ERROR_RETRIES,
    step_delay_sec: float = DEFAULT_STEP_DELAY_SEC,
    download_dir: str = "",
    session=None,
) -> tuple[str, list[str]]:
    # Recovery runs this step only. Never replay the workflow that submitted the prompt.
    target = _FlowVideoTarget()
    project_url = str(getattr(page, "url", "") or "")
    for attempt in range(2):
        check_abort()
        try:
            result = _pw_download_attempt(
                page, target=target, tile_sel=tile_sel, prev_ids=prev_ids, save_path=save_path,
                timeout_sec=min(timeout_sec or 60, 60) if attempt else timeout_sec,
                download_video_fetch_fn=download_video_fetch_fn, log_progress=log_progress,
                check_abort=check_abort, prev_error_count=prev_error_count,
                max_error_retries=0 if attempt else max_error_retries, step_delay_sec=step_delay_sec,
            )
        except Exception as exc:
            if str(exc) == "USER_CANCEL":
                raise
            if not (_is_pw_target_closed(exc, page) or str(exc).startswith(_PW_CLOSED_MSG)):
                raise
            log_progress("TẢI VIDEO AI", f"Phiên Chrome đóng khi tải ({type(exc).__name__}, lần {attempt + 1}).")
            if attempt or session is None or "/project/" not in project_url:
                raise
            check_abort()
            log_progress("TẢI VIDEO AI", "Mở lại profile Chrome và dự án để tải tiếp, không gửi lại prompt.")
            page = _pw_reopen_project(session, project_url)
        else:
            if _is_pw_target_closed(None, page):
                log_progress("TẢI VIDEO AI", "Chrome đóng sau khi đã lưu MP4 hợp lệ. Giữ file, không tải lại.")
            return result
    raise RuntimeError("Không khôi phục được phiên tải Google Flow.")


_PW_CLOSED_MSG = "Trình duyệt Chrome / tab Google Flow đã bị đóng hoặc dừng đột ngột trong lúc chờ tải video."


def _pw_reopen_project(session, project_url):
    session.close()
    page = session.ensure_open()
    page.goto(project_url, wait_until="domcontentloaded", timeout=35000)
    expected = urlsplit(project_url)
    actual = urlsplit(page.url)
    if actual.netloc != expected.netloc or actual.path.rstrip("/") != expected.path.rstrip("/"):
        raise RuntimeError("Không mở lại được đúng dự án Google Flow.")
    session.loaded_url = page.url
    return page


def _pw_download_attempt(
    page,
    *,
    tile_sel: str,
    prev_ids: set[str],
    save_path: str,
    timeout_sec: float,
    download_video_fetch_fn,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
    prev_error_count: int = 0,
    max_error_retries: int = DEFAULT_MAX_ERROR_RETRIES,
    step_delay_sec: float = DEFAULT_STEP_DELAY_SEC,
    target: _FlowVideoTarget,
) -> tuple[str, list[str]]:
    mark_attr = "data-ag-res-vid"
    closed_msg = _PW_CLOSED_MSG
    os.makedirs(os.path.dirname(os.path.abspath(save_path)), exist_ok=True)
    previous = {_player_identity(v) for v in prev_ids if v}

    start = time.time()
    win_sec = max(30.0, float(timeout_sec or 600.0))
    deadline = start + win_sec
    last_log = start
    init_err_count = max(0, int(prev_error_count or 0))
    err_baseline = init_err_count
    err_retries = 0
    last_retry_ts = 0.0
    last_wake_ts = 0.0
    last_diag: dict[str, Any] = {}
    last_scan_err = ""
    _pw_scroll_grid_top(page)

    while time.time() < deadline:
        check_abort()
        if _is_pw_target_closed(None, page):
            raise RuntimeError(closed_msg)
        elapsed = time.time() - start
        if elapsed - (last_log - start) >= 20.0:
            if last_scan_err:
                diag_note = f" [scan_err: {last_scan_err}]"
            elif last_diag:
                diag_note = f" [{last_diag}]"
            else:
                diag_note = ""
            log_progress("CHỜ VIDEO AI", f"Đang chờ video mới tạo xong... ({int(elapsed)}s/{int(timeout_sec)}s){diag_note}")
            last_log = time.time()
        try:
            res = page.evaluate(
                f"""(args) => {{
                    const r = ({_RESULT_VIDEO_SCAN_JS})(...args);
                    return {{ found: r.found, hasWake: r.hasWake, key: r.key, thumbSrc: r.thumbSrc, vidSrc: r.vidSrc, label: r.label, hasBatchDl: r.hasBatchDl, diag: r.diag }};
                }}""",
                [list(prev_ids), tile_sel, mark_attr, target.grid_key, True],
            )
            last_scan_err = ""
        except Exception as exc:
            if _is_pw_target_closed(exc, page):
                raise RuntimeError(closed_msg) from exc
            last_scan_err = f"{type(exc).__name__}: {str(exc)[:100]}"
            res = {"found": False}
        if not isinstance(res, dict):
            res = {"found": False}
        if isinstance(res.get("diag"), dict):
            last_diag = res["diag"]

        if not res.get("found"):
            if res.get("hasWake") and (time.time() - last_wake_ts) >= 5.0:
                last_wake_ts = time.time()
                try:
                    wloc = page.locator(f'[{mark_attr}="wake"]').first
                    if wloc.count() > 0:
                        _pw_hover_video_container(page, wloc, closed_msg, wait_ms=450)
                except Exception as exc:
                    if _is_pw_target_closed(exc, page):
                        raise RuntimeError(closed_msg) from exc
                if not _is_pw_target_closed(None, page):
                    _pw_clear_mark(page, mark_attr)
                continue
            if target.grid_key:
                # A completed clip was already selected. Do not retry generation.
                page.wait_for_timeout(500)
                continue
            retried, err_baseline, err_retries, last_retry_ts = _pw_handle_result_error(
                page,
                media_kind="video",
                initial_count=init_err_count,
                baseline=err_baseline,
                retries=err_retries,
                max_retries=max_error_retries,
                last_retry_ts=last_retry_ts,
                step_delay_sec=step_delay_sec,
                log_progress=log_progress,
                check_abort=check_abort,
            )
            if retried:
                deadline = time.time() + win_sec
                continue
            if _is_pw_target_closed(None, page):
                raise RuntimeError(closed_msg)
            _pw_scroll_grid_top(page)
            time.sleep(1.5)
            continue

        target.grid_key = target.grid_key or _norm_asb_url(res.get("key") or "")
        if not target.grid_key:
            raise RuntimeError("Thiếu mã video trên lưới Flow.")
        label = str(res.get("label") or "video mới")[:50]
        log_progress("TẢI VIDEO AI", f"Đã chọn video ({label}), đang mở trình phát.")
        tile = page.locator(f'[{mark_attr}="1"]').first
        try:
            hover, _ = _pw_hover_video_container(page, tile, closed_msg)
            current = tile.evaluate(
                """tile => {
                    const vt = tile.querySelector('flow-video-tile') || tile;
                    const v = vt.querySelector('video');
                    const img = vt.querySelector('img.thumbnail, img.fluid-media, img');
                    return [vt.dataset.mediaId, img?.dataset.mediaId, v?.dataset.mediaId,
                            v?.currentSrc || v?.src, img?.currentSrc || img?.src, v?.poster].filter(Boolean);
                }""",
                timeout=4000,
            )
            if target.grid_key not in {_norm_asb_url(v) for v in current}:
                raise RuntimeError("Ô video đã thay đổi trước khi tải. Dừng để tránh lấy nhầm.")
            player_url = _pw_download_selected(
                page, tile, hover, target, previous, save_path, download_video_fetch_fn,
                log_progress, check_abort, has_batch_download=res.get("hasBatchDl", False),
            )
            keys = [target.grid_key, res.get("key"), res.get("thumbSrc"), res.get("vidSrc"), player_url]
            return save_path, list(dict.fromkeys(k for k in keys if k))
        finally:
            if not _is_pw_target_closed(None, page):
                _pw_clear_mark(page, mark_attr)

    if target.grid_key:
        raise RuntimeError("Không tìm lại được đúng clip Flow đã chọn. Không gửi lại prompt.")
    raise RuntimeError(f"Hết thời gian chờ video Flow ({win_sec:g}s). {last_scan_err or last_diag}")


def _pw_fill_prompt(page, el, text_to_fill: str) -> None:
    _pw_close_settings_if_open(page)
    _pw_close_add_menu_if_open(page)
    el.scroll_into_view_if_needed(timeout=4000)
    tag = str(el.evaluate("e => (e.tagName || '').toLowerCase()"))
    is_editable = bool(
        el.evaluate(
            "e => Boolean(e.isContentEditable || e.getAttribute('contenteditable') === 'true' || (e.classList && e.classList.contains('ProseMirror')))"
        )
    )
    if tag in {"textarea", "input"} and not is_editable:
        el.click(timeout=4000)
        el.fill(text_to_fill)
        return

    el.click(timeout=4000)
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.wait_for_timeout(120)
    page.keyboard.insert_text(text_to_fill)
    page.wait_for_timeout(200)
    got = str(el.evaluate("e => (e.innerText || e.textContent || '').trim()"))
    if _prompt_present(got, text_to_fill):
        return
    try:
        el.fill(text_to_fill)
        page.wait_for_timeout(150)
        got = str(el.evaluate("e => (e.innerText || e.textContent || '').trim()"))
        if _prompt_present(got, text_to_fill):
            return
    except Exception:
        pass
    el.evaluate(
        """(e, val) => {
            e.focus();
            const sel = window.getSelection();
            const range = document.createRange();
            range.selectNodeContents(e);
            sel.removeAllRanges();
            sel.addRange(range);
            document.execCommand('insertText', false, val);
            e.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: val }));
        }""",
        text_to_fill,
    )
    page.wait_for_timeout(200)

def _pw_find_element(page, selector: str, match_text: str):
    scopes = [page] + [f for f in page.frames if f != page.main_frame]
    for scope in scopes:
        try:
            if selector and match_text:
                loc = scope.locator(selector).filter(has_text=match_text)
                for idx in range(loc.count()):
                    it = loc.nth(idx)
                    if it.is_visible():
                        return scope, it
            if selector:
                loc = scope.locator(selector)
                for idx in range(loc.count()):
                    it = loc.nth(idx)
                    if it.is_visible():
                        return scope, it
            if match_text:
                loc = scope.get_by_text(match_text, exact=False)
                for idx in range(loc.count()):
                    it = loc.nth(idx)
                    if it.is_visible():
                        return scope, it
        except Exception:
            continue
    return None, None


def _pw_wait_for_element(page, selector: str, match_text: str, timeout_sec: float, check_abort: Callable[[], None]):
    deadline = time.time() + max(1.0, float(timeout_sec or 20.0))
    while time.time() < deadline:
        check_abort()
        scope, el = _pw_find_element(page, selector, match_text)
        if el is not None:
            return scope, el
        time.sleep(0.6)
    return None, None


def _run_steps_playwright(
    *,
    session,
    start_url: str,
    steps: list[dict[str, Any]],
    prompt_text: str,
    video_prompt_text: str = "",
    model_path: str,
    garment_path: str,
    save_path: str,
    download_dir: str = "",
    image_download_dir: str = "",
    initial_generated_image_path: str = "",
    aspect_ratio: str = "9:16",
    image_model: str = DEFAULT_FLOW_IMAGE_MODEL,
    video_model: str = DEFAULT_FLOW_VIDEO_MODEL,
    video_clip_seconds: int = DEFAULT_FLOW_VIDEO_CLIP_SECONDS,
    image_output_count: int = DEFAULT_FLOW_IMAGE_OUTPUT_COUNT,
    flow_voice: str = "",
    step_delay_sec: float = DEFAULT_STEP_DELAY_SEC,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
    produced_out: list[str] | None = None,
    initial_seen_video_ids: list[str] | set[str] | None = None,
    seen_video_ids_out: set[str] | None = None,
) -> list[str]:
    from modules.automation.flow_video_bot import _capture_merged_tryon_image, _download_video_via_fetch

    dl_dir = download_dir or os.path.dirname(os.path.abspath(save_path))
    img_dl_dir = image_download_dir or dl_dir
    os.makedirs(dl_dir, exist_ok=True)
    os.makedirs(img_dl_dir, exist_ok=True)
    page = session.ensure_open()
    first_sel, first_txt = _resolve_step_locator_parts(steps[0]) if steps else ("", "")
    _pw_open_start_url(page, start_url, first_sel, first_txt, log_progress, check_abort)
    session.loaded_url = page.url or start_url
    last_project_url = session.loaded_url if "/project/" in (session.loaded_url or "") else ""
    try:
        zm = page.evaluate("() => ({dpr: window.devicePixelRatio || 1, w: window.innerWidth || 0, h: window.innerHeight || 0})") or {}
        if zm.get("w") and zm.get("h"):
            log_progress(
                "THU PHÓNG",
                f"Chrome đang ở mức thu phóng ~{int(round(float(zm.get('dpr', 1)) * 100))}% (vùng hiển thị {zm['w']}x{zm['h']} px).",
            )
    except Exception:
        pass

    produced: list[str] = produced_out if produced_out is not None else []
    pre_upload_state: dict[str, dict[str, Any]] = {}
    seed_video_ids: set[str] = {str(v).strip() for v in (initial_seen_video_ids or ()) if str(v or "").strip()}
    pre_submit_media_ids: set[str] = _pw_collect_grid_media_ids(page)
    pre_submit_video_ids: set[str] = _pw_collect_grid_media_ids(page, "video") | seed_video_ids
    pre_submit_error_counts: dict[str, int] = {
        "image": _pw_count_result_errors(page, "image"),
        "video": _pw_count_result_errors(page, "video"),
    }
    generated_image_path = str(initial_generated_image_path or "").strip()
    generated_asset: dict[str, str] = {}
    pre_image_media_ids: set[str] = set(pre_submit_media_ids)
    target_flow_voice = extract_flow_voice_name(flow_voice)
    voice_attached = False
    has_video_prompt = bool(
        str(video_prompt_text or "").strip()
        or any(str(s.get("action")) == "fill_video_prompt" and str(s.get("value") or "").strip() for s in steps)
    )
    total = len(steps)
    for idx, step in enumerate(steps, start=1):
        check_abort()
        action = str(step.get("action") or "click").strip()
        label = str(step.get("label") or f"Bước {idx}").strip()
        skip_reason = _should_skip_step(
            step,
            model_path=model_path,
            garment_path=garment_path,
            generated_image_path=generated_image_path,
            has_video_prompt=has_video_prompt,
            has_generated_asset=bool(generated_asset),
        )
        if skip_reason:
            log_progress(f"BƯỚC {idx}/{total}", f"Bỏ qua ({label} — {skip_reason}).")
            continue
        if _step_requires_generated_image_hard(step) and not (generated_asset or _has_valid_generated_image(generated_image_path)):
            raise RuntimeError(
                f"Bước {idx} ({label}): chưa tạo/tải được ảnh AI hợp lệ nên dừng trước khi chuyển sang bước tạo video."
            )
        selector, match_text = _resolve_step_locator_parts(step)
        timeout_sec = float(step.get("timeout_sec") or 30)
        raw_wait = step.get("wait_after_sec")
        wait_after = float(step_delay_sec if raw_wait is None or raw_wait == "" else raw_wait)
        value = str(step.get("value") or "")
        log_progress(f"BƯỚC {idx}/{total}", f"{label} ({action})")

        if action == "wait_seconds":
            sec = float(value or wait_after or 3)
            _hold(sec, check_abort)
            continue

        if action == "focus_chat_box":
            _pw_focus_chat_box(page, timeout_sec, step_delay_sec, log_progress, check_abort)
        elif action == "configure_image_settings":
            _pw_configure_flow_settings(
                page,
                mode="image",
                aspect_ratio=aspect_ratio,
                image_model=image_model,
                image_output_count=image_output_count,
                step_delay=step_delay_sec,
                timeout_sec=timeout_sec,
                log_progress=log_progress,
                check_abort=check_abort,
            )
        elif action == "configure_view_settings":
            _pw_configure_view_settings(
                page,
                view_mode="grid",
                grid_size=value.strip() or "N",
                step_delay=step_delay_sec,
                timeout_sec=timeout_sec,
                log_progress=log_progress,
                check_abort=check_abort,
            )
        elif action == "configure_video_mode":
            _pw_configure_flow_settings(
                page,
                mode="video",
                video_model=normalize_flow_video_model(video_model or DEFAULT_FLOW_VIDEO_MODEL),
                video_clip_seconds=normalize_flow_video_clip_seconds(video_clip_seconds),
                step_delay=step_delay_sec,
                timeout_sec=timeout_sec,
                log_progress=log_progress,
                check_abort=check_abort,
            )
        elif action == "wait_visible":
            _, el = _pw_wait_for_element(page, selector, match_text, timeout_sec, check_abort)
            if el is None:
                raise RuntimeError(f"Bước {idx} ({label}): hết {int(timeout_sec)}s chưa thấy phần tử ({selector or match_text}).")
        elif action == "wait_hidden":
            deadline = time.time() + max(1.0, timeout_sec)
            hidden_ok = False
            while time.time() < deadline:
                check_abort()
                _, el = _pw_find_element(page, selector, match_text)
                if el is None:
                    hidden_ok = True
                    break
                time.sleep(1.0)
            if not hidden_ok:
                raise RuntimeError(f"Bước {idx} ({label}): hết {int(timeout_sec)}s phần tử vẫn đang hiển thị ({selector or match_text}).")
        elif action in {"click", "dblclick"}:
            if _is_submit_generate_step(selector, match_text):
                if _step_requires_generated_image_hard(step) and has_video_prompt:
                    target_vid_mod = normalize_flow_video_model(video_model or DEFAULT_FLOW_VIDEO_MODEL)
                    target_clip_s = normalize_flow_video_clip_seconds(video_clip_seconds)
                    log_progress(
                        f"BƯỚC {idx}/{total}",
                        f"Kiểm tra lại model video '{target_vid_mod}' & độ dài {target_clip_s}s trước khi bấm tạo...",
                    )
                    _pw_configure_flow_settings(
                        page,
                        mode="video",
                        video_model=target_vid_mod,
                        video_clip_seconds=target_clip_s,
                        step_delay=step_delay_sec,
                        timeout_sec=timeout_sec,
                        log_progress=log_progress,
                        check_abort=check_abort,
                    )
                pre_submit_media_ids = _pw_collect_grid_media_ids(page)
                pre_submit_video_ids = _pw_collect_grid_media_ids(page, "video") | seed_video_ids
                pre_submit_error_counts = {
                    "image": _pw_count_result_errors(page, "image"),
                    "video": _pw_count_result_errors(page, "video"),
                }
            deadline = time.time() + max(1.0, timeout_sec)
            saw_el = False
            clicked = False
            last_err: Exception | None = None
            while time.time() < deadline:
                check_abort()
                _, el = _pw_find_element(page, selector, match_text)
                if el is None:
                    time.sleep(0.5)
                    continue
                saw_el = True
                if _pw_is_disabled(el):
                    time.sleep(0.5)
                    continue
                try:
                    el.scroll_into_view_if_needed(timeout=4000)
                    if action == "dblclick":
                        el.click(timeout=6000)
                        page.wait_for_timeout(250)
                        _, el2 = _pw_find_element(page, selector, match_text)
                        if el2 is not None:
                            try:
                                el2.dblclick(timeout=6000)
                            except Exception:
                                pass
                    else:
                        el.click(timeout=6000)
                    clicked = True
                    break
                except Exception as exc:
                    last_err = exc
                    time.sleep(0.35)
            if not clicked:
                if saw_el and last_err is None:
                    raise RuntimeError(f"Bước {idx} ({label}): hết {int(timeout_sec)}s nút vẫn bị vô hiệu hóa/disabled ({selector or match_text}).")
                detail = f" — {last_err}" if last_err else ""
                raise RuntimeError(f"Bước {idx} ({label}): không thể bấm phần tử ({selector or match_text}){detail}.")
        elif action in {"fill_prompt", "fill_video_prompt"}:
            default_txt = video_prompt_text if action == "fill_video_prompt" else prompt_text
            text_to_fill = value.strip() or default_txt
            if not text_to_fill:
                if step.get("optional"):
                    log_progress(f"BƯỚC {idx}/{total}", f"Bỏ qua ({label} — chưa nhập prompt).")
                    continue
                raise RuntimeError(f"Bước {idx} ({label}): chưa có nội dung Prompt để điền.")
            _, el = _pw_wait_for_element(page, selector, match_text, timeout_sec, check_abort)
            if el is None:
                raise RuntimeError(f"Bước {idx} ({label}): không tìm thấy ô nhập Prompt ({selector or match_text}).")
            _pw_fill_prompt(page, el, text_to_fill)
        elif action in {"upload_model", "upload_garment", "upload_generated_image"}:
            if action == "upload_model":
                slot, fpath = "model", model_path
            elif action == "upload_garment":
                slot, fpath = "garment", garment_path
            else:
                if not _has_valid_generated_image(generated_image_path) and generated_asset:
                    gen_lbl = generated_asset.get("label") or (generated_asset.get("media_id") or "")[:8] or "mới nhất"
                    log_progress(f"BƯỚC {idx}/{total}", f"Bỏ qua tải lên — dùng trực tiếp ảnh AI vừa tạo trên Flow ({gen_lbl}).")
                    continue
                slot, fpath = "generated", generated_image_path
            if not fpath or not os.path.isfile(fpath):
                if step.get("optional"):
                    log_progress(f"BƯỚC {idx}/{total}", f"Bỏ qua ({label} — không chọn file).")
                    continue
                raise RuntimeError(f"Bước {idx} ({label}): chưa có file ảnh để tải lên.")
            abs_p = os.path.abspath(fpath)
            if selector.startswith("input[type=") or selector == "input":
                pre_upload_state[slot] = _pw_snapshot_assets(page, os.path.basename(abs_p))
                page.locator(selector).last.set_input_files(abs_p)
            else:
                _, el = _pw_find_element(page, selector, match_text)
                if el is None and ("sidebar-upload-btn" in selector or "tải nội dung" in match_text.lower()):
                    _pw_ensure_add_menu_open(page, check_abort)
                _, el = _pw_wait_for_element(page, selector, match_text, timeout_sec, check_abort)
                if el is None:
                    raise RuntimeError(f"Bước {idx} ({label}): không tìm thấy nút upload ({selector or match_text}).")
                pre_upload_state[slot] = _pw_snapshot_assets(page, os.path.basename(abs_p))
                with page.expect_file_chooser(timeout=15000) as fc:
                    el.click(timeout=6000)
                fc.value.set_files(abs_p)
        elif action in {"select_asset_model", "select_asset_garment", "select_asset_generated"}:
            if action == "select_asset_model":
                slot, fpath = "model", model_path
            elif action == "select_asset_garment":
                slot, fpath = "garment", garment_path
            else:
                slot, fpath = "generated", generated_image_path
            if action == "select_asset_generated" and not value.strip() and not _has_valid_generated_image(generated_image_path) and generated_asset:
                up_names = [os.path.basename(p) for p in (model_path, garment_path) if p]
                picked, match_by = _pw_select_generated_asset(
                    page,
                    target_src=str(generated_asset.get("src") or ""),
                    target_label=str(generated_asset.get("label") or ""),
                    prev_ids=pre_image_media_ids,
                    uploaded_names=up_names,
                    item_sel=selector or ASSET_ITEM_SEL,
                    timeout_sec=timeout_sec,
                    check_abort=check_abort,
                )
                log_progress(f"BƯỚC {idx}/{total}", f"Đã double-click chọn trực tiếp ảnh AI từ Flow: {picked} ({match_by})")
            else:
                target_name = value.strip() or (os.path.basename(fpath) if fpath and os.path.isfile(fpath) else "")
                if not target_name:
                    if step.get("optional"):
                        log_progress(f"BƯỚC {idx}/{total}", f"Bỏ qua ({label} — không chọn file).")
                        continue
                    raise RuntimeError(f"Bước {idx} ({label}): chưa có tên file ảnh để chọn trong danh sách.")
                snap = pre_upload_state.pop(slot, {"srcs": [], "had_match": False})
                picked = _pw_select_asset_by_filename(
                    page, target_name, selector or ASSET_ITEM_SEL, snap, timeout_sec, check_abort
                )
                log_progress(f"BƯỚC {idx}/{total}", f"Đã double-click chọn: {picked}")
            if action == "select_asset_generated" and target_flow_voice and not voice_attached:
                _hold(step_delay_sec, check_abort)
                _pw_select_flow_voice(
                    page,
                    target_flow_voice,
                    step_delay_sec=step_delay_sec,
                    timeout_sec=timeout_sec,
                    log_progress=log_progress,
                    check_abort=check_abort,
                )
                voice_attached = True
        elif action == "select_voice":
            want_v = extract_flow_voice_name(value.strip() or target_flow_voice)
            if want_v and not voice_attached:
                _pw_select_flow_voice(
                    page,
                    want_v,
                    step_delay_sec=step_delay_sec,
                    timeout_sec=timeout_sec,
                    log_progress=log_progress,
                    check_abort=check_abort,
                )
                voice_attached = True
        elif action == "wait_download_image":
            up_names = [os.path.basename(p) for p in (model_path, garment_path, generated_image_path) if p]
            dl_start = time.time()
            reuse_flow_asset = bool(has_video_prompt and not _has_valid_generated_image(generated_image_path))
            pre_image_media_ids = set(pre_submit_media_ids)
            gen_meta: dict[str, str] = {}
            gen_path, media_key = _pw_wait_and_download_image(
                page,
                tile_sel=selector or RESULT_IMAGE_TILE_SEL,
                prev_ids=pre_submit_media_ids,
                uploaded_names=up_names,
                download_dir=img_dl_dir,
                timeout_sec=timeout_sec,
                log_progress=log_progress,
                check_abort=check_abort,
                prev_error_count=pre_submit_error_counts.get("image", 0),
                max_error_retries=DEFAULT_MAX_ERROR_RETRIES,
                step_delay_sec=step_delay_sec,
                skip_download=reuse_flow_asset,
                meta_out=gen_meta,
            )
            if reuse_flow_asset:
                if not media_key and not gen_meta.get("src") and not gen_meta.get("label"):
                    raise RuntimeError(f"Bước {idx} ({label}): chưa xác định được ảnh AI vừa tạo trên Google Flow.")
                generated_asset = gen_meta
                for mk in (media_key, gen_meta.get("media_id"), gen_meta.get("src"), gen_meta.get("norm_src")):
                    if mk:
                        pre_submit_media_ids.add(mk)
                gen_lbl = gen_meta.get("label") or (gen_meta.get("media_id") or "")[:8] or "mới nhất"
                log_progress(f"BƯỚC {idx}/{total}", f"Đã tạo xong ảnh AI ({gen_lbl}) — sẽ chọn trực tiếp từ danh sách Flow.")
            else:
                if not _has_valid_generated_image(gen_path):
                    raise RuntimeError(f"Bước {idx} ({label}): file ảnh tải về không tồn tại hoặc không hợp lệ.")
                generated_image_path = gen_path
                generated_asset = {}
                for mk in (media_key, gen_meta.get("media_id"), gen_meta.get("src"), gen_meta.get("norm_src")):
                    if mk:
                        pre_submit_media_ids.add(mk)
                produced.append(gen_path)
                log_progress(f"BƯỚC {idx}/{total}", f"Đã tải ảnh AI: {os.path.basename(gen_path)}")
                target_count = normalize_flow_output_count(image_output_count)
                for extra_idx in range(2, target_count + 1):
                    remaining = max(0.0, timeout_sec - (time.time() - dl_start))
                    if remaining < 5.0:
                        break
                    if step_delay_sec > 0:
                        _hold(step_delay_sec, check_abort)
                    try:
                        extra_path, extra_key = _pw_wait_and_download_image(
                            page,
                            tile_sel=selector or RESULT_IMAGE_TILE_SEL,
                            prev_ids=pre_submit_media_ids,
                            uploaded_names=up_names,
                            download_dir=img_dl_dir,
                            timeout_sec=min(remaining, 25.0),
                            log_progress=log_progress,
                            check_abort=check_abort,
                            prev_error_count=_pw_count_result_errors(page, "image"),
                            max_error_retries=0,
                            step_delay_sec=step_delay_sec,
                        )
                        if extra_key:
                            pre_submit_media_ids.add(extra_key)
                        if _has_valid_generated_image(extra_path):
                            produced.append(extra_path)
                            log_progress(
                                f"BƯỚC {idx}/{total}",
                                f"Đã tải ảnh AI ({extra_idx}/{target_count}): {os.path.basename(extra_path)}",
                            )
                    except RuntimeError as exc:
                        if str(exc) == "USER_CANCEL":
                            raise
                        break
        elif action == "wait_download_video":
            try:
                if not page.is_closed() and "/project/" in (page.url or ""):
                    last_project_url = page.url
                    session.loaded_url = page.url
            except Exception:
                pass
            vid_path, seen_keys = _pw_wait_and_download_video(
                page,
                session=session,
                tile_sel=selector or RESULT_IMAGE_TILE_SEL,
                prev_ids=pre_submit_video_ids,
                save_path=save_path,
                download_dir=dl_dir,
                timeout_sec=timeout_sec,
                download_video_fetch_fn=_download_video_via_fetch,
                log_progress=log_progress,
                check_abort=check_abort,
                prev_error_count=pre_submit_error_counts.get("video", 0),
                max_error_retries=DEFAULT_MAX_ERROR_RETRIES,
                step_delay_sec=step_delay_sec,
            )
            page = session.page
            pre_submit_media_ids.update(seen_keys)
            pre_submit_video_ids.update(seen_keys)
            seed_video_ids.update(str(k).strip() for k in (seen_keys or ()) if str(k or "").strip())
            if seen_video_ids_out is not None:
                seen_video_ids_out.update(pre_submit_video_ids)
            produced.append(vid_path)
            log_progress(f"BƯỚC {idx}/{total}", f"Đã tải video MP4: {os.path.basename(vid_path)}")
            if idx < total and _is_pw_target_closed(None, page) and last_project_url:
                check_abort()
                page = _pw_reopen_project(session, last_project_url)
        elif action == "download_mp4":
            scope, el = _pw_wait_for_element(page, selector, match_text, timeout_sec, check_abort)
            if el is None:
                raise RuntimeError(f"Bước {idx} ({label}): không tìm thấy nút tải MP4 ({selector or match_text}).")
            saved = False
            try:
                with page.expect_download(timeout=60000) as dl:
                    el.click(timeout=6000)
                dl.value.save_as(save_path)
                saved = os.path.exists(save_path) and os.path.getsize(save_path) > 5000
            except Exception:
                pass
            if not saved and scope is not None:
                vid_url = scope.evaluate("() => document.querySelector('video')?.currentSrc || document.querySelector('video')?.src || ''")
                if vid_url:
                    saved = _download_video_via_fetch(scope, vid_url, save_path)
            if not saved:
                raise RuntimeError(f"Bước {idx} ({label}): không lưu được file MP4.")
            produced.append(save_path)
        elif action == "save_image":
            img_out = re.sub(r"\.mp4$", f"_Step{idx}.png", save_path, flags=re.IGNORECASE)
            if img_out == save_path:
                img_out = f"{save_path}_Step{idx}.png"
            img_out = os.path.join(img_dl_dir, os.path.basename(img_out))
            scope, el = _pw_wait_for_element(page, selector or "img", match_text, timeout_sec, check_abort)
            if el is None:
                raise RuntimeError(f"Bước {idx} ({label}): không tìm thấy ảnh ({selector or match_text}).")
            saved = False
            try:
                src = str(el.get_attribute("src") or "").strip()
                if src.startswith(("http://", "https://")):
                    resp = page.context.request.get(src, timeout=30000)
                    if resp.ok and len(resp.body()) > 1000:
                        with open(img_out, "wb") as f:
                            f.write(resp.body())
                        saved = True
            except Exception:
                pass
            if not saved and scope is not None and scope != page:
                saved = _capture_merged_tryon_image(page, scope, img_out)
            if not saved:
                el.screenshot(path=img_out, timeout=15000)
                saved = os.path.exists(img_out) and os.path.getsize(img_out) > 1000
            if not saved:
                raise RuntimeError(f"Bước {idx} ({label}): không lưu được ảnh PNG.")
            produced.append(img_out)

        if wait_after > 0:
            _hold(wait_after, check_abort)
    try:
        if not page.is_closed() and page.url:
            cur_u = page.url
            if not (last_project_url and cur_u.rstrip("/").startswith(last_project_url.rstrip("/") + "/")):
                session.loaded_url = cur_u
    except Exception:
        pass
    if seen_video_ids_out is not None:
        seen_video_ids_out.update(pre_submit_video_ids)
    return produced


# =========================================================================
# Selenium (Mozilla Firefox) execution backend
# =========================================================================

def _sel_find_element(driver, selector: str, match_text: str):
    from selenium.webdriver.common.by import By

    def _query_here():
        return driver.execute_script(
            """
            const sel = (arguments[0] || '').trim();
            const txtNeedle = (arguments[1] || '').trim().toLowerCase();
            const isVis = (el) => {
                if (!el) return false;
                const st = window.getComputedStyle(el);
                if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
            };
            if (sel) {
                let list = [];
                try { list = [...document.querySelectorAll(sel)].filter(isVis); } catch {}
                if (txtNeedle) {
                    const hit = list.find(e => (e.innerText || e.textContent || '').replace(/\\s+/g, ' ').toLowerCase().includes(txtNeedle));
                    if (hit) return hit;
                }
                if (list.length) return list[0];
            }
            if (txtNeedle) {
                const cands = [...document.querySelectorAll('button, a, [role="button"], [role="option"], [role="tab"], span, div, label')]
                    .filter(e => isVis(e) && (e.innerText || '').trim().length <= 160);
                const hit = cands.find(e => (e.innerText || '').replace(/\\s+/g, ' ').toLowerCase().includes(txtNeedle));
                if (hit) return hit.closest('button, a, [role="button"], [role="option"], [role="tab"]') || hit;
            }
            return null;
            """,
            selector,
            match_text,
        )

    try:
        driver.switch_to.default_content()
        el = _query_here()
        if el is not None:
            return el
        frames = driver.find_elements(By.TAG_NAME, "iframe")
        for fr in frames:
            try:
                driver.switch_to.default_content()
                driver.switch_to.frame(fr)
                el = _query_here()
                if el is not None:
                    return el
            except Exception:
                continue
    except Exception:
        pass
    try:
        driver.switch_to.default_content()
    except Exception:
        pass
    return None


def _sel_wait_for_element(driver, selector: str, match_text: str, timeout_sec: float, check_abort: Callable[[], None]):
    deadline = time.time() + max(1.0, float(timeout_sec or 20.0))
    while time.time() < deadline:
        check_abort()
        el = _sel_find_element(driver, selector, match_text)
        if el is not None:
            return el
        time.sleep(0.6)
    return None


def _sel_is_disabled(driver, el) -> bool:
    if el is None:
        return True
    try:
        return bool(
            driver.execute_script(
                """
                const e = arguments[0];
                return Boolean(
                    e.disabled ||
                    e.getAttribute('disabled') !== null ||
                    e.getAttribute('aria-disabled') === 'true' ||
                    (e.classList && e.classList.contains('mat-mdc-button-disabled'))
                );
                """,
                el,
            )
        )
    except Exception:
        return True


def _sel_page_has_ui(driver, first_selector: str, first_text: str) -> bool:
    if first_selector or first_text:
        if _sel_find_element(driver, first_selector, first_text) is not None:
            return True
    try:
        driver.switch_to.default_content()
        return bool(
            driver.execute_script(
                "return Boolean(document.body && ((document.body.innerText || '').trim().length > 20 || document.querySelectorAll('button, [role=\"textbox\"]').length > 0));"
            )
        )
    except Exception:
        return False


def _sel_open_start_url(
    driver,
    start_url: str,
    first_selector: str,
    first_text: str,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    from selenium.common.exceptions import TimeoutException

    current_url = ""
    try:
        current_url = driver.current_url or ""
    except Exception:
        current_url = ""
    if _same_url(current_url, start_url) and _sel_page_has_ui(driver, first_selector, first_text):
        return

    for attempt in range(1, 4):
        check_abort()
        log_progress(
            "MỞ GOOGLE FLOW",
            f"Đang mở giao diện chính (Mozilla Firefox, lần {attempt}/3): {start_url}",
        )
        try:
            driver.switch_to.default_content()
        except Exception:
            pass
        try:
            cur = driver.current_url or ""
        except Exception:
            cur = ""
        try:
            if attempt == 1 or not _same_url(cur, start_url):
                driver.get(start_url)
            else:
                driver.refresh()
        except TimeoutException:
            try:
                driver.execute_script("window.stop();")
            except Exception:
                pass
        deadline = time.time() + 18.0
        while time.time() < deadline:
            check_abort()
            try:
                cur_now = (driver.current_url or "").lower()
            except Exception:
                cur_now = ""
            if "accounts.google.com" in cur_now:
                raise RuntimeError("Chưa đăng nhập Google Flow trên Mozilla Firefox! Hãy mở Firefox đăng nhập trước.")
            if _sel_page_has_ui(driver, first_selector, first_text):
                return
            time.sleep(0.6)
        log_progress("TẢI LẠI TRANG", f"Chưa thấy giao diện sau 18s (lần {attempt}/3), đang tải lại...")
    if "accounts.google.com" in (driver.current_url or "").lower():
        raise RuntimeError("Chưa đăng nhập Google Flow trên Mozilla Firefox! Hãy mở Firefox đăng nhập trước.")


def _sel_settings_op(driver, op: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        driver.switch_to.default_content()
        res = driver.execute_script(
            f"return ({_SETTINGS_DOM_JS}).apply(null, arguments);",
            op,
            payload or {},
            "",
        )
        return dict(res) if isinstance(res, dict) else {}
    except Exception:
        return {}


def _sel_click_settings_el(driver, click_fn, el, op: str = "", payload: dict[str, Any] | None = None) -> bool:
    from selenium.common.exceptions import StaleElementReferenceException

    cur_el = el
    for attempt in range(2):
        if cur_el is None:
            return False
        try:
            if click_fn is not None:
                click_fn(driver, cur_el)
            else:
                try:
                    cur_el.click()
                except Exception:
                    driver.execute_script("arguments[0].click();", cur_el)
            return True
        except StaleElementReferenceException:
            if attempt == 0 and op:
                refreshed = _sel_settings_op(driver, op, payload)
                cur_el = refreshed.get("el") if refreshed.get("found") else None
                continue
            return False
        except Exception:
            try:
                driver.execute_script("arguments[0].click();", cur_el)
                return True
            except Exception:
                return False
    return False


def _sel_ensure_add_menu_open(driver, click_fn, check_abort: Callable[[], None]) -> None:
    try:
        driver.switch_to.default_content()
    except Exception:
        pass
    if _sel_find_element(driver, ASSET_LIST_SEL, "") is not None:
        return
    res = _sel_settings_op(driver, "find_add_menu")
    if res.get("found") and res.get("el") is not None and not res.get("disabled"):
        if res.get("expanded"):
            return
        if _sel_click_settings_el(driver, click_fn, res.get("el"), "find_add_menu"):
            _sel_wait_for_element(driver, ASSET_LIST_SEL, "", 6.0, check_abort)
        return
    btn = _sel_find_element(driver, ADD_MENU_TRIGGER_SEL, "")
    if btn is None:
        return
    try:
        expanded = str(btn.get_attribute("aria-expanded") or "").lower()
    except Exception:
        expanded = ""
    if expanded != "true":
        try:
            click_fn(driver, btn)
        except Exception:
            return
        _sel_wait_for_element(driver, ASSET_LIST_SEL, "", 6.0, check_abort)


def _sel_close_settings_if_open(driver, click_fn=None) -> None:
    from selenium.webdriver.common.action_chains import ActionChains
    from selenium.webdriver.common.keys import Keys

    for _ in range(3):
        st = _sel_settings_op(driver, "status")
        if not st.get("submenuOpen") and not st.get("overlayOpen") and not st.get("viewOverlayOpen"):
            return
        try:
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
            time.sleep(0.25)
        except Exception:
            break
    st = _sel_settings_op(driver, "status")
    if st.get("overlayOpen"):
        trig = _sel_settings_op(driver, "find_trigger")
        if trig.get("found") and trig.get("el") is not None and not trig.get("disabled"):
            _sel_click_settings_el(driver, click_fn, trig.get("el"), "find_trigger")
            time.sleep(0.25)


def _sel_disable_agent_mode_if_on(
    driver,
    click_fn,
    step_delay: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    sw = _sel_settings_op(driver, "find_agent_switch")
    if sw.get("found") and sw.get("pressed") and sw.get("el") is not None:
        log_progress("CÀI ĐẶT FLOW", "Đang tắt chế độ 'Tác nhân Flow' để dùng ô nhập chính...")
        if _sel_click_settings_el(driver, click_fn, sw.get("el"), "find_agent_switch"):
            _hold(step_delay, check_abort)


def _sel_focus_chat_box(
    driver,
    click_fn,
    timeout_sec: float,
    step_delay: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    deadline = time.time() + max(2.0, float(timeout_sec or 30.0))
    while time.time() < deadline:
        check_abort()
        st = _sel_settings_op(driver, "status")
        if st.get("agentPressed"):
            _sel_disable_agent_mode_if_on(driver, click_fn, step_delay, log_progress, check_abort)
            continue
        ed = _sel_settings_op(driver, "find_editor")
        if ed.get("found") and ed.get("el") is not None:
            if _sel_click_settings_el(driver, click_fn, ed.get("el"), "find_editor"):
                log_progress("Ô NHẬP FLOW", "Đã chọn phần chat chính (ProseMirror).")
                return
        time.sleep(0.4)
    raise RuntimeError(
        f"Hết {int(timeout_sec)}s không tìm thấy ô nhập chat chính (div.prompt-box-content flow-base-prompt-box)."
    )


def _sel_dismiss_stray_overlays(driver, click_fn=None, *, include_close_btn: bool = False) -> None:
    from selenium.webdriver.common.action_chains import ActionChains
    from selenium.webdriver.common.keys import Keys

    for _ in range(2):
        st = _sel_settings_op(driver, "status")
        if st.get("overlayOpen"):
            return
        if not (st.get("submenuOpen") or st.get("viewOverlayOpen") or st.get("backdropOpen") or st.get("dialogOpen")):
            break
        try:
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
            time.sleep(0.25)
        except Exception:
            break
    if include_close_btn:
        st = _sel_settings_op(driver, "status")
        if not st.get("hasTrigger"):
            close_sel = (
                'mat-dialog-container button[aria-label="Đóng"], mat-dialog-container button[aria-label="Close"], '
                'button[aria-label="Đóng"], button[aria-label="Close"], '
                'button[aria-label="Quay lại"], button[aria-label="Back"]'
            )
            btn = _sel_find_element(driver, close_sel, "")
            if btn is not None:
                _sel_click_settings_el(driver, click_fn, btn)
                time.sleep(0.3)


def _sel_ensure_settings_open(
    driver,
    click_fn,
    timeout_sec: float,
    step_delay: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    from selenium.webdriver.common.action_chains import ActionChains
    from selenium.webdriver.common.keys import Keys

    if _sel_settings_op(driver, "status").get("overlayOpen"):
        return
    _sel_dismiss_stray_overlays(driver, click_fn)
    _sel_disable_agent_mode_if_on(driver, click_fn, step_delay, log_progress, check_abort)
    deadline = time.time() + max(2.0, float(timeout_sec or 30.0))
    miss_count = 0
    while time.time() < deadline:
        check_abort()
        st = _sel_settings_op(driver, "status")
        if st.get("overlayOpen"):
            return
        if st.get("submenuOpen") or st.get("viewOverlayOpen") or st.get("backdropOpen") or st.get("dialogOpen"):
            _sel_dismiss_stray_overlays(driver, click_fn, include_close_btn=(miss_count >= 2))
        trig = _sel_settings_op(driver, "find_trigger")
        if trig.get("found") and trig.get("el") is not None and not trig.get("disabled"):
            miss_count = 0
            if _sel_click_settings_el(driver, click_fn, trig.get("el"), "find_trigger"):
                open_deadline = time.time() + min(6.0, max(2.0, deadline - time.time()))
                while time.time() < open_deadline:
                    check_abort()
                    if _sel_settings_op(driver, "status").get("overlayOpen"):
                        _hold(step_delay, check_abort)
                        return
                    time.sleep(0.25)
                _sel_dismiss_stray_overlays(driver, click_fn)
        else:
            miss_count += 1
            if miss_count in {2, 4}:
                try:
                    ActionChains(driver).send_keys(Keys.ESCAPE).perform()
                    time.sleep(0.25)
                except Exception:
                    pass
                _sel_dismiss_stray_overlays(driver, click_fn, include_close_btn=(miss_count >= 4))
        time.sleep(0.4)
    st = _sel_settings_op(driver, "status")
    cur_url = ""
    try:
        cur_url = str(driver.current_url or "")
    except Exception:
        pass
    raise RuntimeError(
        f"Hết {int(timeout_sec)}s không mở được popup cài đặt (button.settings-trigger-button) "
        f"[trigger={st.get('hasTrigger')}, menu={st.get('submenuOpen')}, backdrop={st.get('backdropOpen')}, dialog={st.get('dialogOpen')}, url={cur_url}]."
    )


def _sel_select_flow_model(
    driver,
    click_fn,
    *,
    target_model: str,
    model_kind_label: str,
    delay: float,
    timeout_sec: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    _sel_ensure_settings_open(driver, click_fn, timeout_sec, delay, log_progress, check_abort)
    mod_trig: dict[str, Any] = {}
    img_model_keys = {_norm_model_key(m) for m in VALID_FLOW_IMAGE_MODELS}
    t0 = time.time()
    mod_deadline = t0 + 4.0
    while time.time() < mod_deadline:
        check_abort()
        mod_trig = _sel_settings_op(driver, "find_model_trigger")
        if mod_trig.get("found"):
            cur_k = str(mod_trig.get("currentNorm") or _norm_model_key(mod_trig.get("currentRaw") or ""))
            if model_kind_label == "video" and cur_k in img_model_keys and (time.time() - t0) < 1.5:
                time.sleep(0.25)
                continue
            break
        time.sleep(0.25)
    if not mod_trig.get("found"):
        raise RuntimeError(f"Không tìm thấy nút chọn nhóm mô hình {model_kind_label} trong popup cài đặt.")
    want_mod_key = _norm_model_key(target_model)
    cur_mod_key = str(mod_trig.get("currentNorm") or _norm_model_key(mod_trig.get("currentRaw") or ""))
    if cur_mod_key == want_mod_key:
        log_progress("CÀI ĐẶT FLOW", f"Model {model_kind_label} đã là '{target_model}'.")
        _hold(delay, check_abort)
        return
    if not _sel_click_settings_el(driver, click_fn, mod_trig.get("el"), "find_model_trigger"):
        raise RuntimeError(f"Không thể mở menu chọn mô hình {model_kind_label}.")
    _hold(delay, check_abort)
    mopt: dict[str, Any] = {}
    mopt_deadline = time.time() + 6.0
    while time.time() < mopt_deadline:
        check_abort()
        mopt = _sel_settings_op(driver, "find_model_option", {"model": target_model})
        if mopt.get("found"):
            break
        time.sleep(0.25)
    if not mopt.get("found"):
        avail = ", ".join(mopt.get("available") or [])
        raise RuntimeError(f"Không tìm thấy model {model_kind_label} '{target_model}' (có sẵn: {avail or 'trống'}).")
    if not _sel_click_settings_el(
        driver, click_fn, mopt.get("el"), "find_model_option", {"model": target_model}
    ):
        raise RuntimeError(f"Không thể bấm chọn model {model_kind_label} '{target_model}'.")
    _hold(delay, check_abort)
    _sel_ensure_settings_open(driver, click_fn, timeout_sec, delay, log_progress, check_abort)
    mod_chk = _sel_settings_op(driver, "find_model_trigger")
    got_mod_key = str(mod_chk.get("currentNorm") or _norm_model_key(mod_chk.get("currentRaw") or ""))
    if got_mod_key != want_mod_key:
        raise RuntimeError(
            f"Chọn model {model_kind_label} '{target_model}' chưa áp dụng (hiện tại: '{mod_chk.get('currentRaw') or ''}')."
        )
    log_progress("CÀI ĐẶT FLOW", f"Đã chọn model {model_kind_label}: {target_model}.")


def _sel_select_flow_video_duration(
    driver,
    click_fn,
    *,
    target_seconds: int,
    delay: float,
    timeout_sec: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    from selenium.webdriver.common.action_chains import ActionChains
    from selenium.webdriver.common.keys import Keys

    target_sec = normalize_flow_video_clip_seconds(target_seconds)
    _sel_ensure_settings_open(driver, click_fn, timeout_sec, delay, log_progress, check_abort)
    d_res: dict[str, Any] = {}
    d_deadline = time.time() + 3.5
    while time.time() < d_deadline:
        check_abort()
        d_res = _sel_settings_op(driver, "find_duration_slider")
        if d_res.get("found"):
            break
        time.sleep(0.25)
    if not d_res.get("found"):
        if target_sec != DEFAULT_FLOW_VIDEO_CLIP_SECONDS:
            log_progress(
                "CÀI ĐẶT FLOW",
                "Không thấy thanh trượt 'Độ dài' (model hiện tại có thể cố định thời lượng) — giữ mặc định Flow.",
            )
        return
    if d_res.get("disabled"):
        cur_sec = int(d_res.get("currentSec") or 0)
        if cur_sec and cur_sec != target_sec:
            log_progress("CÀI ĐẶT FLOW", f"Thanh trượt 'Độ dài' đang bị khóa ở '{cur_sec} giây'.")
        return
    cur_sec = int(d_res.get("currentSec") or 0)
    if cur_sec == target_sec:
        log_progress("CÀI ĐẶT FLOW", f"Độ dài video mỗi cảnh đã là '{target_sec} giây'.")
        _hold(delay, check_abort)
        return

    min_v = float(d_res.get("min") if d_res.get("min") is not None else 0)
    max_v = float(d_res.get("max") if d_res.get("max") is not None else 12)
    step = float(d_res.get("step") or 1)
    raw_v = float(d_res.get("rawValue") if d_res.get("rawValue") is not None else 0)
    est_raw = _estimate_duration_slider_raw(cur_sec, raw_v, min_v, max_v, step, target_sec)

    # Strategy 1: Native range input setter + input/change events (Angular MatSlider)
    _sel_settings_op(driver, "set_duration_slider", {"value": est_raw})
    time.sleep(0.25)
    check = _sel_settings_op(driver, "find_duration_slider")
    cur_sec = int(check.get("currentSec") or 0)

    # Strategy 2: Trusted keyboard End/Home + ArrowRight/ArrowLeft on range input
    if cur_sec != target_sec:
        inp_el = check.get("el") or d_res.get("el")
        if inp_el is not None:
            try:
                driver.execute_script("arguments[0].focus();", inp_el)
                if est_raw >= max_v:
                    inp_el.send_keys(Keys.END)
                    time.sleep(0.15)
                elif est_raw <= min_v:
                    inp_el.send_keys(Keys.HOME)
                    time.sleep(0.15)
                stuck = 0
                for _ in range(20):
                    check_abort()
                    st = _sel_settings_op(driver, "find_duration_slider")
                    c_now = int(st.get("currentSec") or 0)
                    if c_now == target_sec or c_now <= 0:
                        cur_sec = c_now
                        break
                    prev = c_now
                    cur_el = st.get("el") or inp_el
                    cur_el.send_keys(Keys.ARROW_RIGHT if c_now < target_sec else Keys.ARROW_LEFT)
                    time.sleep(0.08)
                    st2 = _sel_settings_op(driver, "find_duration_slider")
                    cur_sec = int(st2.get("currentSec") or 0)
                    if cur_sec == target_sec:
                        break
                    stuck = stuck + 1 if cur_sec == prev else 0
                    if stuck >= 2:
                        break
            except Exception:
                pass

    # Strategy 3: Real pointer click along mat-slider track + arrow fine-tune
    if cur_sec != target_sec:
        st = _sel_settings_op(driver, "find_duration_slider")
        inp_el = st.get("el")
        rect = st.get("sliderRect") or {}
        if inp_el is not None and rect and float(rect.get("width") or 0) > 10 and max_v > min_v:
            ratio = max(0.0, min(1.0, (est_raw - min_v) / (max_v - min_v)))
            w = float(rect["width"])
            pad = min(16.0, w * 0.1)
            offset_x = int(round((pad + max(0.0, w - 2.0 * pad) * ratio) - w / 2.0))
            try:
                ActionChains(driver).move_to_element_with_offset(inp_el, offset_x, 0).click().perform()
                time.sleep(0.2)
                for _ in range(16):
                    check_abort()
                    st2 = _sel_settings_op(driver, "find_duration_slider")
                    c_now = int(st2.get("currentSec") or 0)
                    if c_now == target_sec or c_now <= 0:
                        cur_sec = c_now
                        break
                    prev = c_now
                    cur_el = st2.get("el") or inp_el
                    cur_el.send_keys(Keys.ARROW_RIGHT if c_now < target_sec else Keys.ARROW_LEFT)
                    time.sleep(0.08)
                    cur_sec = int(_sel_settings_op(driver, "find_duration_slider").get("currentSec") or 0)
                    if cur_sec == target_sec or cur_sec == prev:
                        break
            except Exception:
                pass

    _hold(delay, check_abort)
    _sel_ensure_settings_open(driver, click_fn, timeout_sec, delay, log_progress, check_abort)
    final_st = _sel_settings_op(driver, "find_duration_slider")
    final_sec = int(final_st.get("currentSec") or 0)
    if final_sec and final_sec != target_sec:
        raise RuntimeError(
            f"Đổi độ dài video sang '{target_sec} giây' chưa áp dụng (hiện tại trên Flow: '{final_st.get('valueText') or final_sec}')."
        )
    log_progress("CÀI ĐẶT FLOW", f"Đã đổi độ dài video mỗi cảnh thành: {final_sec or target_sec} giây.")


def _sel_configure_flow_settings(
    driver,
    click_fn,
    *,
    mode: str,
    aspect_ratio: str = "",
    image_model: str = "",
    video_model: str = "",
    video_clip_seconds: int = DEFAULT_FLOW_VIDEO_CLIP_SECONDS,
    image_output_count: int = DEFAULT_FLOW_IMAGE_OUTPUT_COUNT,
    step_delay: float = DEFAULT_STEP_DELAY_SEC,
    timeout_sec: float = 30.0,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    want_mode = "video" if str(mode or "").strip().lower() == "video" else "image"
    mode_label = "Video" if want_mode == "video" else "Hình ảnh"
    delay = max(0.0, float(step_delay if step_delay is not None else DEFAULT_STEP_DELAY_SEC))
    try:
        _sel_disable_agent_mode_if_on(driver, click_fn, delay, log_progress, check_abort)
        _sel_ensure_settings_open(driver, click_fn, timeout_sec, delay, log_progress, check_abort)

        # 1. Verify / select mode toggle (Hình ảnh vs Video)
        m_res = _sel_settings_op(driver, "find_mode_button", {"mode": want_mode})
        if not m_res.get("found"):
            raise RuntimeError(f"Không tìm thấy nút chế độ '{mode_label}' trong popup cài đặt Flow.")
        if m_res.get("checked"):
            log_progress("CÀI ĐẶT FLOW", f"Chế độ '{mode_label}' đã được chọn sẵn.")
        else:
            if m_res.get("disabled") or not _sel_click_settings_el(
                driver, click_fn, m_res.get("el"), "find_mode_button", {"mode": want_mode}
            ):
                raise RuntimeError(f"Không thể bấm chuyển sang chế độ '{mode_label}'.")
            log_progress("CÀI ĐẶT FLOW", f"Đã bấm chọn chế độ '{mode_label}'.")
        _hold(delay, check_abort)
        _sel_ensure_settings_open(driver, click_fn, timeout_sec, delay, log_progress, check_abort)
        m_chk = _sel_settings_op(driver, "find_mode_button", {"mode": want_mode})
        if not m_chk.get("checked"):
            raise RuntimeError(f"Xác nhận thất bại: chế độ '{mode_label}' chưa chuyển sang trạng thái đã chọn.")

        if want_mode == "image":
            target_ratio = normalize_flow_aspect_ratio(aspect_ratio or "9:16")
            target_model = normalize_flow_image_model(image_model or DEFAULT_FLOW_IMAGE_MODEL)
            target_count = normalize_flow_output_count(image_output_count)

            # 2. Aspect ratio
            _sel_ensure_settings_open(driver, click_fn, timeout_sec, delay, log_progress, check_abort)
            r_trig: dict[str, Any] = {}
            r_deadline = time.time() + 4.0
            while time.time() < r_deadline:
                check_abort()
                r_trig = _sel_settings_op(driver, "find_ratio_trigger")
                if r_trig.get("found"):
                    break
                time.sleep(0.25)
            if not r_trig.get("found"):
                raise RuntimeError("Không tìm thấy nút chọn tỷ lệ khung hình trong popup cài đặt.")
            cur_ratio = str(r_trig.get("current") or "").strip()
            if cur_ratio.lower() == target_ratio.lower():
                log_progress("CÀI ĐẶT FLOW", f"Tỷ lệ khung hình đã là '{target_ratio}'.")
                _hold(delay, check_abort)
            else:
                if not _sel_click_settings_el(driver, click_fn, r_trig.get("el"), "find_ratio_trigger"):
                    raise RuntimeError("Không thể mở menu tỷ lệ khung hình.")
                _hold(delay, check_abort)
                opt: dict[str, Any] = {}
                opt_deadline = time.time() + 6.0
                while time.time() < opt_deadline:
                    check_abort()
                    opt = _sel_settings_op(driver, "find_ratio_option", {"ratio": target_ratio})
                    if opt.get("found"):
                        break
                    time.sleep(0.25)
                if not opt.get("found"):
                    avail = ", ".join(opt.get("available") or [])
                    raise RuntimeError(f"Không tìm thấy tỷ lệ khung hình '{target_ratio}' (có sẵn: {avail or 'trống'}).")
                if not _sel_click_settings_el(
                    driver, click_fn, opt.get("el"), "find_ratio_option", {"ratio": target_ratio}
                ):
                    raise RuntimeError(f"Không thể bấm chọn tỷ lệ khung hình '{target_ratio}'.")
                _hold(delay, check_abort)
                _sel_ensure_settings_open(driver, click_fn, timeout_sec, delay, log_progress, check_abort)
                r_chk = _sel_settings_op(driver, "find_ratio_trigger")
                if str(r_chk.get("current") or "").strip().lower() != target_ratio.lower():
                    raise RuntimeError(
                        f"Chọn tỷ lệ '{target_ratio}' chưa áp dụng (hiện tại: '{r_chk.get('current') or ''}')."
                    )
                log_progress("CÀI ĐẶT FLOW", f"Đã chọn tỷ lệ khung hình: {target_ratio}.")

            # 3. Image model
            _sel_select_flow_model(
                driver,
                click_fn,
                target_model=target_model,
                model_kind_label="ảnh",
                delay=delay,
                timeout_sec=timeout_sec,
                log_progress=log_progress,
                check_abort=check_abort,
            )

            # 4. Output count (x1 - x4)
            _sel_ensure_settings_open(driver, click_fn, timeout_sec, delay, log_progress, check_abort)
            cnt_res: dict[str, Any] = {}
            cnt_deadline = time.time() + 4.0
            while time.time() < cnt_deadline:
                check_abort()
                cnt_res = _sel_settings_op(driver, "find_output_count_button", {"count": target_count})
                if cnt_res.get("found"):
                    break
                time.sleep(0.25)
            if not cnt_res.get("found"):
                avail = ", ".join(cnt_res.get("available") or [])
                raise RuntimeError(f"Không tìm thấy nút số lượng đầu ra 'x{target_count}' (có sẵn: {avail or 'trống'}).")
            if cnt_res.get("checked"):
                log_progress("CÀI ĐẶT FLOW", f"Số lượng kết quả đầu ra đã là 'x{target_count}'.")
                _hold(delay, check_abort)
            else:
                if cnt_res.get("disabled") or not _sel_click_settings_el(
                    driver, click_fn, cnt_res.get("el"), "find_output_count_button", {"count": target_count}
                ):
                    raise RuntimeError(f"Không thể bấm chọn số lượng đầu ra 'x{target_count}'.")
                _hold(delay, check_abort)
                _sel_ensure_settings_open(driver, click_fn, timeout_sec, delay, log_progress, check_abort)
                cnt_chk = _sel_settings_op(driver, "find_output_count_button", {"count": target_count})
                if not cnt_chk.get("checked"):
                    raise RuntimeError(f"Chọn số lượng đầu ra 'x{target_count}' chưa áp dụng.")
                log_progress("CÀI ĐẶT FLOW", f"Đã chọn số lượng đầu ra: x{target_count}.")
        else:
            if str(video_model or "").strip():
                target_video_model = normalize_flow_video_model(video_model)
                _sel_select_flow_model(
                    driver,
                    click_fn,
                    target_model=target_video_model,
                    model_kind_label="video",
                    delay=delay,
                    timeout_sec=timeout_sec,
                    log_progress=log_progress,
                    check_abort=check_abort,
                )
            _sel_select_flow_video_duration(
                driver,
                click_fn,
                target_seconds=normalize_flow_video_clip_seconds(video_clip_seconds),
                delay=delay,
                timeout_sec=timeout_sec,
                log_progress=log_progress,
                check_abort=check_abort,
            )
    finally:
        _sel_close_settings_if_open(driver, click_fn)
    summary = str(_sel_settings_op(driver, "status").get("summary") or "").strip()
    if summary:
        log_progress("CÀI ĐẶT FLOW", f"Xong cấu hình ({mode_label}): {summary}")


def _sel_close_view_settings_if_open(driver, click_fn=None) -> None:
    from selenium.webdriver.common.action_chains import ActionChains
    from selenium.webdriver.common.keys import Keys

    for _ in range(2):
        if not _sel_settings_op(driver, "status").get("viewOverlayOpen"):
            return
        try:
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
            time.sleep(0.25)
        except Exception:
            break
    if _sel_settings_op(driver, "status").get("viewOverlayOpen"):
        trig = _sel_settings_op(driver, "find_view_trigger")
        if trig.get("found") and trig.get("el") is not None and not trig.get("disabled"):
            _sel_click_settings_el(driver, click_fn, trig.get("el"), "find_view_trigger")
            time.sleep(0.25)


def _sel_ensure_view_settings_open(
    driver,
    click_fn,
    timeout_sec: float,
    step_delay: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    if _sel_settings_op(driver, "status").get("viewOverlayOpen"):
        return
    deadline = time.time() + max(2.0, float(timeout_sec or 30.0))
    while time.time() < deadline:
        check_abort()
        if _sel_settings_op(driver, "status").get("viewOverlayOpen"):
            return
        trig = _sel_settings_op(driver, "find_view_trigger")
        if trig.get("found") and trig.get("el") is not None and not trig.get("disabled"):
            if _sel_click_settings_el(driver, click_fn, trig.get("el"), "find_view_trigger"):
                open_deadline = time.time() + min(8.0, max(2.0, deadline - time.time()))
                while time.time() < open_deadline:
                    check_abort()
                    if _sel_settings_op(driver, "status").get("viewOverlayOpen"):
                        _hold(step_delay, check_abort)
                        return
                    time.sleep(0.25)
        time.sleep(0.4)
    raise RuntimeError(
        f"Hết {int(timeout_sec)}s không mở được menu cài đặt hiển thị (nút 'Cài đặt' / settings_2)."
    )


def _sel_configure_view_settings(
    driver,
    click_fn,
    *,
    view_mode: str = "grid",
    grid_size: str = "N",
    step_delay: float = DEFAULT_STEP_DELAY_SEC,
    timeout_sec: float = 30.0,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> None:
    want_view = "grouped" if str(view_mode or "").strip().lower() in {"grouped", "theo nhóm"} else "grid"
    view_label = "Theo nhóm" if want_view == "grouped" else "Lưới"
    want_size = str(grid_size or "N").strip() or "N"
    delay = max(0.0, float(step_delay if step_delay is not None else DEFAULT_STEP_DELAY_SEC))
    try:
        _sel_close_settings_if_open(driver, click_fn)
        _sel_ensure_view_settings_open(driver, click_fn, timeout_sec, delay, log_progress, check_abort)

        # 1. Chế độ xem -> Lưới
        vm_res = _sel_settings_op(driver, "find_view_mode_button", {"viewMode": want_view})
        if not vm_res.get("found"):
            avail = ", ".join(vm_res.get("available") or [])
            raise RuntimeError(f"Không tìm thấy nút chế độ xem '{view_label}' (có sẵn: {avail or 'trống'}).")
        if vm_res.get("checked"):
            log_progress("CÀI ĐẶT HIỂN THỊ", f"Chế độ xem '{view_label}' đã được chọn sẵn.")
        else:
            if vm_res.get("disabled") or not _sel_click_settings_el(
                driver, click_fn, vm_res.get("el"), "find_view_mode_button", {"viewMode": want_view}
            ):
                raise RuntimeError(f"Không thể bấm chọn chế độ xem '{view_label}'.")
            log_progress("CÀI ĐẶT HIỂN THỊ", f"Đã chọn chế độ xem: {view_label}.")
        _hold(delay, check_abort)
        _sel_ensure_view_settings_open(driver, click_fn, timeout_sec, delay, log_progress, check_abort)
        vm_chk = _sel_settings_op(driver, "find_view_mode_button", {"viewMode": want_view})
        if not vm_chk.get("checked"):
            raise RuntimeError(f"Xác nhận thất bại: chế độ xem '{view_label}' chưa được chọn.")

        # 2. Kích thước lưới -> N
        if want_view == "grid":
            gs_res: dict[str, Any] = {}
            gs_deadline = time.time() + 4.0
            while time.time() < gs_deadline:
                check_abort()
                gs_res = _sel_settings_op(driver, "find_grid_size_button", {"size": want_size})
                if gs_res.get("found"):
                    break
                time.sleep(0.25)
            if not gs_res.get("found"):
                avail = ", ".join(gs_res.get("available") or [])
                raise RuntimeError(f"Không tìm thấy nút kích thước lưới '{want_size}' (có sẵn: {avail or 'trống'}).")
            if gs_res.get("checked"):
                log_progress("CÀI ĐẶT HIỂN THỊ", f"Kích thước lưới '{want_size}' đã được chọn sẵn.")
            else:
                if gs_res.get("disabled") or not _sel_click_settings_el(
                    driver, click_fn, gs_res.get("el"), "find_grid_size_button", {"size": want_size}
                ):
                    raise RuntimeError(f"Không thể bấm chọn kích thước lưới '{want_size}'.")
                log_progress("CÀI ĐẶT HIỂN THỊ", f"Đã chọn kích thước lưới: {want_size}.")
            _hold(delay, check_abort)
            _sel_ensure_view_settings_open(driver, click_fn, timeout_sec, delay, log_progress, check_abort)
            gs_chk = _sel_settings_op(driver, "find_grid_size_button", {"size": want_size})
            if not gs_chk.get("checked"):
                raise RuntimeError(f"Xác nhận thất bại: kích thước lưới '{want_size}' chưa được chọn.")
    finally:
        _sel_close_view_settings_if_open(driver, click_fn)
    log_progress("CÀI ĐẶT HIỂN THỊ", f"Xong cài đặt hiển thị: {view_label} · kích thước {want_size}.")


def _sel_close_add_menu_if_open(driver) -> None:
    from selenium.webdriver.common.action_chains import ActionChains
    from selenium.webdriver.common.keys import Keys

    try:
        driver.switch_to.default_content()
    except Exception:
        pass
    if _sel_find_element(driver, ASSET_LIST_SEL, "") is None:
        return
    try:
        ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        time.sleep(0.25)
    except Exception:
        pass


def _sel_snapshot_assets(driver, target_name: str, item_sel: str = ASSET_ITEM_SEL) -> dict[str, Any]:
    try:
        driver.switch_to.default_content()
        res = driver.execute_script(
            f"const r = ({_ASSET_SCAN_JS}).apply(null, arguments); return {{ allSrcs: r.allSrcs, matchCount: r.matchCount }};",
            target_name,
            [],
            True,
            True,
            item_sel,
            "",
        )
        return {"srcs": list((res or {}).get("allSrcs") or []), "had_match": int((res or {}).get("matchCount") or 0) > 0}
    except Exception:
        return {"srcs": [], "had_match": False}


def _sel_step_asset_scroll(driver, reset: bool = False) -> bool:
    try:
        driver.switch_to.default_content()
        return bool(
            driver.execute_script(
                """
                const vp = document.querySelector(arguments[0]);
                const reset = Boolean(arguments[1]);
                if (!vp) return false;
                if (reset) { vp.scrollTop = 0; vp.dispatchEvent(new Event('scroll')); return false; }
                const maxScroll = Math.max(0, vp.scrollHeight - vp.clientHeight);
                if (maxScroll <= 4) return false;
                const next = vp.scrollTop + Math.max(180, vp.clientHeight - 48);
                if (vp.scrollTop >= maxScroll - 4) { vp.scrollTop = 0; vp.dispatchEvent(new Event('scroll')); return false; }
                vp.scrollTop = Math.min(maxScroll, next);
                vp.dispatchEvent(new Event('scroll'));
                return true;
                """,
                ASSET_VIEWPORT_SEL,
                reset,
            )
        )
    except Exception:
        return False


def _sel_ensure_all_assets_tab(driver, click_fn, check_abort: Callable[[], None]) -> None:
    """If the Add Menu sidebar is currently left on 'Giọng nói', switch back to 'Tất cả' before picking images."""
    try:
        driver.switch_to.default_content()
        res = driver.execute_script(f"return ({_SIDE_NAV_TAB_JS}).apply(null, arguments);", "all", "") or {}
        if res.get("voiceActive") and res.get("found") and not res.get("alreadyActive") and res.get("el") is not None:
            click_fn(driver, res["el"])
            time.sleep(0.45)
    except Exception:
        pass


def _sel_select_flow_voice(
    driver,
    voice_name: str,
    *,
    click_fn,
    step_delay_sec: float,
    timeout_sec: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> str:
    """Open '+' add menu -> click 'Giọng nói' tab -> scroll virtual list & double-click the chosen Flow voice."""
    from selenium.common.exceptions import StaleElementReferenceException
    from selenium.webdriver.common.action_chains import ActionChains

    want_voice = extract_flow_voice_name(voice_name) or str(voice_name or "").strip()
    if not want_voice:
        return ""
    _sel_ensure_add_menu_open(driver, click_fn, check_abort)
    if _sel_wait_for_element(driver, ASSET_LIST_SEL, "", min(15.0, timeout_sec), check_abort) is None:
        raise RuntimeError(f"Không thấy menu thêm thành phần để chọn giọng nói '{want_voice}'.")

    tab_deadline = time.time() + min(15.0, max(5.0, timeout_sec))
    tab_ok = False
    while time.time() < tab_deadline:
        check_abort()
        try:
            driver.switch_to.default_content()
            res = driver.execute_script(f"return ({_SIDE_NAV_TAB_JS}).apply(null, arguments);", "voice", "") or {}
            if res.get("found"):
                if not res.get("alreadyActive") and res.get("el") is not None:
                    click_fn(driver, res["el"])
                    _hold(min(1.5, max(0.4, step_delay_sec)), check_abort)
                tab_ok = True
                break
        except Exception as exc:
            if _is_sel_session_closed(exc):
                raise RuntimeError("Trình duyệt Firefox / tab Google Flow đã bị đóng trong lúc mở mục Giọng nói.") from exc
        time.sleep(0.4)

    if not tab_ok:
        raise RuntimeError("Không tìm thấy mục 'Giọng nói' trong thanh danh mục (+) của Google Flow.")

    deadline = time.time() + max(15.0, float(timeout_sec or 30.0))
    _sel_step_asset_scroll(driver, reset=True)
    time.sleep(0.35)
    scroll_wraps = 0

    while time.time() < deadline:
        check_abort()
        try:
            driver.switch_to.default_content()
            res = driver.execute_script(f"return ({_VOICE_SCAN_JS}).apply(null, arguments);", want_voice, "") or {}
        except Exception as exc:
            if _is_sel_session_closed(exc):
                raise RuntimeError(f"Trình duyệt Firefox / tab Google Flow đã bị đóng trong lúc chọn giọng '{want_voice}'.") from exc
            res = {"found": False}

        if res.get("found") and res.get("el") is not None:
            matched_title = str(res.get("title") or want_voice)
            matched_desc = str(res.get("description") or "")
            el = res["el"]
            try:
                before_state = driver.execute_script(f"return ({_ATTACH_STATE_JS})();") or {}
                before_txt = str(before_state.get("promptText") or "").lower()
                attached = False
                for _ in range(3):
                    check_abort()
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'nearest'});", el)
                    time.sleep(0.15)
                    ActionChains(driver).move_to_element(el).double_click(el).perform()
                    for _chk in range(6):
                        time.sleep(0.25)
                        after_state = driver.execute_script(f"return ({_ATTACH_STATE_JS})();") or {}
                        after_txt = str(after_state.get("promptText") or "").lower()
                        if (
                            (before_state.get("menuOpen") and not after_state.get("menuOpen"))
                            or after_state.get("selectedCount", 0) > before_state.get("selectedCount", 0)
                            or after_state.get("promptAttachCount", 0) > before_state.get("promptAttachCount", 0)
                            or (matched_title.lower() in after_txt and matched_title.lower() not in before_txt)
                        ):
                            attached = True
                            break
                    if attached:
                        break
                    refreshed = driver.execute_script(f"return ({_VOICE_SCAN_JS}).apply(null, arguments);", want_voice, "") or {}
                    if not refreshed.get("el"):
                        break
                    el = refreshed["el"]
                _sel_close_add_menu_if_open(driver)
                desc_suffix = f" ({matched_desc})" if matched_desc else ""
                log_progress("CHỌN GIỌNG FLOW", f"Đã vào mục 'Giọng nói' và double-click chọn giọng: {matched_title}{desc_suffix}")
                return matched_title
            except (StaleElementReferenceException, Exception):
                time.sleep(0.35)
                continue

        scrolled = _sel_step_asset_scroll(driver, reset=False)
        if not scrolled:
            scroll_wraps += 1
            if scroll_wraps >= 3:
                break
        time.sleep(0.35)

    _sel_close_add_menu_if_open(driver)
    raise RuntimeError(f"Không tìm thấy giọng nói '{want_voice}' trong danh sách 'Giọng nói' của Google Flow.")


def _sel_select_asset_by_filename(
    driver,
    target_name: str,
    item_sel: str,
    snapshot: dict[str, Any],
    timeout_sec: float,
    click_fn,
    check_abort: Callable[[], None],
) -> str:
    from selenium.common.exceptions import StaleElementReferenceException
    from selenium.webdriver.common.action_chains import ActionChains

    _sel_ensure_add_menu_open(driver, click_fn, check_abort)
    if _sel_wait_for_element(driver, ASSET_LIST_SEL, "", min(15.0, timeout_sec), check_abort) is None:
        raise RuntimeError("Không thấy danh sách thành phần (flow-add-menu-asset-list) để chọn ảnh.")
    _sel_ensure_all_assets_tab(driver, click_fn, check_abort)

    prev_srcs = list(snapshot.get("srcs") or [])
    had_match = bool(snapshot.get("had_match", False))
    start = time.time()
    deadline = start + max(15.0, float(timeout_sec or 45.0))
    _sel_step_asset_scroll(driver, reset=True)
    last_scroll_ts = start

    while time.time() < deadline:
        check_abort()
        elapsed = time.time() - start
        allow_existing = (not had_match) or elapsed >= 10.0
        allow_empty_src = (not had_match) and elapsed >= 3.0
        try:
            driver.switch_to.default_content()
            res = driver.execute_script(
                f"return ({_ASSET_SCAN_JS}).apply(null, arguments);",
                target_name,
                prev_srcs,
                allow_existing,
                allow_empty_src,
                item_sel,
                "",
            )
        except Exception:
            res = None

        if res and res.get("found") and res.get("el") is not None:
            matched_title = str(res.get("title") or target_name)
            el = res["el"]
            try:
                before_state = driver.execute_script(f"return ({_ATTACH_STATE_JS})();") or {}
                for _ in range(3):
                    check_abort()
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'nearest'});", el)
                    time.sleep(0.15)
                    ActionChains(driver).move_to_element(el).double_click(el).perform()
                    for _chk in range(6):
                        time.sleep(0.25)
                        after_state = driver.execute_script(f"return ({_ATTACH_STATE_JS})();") or {}
                        if (
                            (before_state.get("menuOpen") and not after_state.get("menuOpen"))
                            or after_state.get("selectedCount", 0) > before_state.get("selectedCount", 0)
                            or after_state.get("promptAttachCount", 0) > before_state.get("promptAttachCount", 0)
                            or (before_state.get("genDisabled") is True and after_state.get("genDisabled") is False)
                        ):
                            return matched_title
                    # Re-query fresh in case Angular updated the row after click
                    refreshed = driver.execute_script(
                        f"return ({_ASSET_SCAN_JS}).apply(null, arguments);",
                        target_name,
                        prev_srcs,
                        True,
                        True,
                        item_sel,
                        "",
                    )
                    if not refreshed or not refreshed.get("el"):
                        break
                    el = refreshed["el"]
                return matched_title
            except (StaleElementReferenceException, Exception):
                time.sleep(0.4)
                continue

        if elapsed >= 4.0 and (time.time() - last_scroll_ts) >= 1.2:
            _sel_step_asset_scroll(driver, reset=False)
            last_scroll_ts = time.time()
        time.sleep(0.5)

    raise RuntimeError(f"Hết {int(timeout_sec)}s không tìm thấy ảnh '{target_name}' trong danh sách thành phần.")


def _sel_select_generated_asset(
    driver,
    *,
    target_src: str,
    target_label: str,
    prev_ids: set[str],
    uploaded_names: list[str],
    item_sel: str,
    timeout_sec: float,
    click_fn,
    check_abort: Callable[[], None],
) -> tuple[str, str]:
    """Select the freshly AI-generated image directly from Flow's add-menu asset list without re-uploading."""
    from selenium.common.exceptions import StaleElementReferenceException
    from selenium.webdriver.common.action_chains import ActionChains

    _sel_ensure_add_menu_open(driver, click_fn, check_abort)
    if _sel_wait_for_element(driver, ASSET_LIST_SEL, "", min(15.0, timeout_sec), check_abort) is None:
        raise RuntimeError("Không thấy danh sách thành phần (flow-add-menu-asset-list) để chọn ảnh AI vừa tạo.")
    _sel_ensure_all_assets_tab(driver, click_fn, check_abort)

    start = time.time()
    deadline = start + max(15.0, float(timeout_sec or 45.0))
    _sel_step_asset_scroll(driver, reset=True)
    last_scroll_ts = start

    while time.time() < deadline:
        check_abort()
        elapsed = time.time() - start
        allow_fallback = elapsed >= 3.0
        try:
            driver.switch_to.default_content()
            res = driver.execute_script(
                f"return ({_GEN_ASSET_SCAN_JS}).apply(null, arguments);",
                target_src,
                target_label,
                list(prev_ids),
                list(uploaded_names),
                allow_fallback,
                item_sel,
                "",
            )
        except Exception as exc:
            if _is_sel_session_closed(exc):
                raise RuntimeError("Trình duyệt Firefox / tab Google Flow đã bị đóng hoặc dừng đột ngột trong lúc chọn ảnh AI vừa tạo.") from exc
            res = None

        if isinstance(res, dict) and res.get("found") and res.get("el") is not None:
            matched_title = str(res.get("title") or target_label or "ảnh AI mới nhất")
            match_by = str(res.get("matchBy") or "match")
            el = res["el"]
            try:
                before_state = driver.execute_script(f"return ({_ATTACH_STATE_JS})();") or {}
                for _ in range(3):
                    check_abort()
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'nearest'});", el)
                    time.sleep(0.15)
                    ActionChains(driver).move_to_element(el).double_click(el).perform()
                    for _chk in range(6):
                        time.sleep(0.25)
                        after_state = driver.execute_script(f"return ({_ATTACH_STATE_JS})();") or {}
                        if (
                            (before_state.get("menuOpen") and not after_state.get("menuOpen"))
                            or after_state.get("selectedCount", 0) > before_state.get("selectedCount", 0)
                            or after_state.get("promptAttachCount", 0) > before_state.get("promptAttachCount", 0)
                            or (before_state.get("genDisabled") is True and after_state.get("genDisabled") is False)
                        ):
                            return matched_title, match_by
                    refreshed = driver.execute_script(
                        f"return ({_GEN_ASSET_SCAN_JS}).apply(null, arguments);",
                        target_src,
                        target_label,
                        list(prev_ids),
                        list(uploaded_names),
                        True,
                        item_sel,
                        "",
                    )
                    if not isinstance(refreshed, dict) or not refreshed.get("el"):
                        break
                    el = refreshed["el"]
                return matched_title, match_by
            except (StaleElementReferenceException, Exception) as exc_c:
                if _is_sel_session_closed(exc_c):
                    raise RuntimeError("Trình duyệt Firefox / tab Google Flow đã bị đóng hoặc dừng đột ngột trong lúc chọn ảnh AI vừa tạo.") from exc_c
                time.sleep(0.4)
                continue

        if elapsed >= 4.0 and (time.time() - last_scroll_ts) >= 1.2:
            _sel_step_asset_scroll(driver, reset=False)
            last_scroll_ts = time.time()
        time.sleep(0.5)

    hint = target_label or target_src[:48] or "ảnh AI mới nhất"
    raise RuntimeError(f"Hết {int(timeout_sec)}s không tìm thấy ảnh AI vừa tạo ('{hint}') trong danh sách thành phần.")


def _sel_scroll_grid_top(driver) -> bool:
    try:
        driver.switch_to.default_content()
        return bool(
            driver.execute_script(
                "const vp = document.querySelector(arguments[0]); if (vp && vp.scrollTop > 4) { vp.scrollTop = 0; return true; } return false;",
                RESULT_GRID_VIEWPORT_SEL,
            )
        )
    except Exception:
        return False


def _sel_collect_grid_media_ids(driver, media_kind: str = "all") -> set[str]:
    try:
        driver.switch_to.default_content()
        if _sel_scroll_grid_top(driver):
            time.sleep(0.18)
        vals = driver.execute_script(f"return ({_COLLECT_GRID_MEDIA_IDS_JS})(arguments[0]);", media_kind) or []
        return {str(v) for v in vals if v}
    except Exception:
        return set()


def _sel_scan_result_error(driver, media_kind: str) -> dict[str, Any]:
    try:
        driver.switch_to.default_content()
        res = driver.execute_script(
            f"return ({_RESULT_ERROR_SCAN_JS}).apply(null, arguments);",
            media_kind,
            "",
            "",
        )
        return dict(res) if isinstance(res, dict) else {}
    except Exception:
        return {}


def _sel_count_result_errors(driver, media_kind: str) -> int:
    return int(_sel_scan_result_error(driver, media_kind).get("count") or 0)


def _sel_handle_result_error(
    driver,
    *,
    media_kind: str,
    initial_count: int,
    baseline: int,
    retries: int,
    max_retries: int,
    last_retry_ts: float,
    step_delay_sec: float,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
) -> tuple[bool, int, int, float]:
    from selenium.common.exceptions import StaleElementReferenceException
    from selenium.webdriver.common.action_chains import ActionChains

    res = _sel_scan_result_error(driver, media_kind)
    count = int(res.get("count") or 0)
    has_busy = bool(res.get("hasBusy"))
    now_ts = time.time()
    next_baseline = _compute_error_baseline(
        count=count,
        baseline=baseline,
        initial_count=initial_count,
        retries=retries,
        has_busy=has_busy,
        last_retry_ts=last_retry_ts,
        now_ts=now_ts,
    )
    if not res.get("found") or count <= next_baseline:
        return False, next_baseline, retries, last_retry_ts

    kind_vi = "video" if media_kind == "video" else "ảnh"
    err_text = str(res.get("fullText") or res.get("message") or res.get("title") or "Không thành công").strip()
    if _is_non_retryable_flow_error(err_text):
        raise RuntimeError(
            f"Google Flow dừng do cảnh báo/chặn (không tự thử lại): {err_text}"
        )
    if max_retries <= 0 or retries >= max_retries:
        raise RuntimeError(
            f"Google Flow báo lỗi tạo {kind_vi} (đã thử lại {retries}/{max_retries} lần): {err_text}"
        )
    err_el = res.get("errEl")
    retry_btn = res.get("retryBtn")
    if retry_btn is None or res.get("retryDisabled"):
        raise RuntimeError(
            f"Google Flow báo lỗi tạo {kind_vi} (không có nút Thử lại khả dụng): {err_text}"
        )

    next_retries = retries + 1
    log_progress(
        "THỬ LẠI FLOW",
        f"Kết quả tạo {kind_vi} báo lỗi tạm thời ({err_text[:120]}) — hover và bấm 'Thử lại' ({next_retries}/{max_retries})...",
    )
    clicked = False
    for attempt in range(2):
        try:
            if err_el is not None:
                driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'nearest'});", err_el)
                time.sleep(0.15)
                try:
                    ActionChains(driver).move_to_element(err_el).perform()
                    time.sleep(0.25)
                except Exception:
                    pass
            try:
                retry_btn.click()
            except StaleElementReferenceException:
                raise
            except Exception:
                driver.execute_script("arguments[0].click();", retry_btn)
            clicked = True
            break
        except StaleElementReferenceException:
            if attempt == 0:
                refreshed = _sel_scan_result_error(driver, media_kind)
                err_el = refreshed.get("errEl")
                retry_btn = refreshed.get("retryBtn")
                if retry_btn is None:
                    break
                continue
        except Exception:
            break
    if not clicked:
        raise RuntimeError(
            f"Không thể bấm nút 'Thử lại' trên ô lỗi tạo {kind_vi}: {err_text}"
        )
    if step_delay_sec > 0:
        _hold(step_delay_sec, check_abort)
    return True, max(next_baseline, count), next_retries, time.time()


def _sel_wait_and_download_image(
    driver,
    *,
    tile_sel: str,
    prev_ids: set[str],
    uploaded_names: list[str],
    download_dir: str,
    timeout_sec: float,
    download_url_fn,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
    prev_error_count: int = 0,
    max_error_retries: int = DEFAULT_MAX_ERROR_RETRIES,
    step_delay_sec: float = DEFAULT_STEP_DELAY_SEC,
    save_dir: str = "",
    skip_download: bool = False,
    meta_out: dict[str, str] | None = None,
) -> tuple[str, str]:
    from selenium.common.exceptions import StaleElementReferenceException
    from selenium.webdriver.common.action_chains import ActionChains

    target_dir = save_dir or download_dir
    os.makedirs(target_dir, exist_ok=True)
    home_dl = os.path.expanduser("~/Downloads")
    start = time.time()
    win_sec = max(20.0, float(timeout_sec or 180.0))
    deadline = start + win_sec
    last_log = start
    init_err_count = max(0, int(prev_error_count or 0))
    err_baseline = init_err_count
    err_retries = 0
    last_retry_ts = 0.0
    _sel_scroll_grid_top(driver)

    while time.time() < deadline:
        check_abort()
        elapsed = time.time() - start
        if elapsed - (last_log - start) >= 15.0:
            log_progress("CHỜ ẢNH AI", f"Đang chờ ảnh mới tạo xong... ({int(elapsed)}s/{int(timeout_sec)}s)")
            last_log = time.time()
        try:
            driver.switch_to.default_content()
            res = driver.execute_script(
                f"return ({_RESULT_IMAGE_SCAN_JS}).apply(null, arguments);",
                list(prev_ids),
                list(uploaded_names),
                tile_sel,
                "",
            )
        except Exception as exc:
            if _is_sel_session_closed(exc):
                raise RuntimeError("Trình duyệt Firefox / tab Google Flow đã bị đóng hoặc dừng đột ngột trong lúc chờ tải ảnh.") from exc
            res = None

        if not res or not res.get("found") or res.get("tile") is None:
            retried, err_baseline, err_retries, last_retry_ts = _sel_handle_result_error(
                driver,
                media_kind="image",
                initial_count=init_err_count,
                baseline=err_baseline,
                retries=err_retries,
                max_retries=max_error_retries,
                last_retry_ts=last_retry_ts,
                step_delay_sec=step_delay_sec,
                log_progress=log_progress,
                check_abort=check_abort,
            )
            if retried:
                deadline = time.time() + win_sec
                continue
            _sel_scroll_grid_top(driver)
            time.sleep(1.0)
            continue

        media_id = str(res.get("mediaId") or "")
        src = str(res.get("src") or "")
        label = str(res.get("label") or "").strip()
        if meta_out is not None:
            meta_out.update({
                "media_id": media_id,
                "src": src,
                "norm_src": _norm_asb_url(src),
                "label": label,
                "key": media_id or src,
            })
        if skip_download:
            lbl_note = f", '{label[:40]}'" if label else ""
            log_progress(
                "CHỜ ẢNH AI",
                f"Phát hiện ảnh AI mới (id={media_id[:8] or 'n/a'}{lbl_note}) — dùng trực tiếp trên Flow (không tải về/upload lại).",
            )
            return "", (media_id or src)
        tile_el = res.get("tile")
        img_el = res.get("img")
        dl_btn = res.get("dlBtn")
        batch_dl_btn = res.get("batchDlBtn")
        log_progress("TẢI ẢNH AI", f"Phát hiện ảnh mới (id={media_id[:8] or 'n/a'}), đang tải bản gốc...")
        saved_path = ""
        # Primary: fetch full-resolution authenticated URL (=s0 then original src) directly
        # without clicking narrow Grid tiles (avoids opening lightbox or leaving menu backdrops open).
        if src:
            for cand_url in _full_res_asb_candidates(src):
                tmp_dest = os.path.join(target_dir, f".tmp_flowgen_{uuid.uuid4().hex[:6]}")
                try:
                    if download_url_fn(driver, cand_url, tmp_dest) and os.path.isfile(tmp_dest):
                        with open(tmp_dest, "rb") as f:
                            head = f.read(16)
                        ext = _detect_image_ext(head)
                        if ext and os.path.getsize(tmp_dest) > 2000:
                            dest = _build_gen_image_path(target_dir, ext)
                            shutil.move(tmp_dest, dest)
                            saved_path = dest
                            break
                except Exception:
                    pass
                finally:
                    if os.path.exists(tmp_dest):
                        try:
                            os.remove(tmp_dest)
                        except OSError:
                            pass

        # Fallback: hover tile and click Flow's own download button
        if not saved_path:
            try:
                before_dl = set(os.listdir(download_dir)) if os.path.isdir(download_dir) else set()
                before_home = set(os.listdir(home_dl)) if os.path.isdir(home_dl) else set()
                driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'nearest'});", tile_el)
                time.sleep(0.2)
                try:
                    ActionChains(driver).move_to_element(tile_el).perform()
                except Exception:
                    pass
                time.sleep(0.3)
                clicked_dl = False
                if dl_btn is not None:
                    try:
                        dl_btn.click()
                        clicked_dl = True
                    except Exception:
                        try:
                            driver.execute_script("arguments[0].click();", dl_btn)
                            clicked_dl = True
                        except Exception:
                            pass
                if clicked_dl:
                    time.sleep(1.2)
                    menu_clicked = False
                    try:
                        menu_item = driver.execute_script(
                            """
                            const items = [...document.querySelectorAll(arguments[0])].filter(e => {
                                const st = window.getComputedStyle(e);
                                const r = e.getBoundingClientRect();
                                return st.display !== 'none' && st.visibility !== 'hidden' && r.width > 0 && r.height > 0;
                            });
                            return items.length ? items[0] : null;
                            """,
                            MENU_ITEM_SEL,
                        )
                        if menu_item is not None:
                            try:
                                menu_item.click()
                            except Exception:
                                driver.execute_script("arguments[0].click();", menu_item)
                            menu_clicked = True
                    except Exception:
                        pass
                    nf = _wait_for_new_image_download(download_dir, before_dl, timeout_sec=(18.0 if menu_clicked else 10.0))
                    if not nf and os.path.isdir(home_dl):
                        nf = _wait_for_new_image_download(home_dl, before_home, timeout_sec=4.0)
                    if not nf and batch_dl_btn is not None:
                        try:
                            driver.execute_script("arguments[0].click();", batch_dl_btn)
                            nf = _wait_for_new_image_download(download_dir, before_dl, timeout_sec=12.0)
                            if not nf and os.path.isdir(home_dl):
                                nf = _wait_for_new_image_download(home_dl, before_home, timeout_sec=4.0)
                        except Exception:
                            pass
                    if nf:
                        ext = os.path.splitext(nf)[1] or ".png"
                        dest = _build_gen_image_path(target_dir, ext)
                        shutil.move(nf, dest)
                        if os.path.exists(dest) and os.path.getsize(dest) > 2000:
                            saved_path = dest
            except (StaleElementReferenceException, Exception):
                pass
            finally:
                _sel_dismiss_stray_overlays(driver)

        if not saved_path and img_el is not None:
            try:
                dest = _build_gen_image_path(target_dir, ".png")
                img_el.screenshot(dest)
                if os.path.exists(dest) and os.path.getsize(dest) > 2000:
                    saved_path = dest
            except Exception:
                pass

        if saved_path:
            return saved_path, (media_id or src)
        time.sleep(1.5)

    raise RuntimeError(f"Hết {int(timeout_sec)}s chưa thấy ảnh AI mới tạo xong trong khu vực kết quả.")


def _sel_wait_and_download_video(
    driver,
    *,
    tile_sel: str,
    prev_ids: set[str],
    save_path: str,
    download_dir: str,
    timeout_sec: float,
    wait_new_dl_fn,
    download_blob_fn,
    download_url_fn,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
    prev_error_count: int = 0,
    max_error_retries: int = DEFAULT_MAX_ERROR_RETRIES,
    step_delay_sec: float = DEFAULT_STEP_DELAY_SEC,
) -> tuple[str, list[str]]:
    from selenium.common.exceptions import StaleElementReferenceException
    from selenium.webdriver.common.action_chains import ActionChains

    home_dl = os.path.expanduser("~/Downloads")
    out_dir = os.path.dirname(os.path.abspath(save_path))
    os.makedirs(out_dir, exist_ok=True)
    closed_msg = "Trình duyệt Firefox / tab Google Flow đã bị đóng hoặc dừng đột ngột trong lúc chờ tải video."
    prev_norm = {_norm_asb_url(v) for v in (prev_ids or set()) if v} | {str(v).strip() for v in (prev_ids or set()) if v}

    def _sel_try_direct(vid_url: str, fail_reasons: list[str]) -> str:
        vu = str(vid_url or "").strip()
        if not vu or not vu.startswith(("http://", "https://", "blob:")):
            return ""
        tmp_dest = os.path.join(out_dir, f".tmp_flowvid_{uuid.uuid4().hex[:6]}")
        try:
            ok = download_blob_fn(driver, vu, tmp_dest) if vu.startswith("blob:") else download_url_fn(driver, vu, tmp_dest)
            ext = _is_valid_video_file(tmp_dest, min_bytes=10000) if ok else ""
            if ext:
                dest = _resolve_video_save_path(save_path, ext)
                os.replace(tmp_dest, dest)
                return dest
            fail_reasons.append("direct invalid/empty")
        except Exception as exc:
            if _is_sel_session_closed(exc):
                raise RuntimeError(closed_msg) from exc
            fail_reasons.append(f"direct err={type(exc).__name__}")
        finally:
            if os.path.exists(tmp_dest):
                try:
                    os.remove(tmp_dest)
                except OSError:
                    pass
        return ""

    start = time.time()
    win_sec = max(30.0, float(timeout_sec or 600.0))
    deadline = start + win_sec
    last_log = start
    init_err_count = max(0, int(prev_error_count or 0))
    err_baseline = init_err_count
    err_retries = 0
    last_retry_ts = 0.0
    last_wake_ts = 0.0
    last_diag: dict[str, Any] = {}
    last_scan_err = ""
    _sel_scroll_grid_top(driver)

    while time.time() < deadline:
        check_abort()
        elapsed = time.time() - start
        if elapsed - (last_log - start) >= 20.0:
            if last_scan_err:
                diag_note = f" [scan_err: {last_scan_err}]"
            elif last_diag:
                diag_note = f" [{last_diag}]"
            else:
                diag_note = ""
            log_progress("CHỜ VIDEO AI", f"Đang chờ video mới tạo xong... ({int(elapsed)}s/{int(timeout_sec)}s){diag_note}")
            last_log = time.time()
        try:
            driver.switch_to.default_content()
            res = driver.execute_script(
                f"return ({_RESULT_VIDEO_SCAN_JS}).apply(null, arguments);",
                list(prev_ids),
                tile_sel,
                "",
            )
            last_scan_err = ""
        except Exception as exc:
            if _is_sel_session_closed(exc):
                raise RuntimeError(closed_msg) from exc
            last_scan_err = f"{type(exc).__name__}: {str(exc)[:100]}"
            res = None
        if isinstance(res, dict) and isinstance(res.get("diag"), dict):
            last_diag = res["diag"]

        if not res or not res.get("found") or res.get("tile") is None:
            if isinstance(res, dict) and res.get("hasWake") and res.get("wakeTile") is not None and (time.time() - last_wake_ts) >= 5.0:
                last_wake_ts = time.time()
                try:
                    wt = res.get("wakeHoverEl") or res["wakeTile"]
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'nearest'});", wt)
                    ActionChains(driver).move_to_element(wt).perform()
                    time.sleep(0.45)
                except Exception:
                    pass
                continue
            retried, err_baseline, err_retries, last_retry_ts = _sel_handle_result_error(
                driver,
                media_kind="video",
                initial_count=init_err_count,
                baseline=err_baseline,
                retries=err_retries,
                max_retries=max_error_retries,
                last_retry_ts=last_retry_ts,
                step_delay_sec=step_delay_sec,
                log_progress=log_progress,
                check_abort=check_abort,
            )
            if retried:
                deadline = time.time() + win_sec
                continue
            _sel_scroll_grid_top(driver)
            time.sleep(1.5)
            continue

        label_preview = str(res.get("label") or "")[:40]
        tile_el = res.get("tile")
        vid_tile_el = res.get("vidTile") or tile_el
        hover_el = res.get("hoverEl") or vid_tile_el
        dl_btn = res.get("dlBtn")
        batch_dl_btn = res.get("batchDlBtn")
        saved_path = ""
        fail_reasons: list[str] = []
        tried_urls: set[str] = set()

        def _sel_read_src() -> str:
            try:
                return str(
                    driver.execute_script(
                        "const v = arguments[0] && arguments[0].querySelector('video'); const s = v && v.querySelector('source[src]'); return v ? (v.currentSrc || v.src || (s && s.src) || '') : '';",
                        vid_tile_el,
                    )
                    or ""
                ).strip()
            except Exception as exc:
                if _is_sel_session_closed(exc):
                    raise RuntimeError(closed_msg) from exc
                return ""

        cur_vid_url = _sel_read_src()
        if cur_vid_url and (cur_vid_url in prev_norm or _norm_asb_url(cur_vid_url) in prev_norm):
            time.sleep(0.5)
            continue

        log_progress("TẢI VIDEO AI", f"Phát hiện video mới ({label_preview or 'đã xong'}), đang mở chi tiết video để tải xuống...")
        # Primary: hover flow-video-tile > div.container.fluid so the hotbar overlay appears, then click download.
        recycled_old = False
        try:
            driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'nearest'});", hover_el)
            time.sleep(0.2)
            try:
                ActionChains(driver).move_to_element(hover_el).perform()
            except Exception as exc:
                if _is_sel_session_closed(exc):
                    raise RuntimeError(closed_msg) from exc
            time.sleep(0.45)
            fresh_url = _sel_read_src()
            if fresh_url:
                if fresh_url in prev_norm or _norm_asb_url(fresh_url) in prev_norm:
                    recycled_old = True
                else:
                    cur_vid_url = fresh_url
        except Exception as exc:
            if _is_sel_session_closed(exc):
                raise RuntimeError(closed_msg) from exc

        if recycled_old:
            time.sleep(0.5)
            continue

        watch_dirs = [download_dir, out_dir, home_dl]
        before_map = _snapshot_dirs(watch_dirs)
        active_dirs = list(before_map.keys())
        last_sizes: dict[str, tuple[int, float]] = {}
        sb_tracker = _FlowSnackbarTracker()

        def _read_sel_snackbars() -> list[dict[str, Any]]:
            try:
                items = driver.execute_script(f"return ({_READ_FLOW_SNACKBAR_JS})();")
                return items if isinstance(items, list) else []
            except Exception as exc_sb:
                if _is_sel_session_closed(exc_sb):
                    raise RuntimeError(closed_msg) from exc_sb
                return []

        def _sel_try_pick_menu() -> bool:
            try:
                menu_item = driver.execute_script(
                    f"return ({_PICK_VIDEO_MENU_ITEM_JS})(arguments[0]);",
                    MENU_ITEM_SEL,
                )
                if menu_item is not None:
                    menu_label = ""
                    try:
                        menu_label = str(
                            driver.execute_script(
                                "return (arguments[0].innerText || arguments[0].textContent || '').normalize('NFC').replace(/\\s+/g, ' ').trim();",
                                menu_item,
                            )
                            or ""
                        )
                    except Exception:
                        pass
                    try:
                        menu_item.click()
                    except Exception:
                        driver.execute_script("arguments[0].click();", menu_item)
                    if menu_label:
                        log_progress("TẢI VIDEO AI", f"Đã chọn mục tải: {menu_label[:40]}")
                    return True
            except Exception as exc_m:
                if _is_sel_session_closed(exc_m):
                    raise RuntimeError(closed_msg) from exc_m
            return False

        def _await_sel_download(initial_base_wait: float, *, allow_menu: bool) -> str:
            menu_clicked = False
            if allow_menu:
                for tick in range(8):
                    check_abort()
                    hit = _poll_new_video_in_dirs(before_map, last_sizes) or ""
                    if hit:
                        return hit
                    _poll_flow_snackbar_with_log(
                        sb_tracker, _read_sel_snackbars, log_progress, fail_reasons, waited_sec=tick * 0.3
                    )
                    if sb_tracker.error:
                        return ""
                    if tick in (1, 3, 5, 7) and not menu_clicked and not sb_tracker.busy and not sb_tracker.done:
                        menu_clicked = _sel_try_pick_menu()
                        if menu_clicked:
                            break
                    time.sleep(0.3)
            wait_start = time.time()
            base_wait = FLOW_VIDEO_DL_MENU_WAIT_SEC if menu_clicked else initial_base_wait
            last_menu_try = 0.0
            while True:
                now_ts = time.time()
                waited = now_ts - wait_start
                if waited >= FLOW_VIDEO_DL_MAX_WAIT_SEC:
                    return ""
                check_abort()
                hit = _poll_new_video_in_dirs(before_map, last_sizes) or ""
                if hit:
                    return hit
                _poll_flow_snackbar_with_log(
                    sb_tracker, _read_sel_snackbars, log_progress, fail_reasons, waited_sec=waited
                )
                if sb_tracker.error:
                    return ""
                if (
                    allow_menu
                    and not menu_clicked
                    and waited < 12.0
                    and not sb_tracker.busy
                    and not sb_tracker.done
                    and (now_ts - last_menu_try) >= 1.0
                ):
                    last_menu_try = now_ts
                    if _sel_try_pick_menu():
                        menu_clicked = True
                        base_wait = max(base_wait, FLOW_VIDEO_DL_MENU_WAIT_SEC)
                        wait_start = time.time()
                        continue
                in_progress = sb_tracker.is_recently_busy(now_ts) or _has_partial_download_in_dirs(active_dirs)
                if sb_tracker.done:
                    if not in_progress and (now_ts - sb_tracker.done_ts) >= FLOW_VIDEO_DL_SNACKBAR_GRACE_SEC:
                        return ""
                elif waited >= base_wait and not in_progress:
                    return ""
                time.sleep(0.35)

        in_detail = False
        detail_vid_urls: list[str] = []
        pre_dl_held = False

        def _hold_before_sel_download() -> bool:
            nonlocal pre_dl_held
            if pre_dl_held:
                return False
            pre_dl_held = True
            hold_sec = max(0.0, float(FLOW_VIDEO_DL_PRE_CLICK_HOLD_SEC or 0.0))
            if hold_sec <= 0.0:
                return False
            log_progress(
                "TẢI VIDEO AI",
                f"Đang chờ {hold_sec:g}s trước khi bấm nút tải để video & trình phát nạp ổn định...",
            )
            _hold(hold_sec, check_abort)
            return True

        def _sel_find_detail_dl_btn():
            try:
                return driver.execute_script(f"return ({_FIND_DETAIL_VID_DL_BTN_JS})(arguments[0]);", DETAIL_VID_DL_BTN_SEL)
            except Exception as exc_d:
                if _is_sel_session_closed(exc_d):
                    raise RuntimeError(closed_msg) from exc_d
                return None

        def _sel_find_detail_back_btn():
            try:
                return driver.execute_script(
                    """
                    const sel = arguments[0];
                    const items = [...document.querySelectorAll(sel)].filter(el => {
                        if (!el || el.disabled) return false;
                        const r = el.getBoundingClientRect();
                        if (!r || r.width <= 0 || r.height <= 0) return false;
                        const st = window.getComputedStyle(el);
                        return Boolean(st && st.display !== 'none' && st.visibility !== 'hidden' && parseFloat(st.opacity || '1') > 0.05);
                    });
                    return items[0] || null;
                    """,
                    DETAIL_BACK_BTN_SEL,
                )
            except Exception as exc_b:
                if _is_sel_session_closed(exc_b):
                    raise RuntimeError(closed_msg) from exc_b
                return None

        def _sel_read_detail_video_urls() -> list[str]:
            try:
                raw = driver.execute_script(f"return ({_READ_DETAIL_VIDEO_URLS_JS})();")
                return [str(u).strip() for u in (raw or []) if str(u or "").strip()]
            except Exception as exc_u:
                if _is_sel_session_closed(exc_u):
                    raise RuntimeError(closed_msg) from exc_u
                return []

        def _sel_leave_detail_view(*, quiet: bool = False) -> None:
            nonlocal in_detail
            if not in_detail:
                return
            try:
                _sel_dismiss_stray_overlays(driver)
            except Exception:
                pass
            exited = False
            try:
                back_el = _sel_find_detail_back_btn()
                if back_el is not None:
                    clicked_back = False
                    try:
                        back_el.click()
                        clicked_back = True
                    except Exception as exc_b:
                        if _is_sel_session_closed(exc_b):
                            in_detail = False
                            return
                        try:
                            driver.execute_script("arguments[0].click();", back_el)
                            clicked_back = True
                        except Exception as exc_b2:
                            if _is_sel_session_closed(exc_b2):
                                in_detail = False
                                return
                    if clicked_back:
                        for _ in range(24):
                            if _sel_find_detail_back_btn() is None:
                                exited = True
                                break
                            time.sleep(0.25)
                else:
                    exited = True
                if not exited and hasattr(driver, "back"):
                    driver.back()
                    for _ in range(12):
                        if _sel_find_detail_back_btn() is None:
                            exited = True
                            break
                        time.sleep(0.25)
                if exited:
                    time.sleep(0.35)
            except Exception:
                pass
            in_detail = False
            if not quiet:
                if exited:
                    log_progress("TẢI VIDEO AI", "Đã bấm nút quay lại để về giao diện dự án.")
                else:
                    log_progress("TẢI VIDEO AI", "⚠️ Chưa xác nhận thoát khỏi trang chi tiết sau khi bấm nút quay lại.")

        try:
            before_dl = set(os.listdir(download_dir)) if os.path.isdir(download_dir) else set()
            before_home = set(os.listdir(home_dl)) if os.path.isdir(home_dl) else set()
            nf = ""
            clicked_dl = False
            click_via = ""

            # Primary: click the center of the video tile to open the detail view and click the top-right download button.
            sb_tracker.snapshot_initial(_read_sel_snackbars())
            for open_try in range(2):
                check_abort()
                try:
                    if open_try == 0:
                        ActionChains(driver).move_to_element(hover_el).click().perform()
                    else:
                        driver.execute_script(
                            "const t = arguments[0]; const m = t && (t.querySelector('video') || t.querySelector('img.thumbnail') || t); if (m) m.click();",
                            hover_el,
                        )
                except Exception as exc_o:
                    if _is_sel_session_closed(exc_o):
                        raise RuntimeError(closed_msg) from exc_o
                wait_ticks = 20 if open_try == 0 else 16
                for _ in range(wait_ticks):
                    check_abort()
                    nf = _poll_new_video_in_dirs(before_map, last_sizes) or ""
                    if nf:
                        break
                    if _sel_find_detail_back_btn() is not None or _sel_find_detail_dl_btn() is not None:
                        in_detail = True
                        break
                    time.sleep(0.25)
                if in_detail or nf:
                    break

            if in_detail and not nf:
                log_progress(
                    "TẢI VIDEO AI",
                    f"Đã mở trang chi tiết video ({label_preview or 'video mới'}), đang tìm nút 'Tải nội dung nghe nhìn xuống'...",
                )
                detail_dl_el = _sel_find_detail_dl_btn()
                if detail_dl_el is None:
                    for _ in range(8):
                        check_abort()
                        detail_dl_el = _sel_find_detail_dl_btn()
                        if detail_dl_el is not None:
                            break
                        time.sleep(0.25)
                if _hold_before_sel_download():
                    refreshed_el = _sel_find_detail_dl_btn()
                    if refreshed_el is not None:
                        detail_dl_el = refreshed_el
                raw_det_urls = _sel_read_detail_video_urls()
                detail_vid_urls = [u for u in raw_det_urls if u not in prev_norm and _norm_asb_url(u) not in prev_norm]
                if detail_vid_urls and not cur_vid_url:
                    cur_vid_url = detail_vid_urls[0]
                if raw_det_urls and not detail_vid_urls and not cur_vid_url:
                    recycled_old = True
                elif detail_dl_el is not None:
                    sb_tracker.snapshot_initial(_read_sel_snackbars())
                    try:
                        detail_dl_el.click()
                        clicked_dl = True
                        click_via = "detail_click"
                    except Exception as exc:
                        if _is_sel_session_closed(exc):
                            raise RuntimeError(closed_msg) from exc
                        try:
                            driver.execute_script("arguments[0].click();", detail_dl_el)
                            clicked_dl = True
                            click_via = "detail_js_click"
                        except Exception as exc2:
                            if _is_sel_session_closed(exc2):
                                raise RuntimeError(closed_msg) from exc2
                            fail_reasons.append(f"detail dl_btn click err={type(exc2).__name__}")
                    if clicked_dl:
                        log_progress(
                            "TẢI VIDEO AI",
                            f"Đã bấm nút 'Tải nội dung nghe nhìn xuống' ({label_preview or 'video mới'}) [{click_via}], đang chờ menu chất lượng / lưu file & popup xác nhận...",
                        )
                        nf = _await_sel_download(FLOW_VIDEO_DL_BASE_WAIT_SEC, allow_menu=True)
                        if not nf and callable(wait_new_dl_fn) and not sb_tracker.error:
                            nf = wait_new_dl_fn(download_dir, before_dl, timeout_sec=0.5) or ""
                            if not nf and os.path.isdir(home_dl):
                                nf = wait_new_dl_fn(home_dl, before_home, timeout_sec=0.5) or ""
                else:
                    fail_reasons.append("no detail dl_btn")
                if not nf and not recycled_old:
                    for u in _sel_read_detail_video_urls():
                        if u not in detail_vid_urls and u not in prev_norm and _norm_asb_url(u) not in prev_norm:
                            detail_vid_urls.append(u)
            elif not nf:
                if _hold_before_sel_download():
                    dl_btn = None
                # Re-query download button inside hover container after hover in case hotbar is lazy-rendered
                if dl_btn is None:
                    try:
                        dl_btn = driver.execute_script(
                            "return (arguments[0] && arguments[0].querySelector(arguments[2])) || (arguments[1] && arguments[1].querySelector(arguments[2])) || null;",
                            hover_el,
                            vid_tile_el,
                            RESULT_VID_DL_BTN_SEL,
                        )
                    except Exception:
                        dl_btn = None
                if dl_btn is not None:
                    sb_tracker.snapshot_initial(_read_sel_snackbars())
                    try:
                        dl_btn.click()
                        clicked_dl = True
                        click_via = "click"
                    except Exception as exc:
                        if _is_sel_session_closed(exc):
                            raise RuntimeError(closed_msg) from exc
                        try:
                            ActionChains(driver).move_to_element(hover_el).perform()
                            time.sleep(0.3)
                            dl_btn.click()
                            clicked_dl = True
                            click_via = "hover+click"
                        except Exception as exc2:
                            if _is_sel_session_closed(exc2):
                                raise RuntimeError(closed_msg) from exc2
                            try:
                                driver.execute_script("arguments[0].click();", dl_btn)
                                clicked_dl = True
                                click_via = "js_click"
                            except Exception as exc3:
                                if _is_sel_session_closed(exc3):
                                    raise RuntimeError(closed_msg) from exc3
                                fail_reasons.append(f"dl_btn click err={type(exc3).__name__}")
                else:
                    fail_reasons.append("no dl_btn")
                if clicked_dl:
                    via_note = f" [{click_via}]" if click_via == "js_click" else ""
                    log_progress(
                        "TẢI VIDEO AI",
                        f"Đã hover & bấm nút Tải xuống ({label_preview or 'video mới'}){via_note}, đang chờ lưu file & popup xác nhận...",
                    )
                    nf = _await_sel_download(FLOW_VIDEO_DL_BASE_WAIT_SEC, allow_menu=True)
                    if not nf and callable(wait_new_dl_fn) and not sb_tracker.error:
                        nf = wait_new_dl_fn(download_dir, before_dl, timeout_sec=0.5) or ""
                        if not nf and os.path.isdir(home_dl):
                            nf = wait_new_dl_fn(home_dl, before_home, timeout_sec=0.5) or ""
                if not nf and batch_dl_btn is not None:
                    try:
                        sb_tracker.reset(_read_sel_snackbars())
                        driver.execute_script("arguments[0].click();", batch_dl_btn)
                        log_progress("TẢI VIDEO AI", "Thử bấm nút Tải xuống của batch, đang chờ lưu file & popup xác nhận...")
                        nf = _await_sel_download(FLOW_VIDEO_DL_BASE_WAIT_SEC, allow_menu=True)
                        if not nf and callable(wait_new_dl_fn) and not sb_tracker.error:
                            nf = wait_new_dl_fn(download_dir, before_dl, timeout_sec=0.5) or ""
                            if not nf and os.path.isdir(home_dl):
                                nf = wait_new_dl_fn(home_dl, before_home, timeout_sec=0.5) or ""
                    except Exception as exc:
                        if str(exc) == "USER_CANCEL":
                            raise
                        if _is_sel_session_closed(exc) or (isinstance(exc, RuntimeError) and str(exc).startswith(closed_msg)):
                            raise RuntimeError(closed_msg) from exc
            if nf and not recycled_old:
                ext = os.path.splitext(nf)[1].lower() or ".mp4"
                dest = _resolve_video_save_path(save_path, ext)
                shutil.move(nf, dest)
                if os.path.exists(dest) and os.path.getsize(dest) > 5000:
                    saved_path = dest
                    _wait_flow_snackbar_after_save(
                        sb_tracker=sb_tracker,
                        read_fn=_read_sel_snackbars,
                        sleep_fn=time.sleep,
                        is_closed_fn=lambda exc_i: (exc_i is not None and (_is_sel_session_closed(exc_i) or (isinstance(exc_i, RuntimeError) and str(exc_i).startswith(closed_msg)))),
                        check_abort=check_abort,
                        watch_dirs=active_dirs,
                        saved_path=saved_path,
                        log_progress=log_progress,
                    )
                    if in_detail:
                        _sel_leave_detail_view()
            elif clicked_dl and not recycled_old:
                fail_reasons.append("no download file")
        except (StaleElementReferenceException, Exception) as exc:
            if str(exc) == "USER_CANCEL":
                raise
            is_closed_exc = _is_sel_session_closed(exc) or (isinstance(exc, RuntimeError) and str(exc).startswith(closed_msg))
            if is_closed_exc and not saved_path:
                rec_hit = _poll_new_video_in_dirs(before_map, last_sizes, min_stable_sec=0.0) or ""
                if rec_hit:
                    try:
                        ext = os.path.splitext(rec_hit)[1].lower() or ".mp4"
                        dest = _resolve_video_save_path(save_path, ext)
                        shutil.move(rec_hit, dest)
                        if os.path.exists(dest) and os.path.getsize(dest) > 5000:
                            saved_path = dest
                            log_progress("TẢI VIDEO AI", f"Đã khôi phục file video vừa lưu trước khi Firefox đóng: {os.path.basename(dest)}")
                    except Exception:
                        pass
            if is_closed_exc:
                if not saved_path:
                    raise RuntimeError(closed_msg) from exc
            else:
                fail_reasons.append(f"dl err={type(exc).__name__}")
        finally:
            try:
                _sel_dismiss_stray_overlays(driver)
            except Exception:
                pass
            if in_detail:
                _sel_leave_detail_view(quiet=recycled_old)

        if recycled_old:
            time.sleep(0.5)
            continue

        # Fallback: direct fetch using browser cookies if download button did not yield a file.
        if not saved_path:
            for cand in (*detail_vid_urls, str(res.get("vidSrc") or "").strip(), cur_vid_url, _sel_read_src()):
                if cand and cand not in tried_urls and cand not in prev_norm and _norm_asb_url(cand) not in prev_norm:
                    tried_urls.add(cand)
                    saved_path = _sel_try_direct(cand, fail_reasons)
                    if saved_path:
                        break

        if saved_path:
            seen_keys = [k for k in (res.get("key"), res.get("thumbSrc"), res.get("vidSrc"), cur_vid_url, *detail_vid_urls) if k]
            return saved_path, seen_keys
        reason_txt = "; ".join(fail_reasons[-4:]) or "không rõ nguyên nhân"
        log_progress("TẢI VIDEO AI", f"⚠️ Chưa tải được MP4 lần này ({reason_txt}), sẽ thử lại...")
        time.sleep(2.0)

    diag_tail = f" [scan_err: {last_scan_err}]" if last_scan_err else (f" [{last_diag}]" if last_diag else "")
    raise RuntimeError(f"Hết {int(timeout_sec)}s chưa thấy video AI mới tạo xong trong khu vực kết quả.{diag_tail}")


def _sel_fill_prompt(driver, el, text_to_fill: str, click_fn) -> None:
    from selenium.webdriver.common.action_chains import ActionChains
    from selenium.webdriver.common.keys import Keys

    _sel_close_settings_if_open(driver, click_fn)
    _sel_close_add_menu_if_open(driver)
    click_fn(driver, el)
    tag = (el.tag_name or "").lower()
    if tag in {"textarea", "input"}:
        driver.execute_script(
            """
            const el = arguments[0], val = arguments[1];
            const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
            const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
            if (setter) setter.call(el, val); else el.value = val;
            el.dispatchEvent(new Event('input', {bubbles: true}));
            el.dispatchEvent(new Event('change', {bubbles: true}));
            """,
            el,
            text_to_fill,
        )
        time.sleep(0.2)
        return

    # Contenteditable / ProseMirror editor (supports Vietnamese Unicode cleanly)
    try:
        ActionChains(driver).click(el).key_down(Keys.CONTROL).send_keys("a").key_up(Keys.CONTROL).send_keys(Keys.BACKSPACE).perform()
    except Exception:
        pass
    time.sleep(0.12)
    try:
        driver.execute_script(
            """
            const el = arguments[0], val = arguments[1];
            el.focus();
            const sel = window.getSelection();
            const range = document.createRange();
            range.selectNodeContents(el);
            sel.removeAllRanges();
            sel.addRange(range);
            document.execCommand('insertText', false, val);
            """,
            el,
            text_to_fill,
        )
    except Exception:
        pass
    time.sleep(0.25)
    got = ""
    try:
        got = str(driver.execute_script("return (arguments[0].innerText || arguments[0].textContent || '').trim();", el) or "")
    except Exception:
        got = ""
    if _prompt_present(got, text_to_fill):
        return

    # Fallback: send_keys line-by-line with Shift+Enter so Enter doesn't prematurely submit chat
    ActionChains(driver).click(el).key_down(Keys.CONTROL).send_keys("a").key_up(Keys.CONTROL).send_keys(Keys.BACKSPACE).perform()
    lines = text_to_fill.splitlines() or [text_to_fill]
    for i, line in enumerate(lines):
        if line:
            el.send_keys(line)
        if i < len(lines) - 1:
            ActionChains(driver).key_down(Keys.SHIFT).send_keys(Keys.ENTER).key_up(Keys.SHIFT).perform()
    time.sleep(0.25)


def _run_steps_selenium(
    *,
    session,
    start_url: str,
    steps: list[dict[str, Any]],
    prompt_text: str,
    video_prompt_text: str = "",
    model_path: str,
    garment_path: str,
    save_path: str,
    download_dir: str,
    image_download_dir: str = "",
    initial_generated_image_path: str = "",
    aspect_ratio: str = "9:16",
    image_model: str = DEFAULT_FLOW_IMAGE_MODEL,
    video_model: str = DEFAULT_FLOW_VIDEO_MODEL,
    video_clip_seconds: int = DEFAULT_FLOW_VIDEO_CLIP_SECONDS,
    image_output_count: int = DEFAULT_FLOW_IMAGE_OUTPUT_COUNT,
    flow_voice: str = "",
    step_delay_sec: float = DEFAULT_STEP_DELAY_SEC,
    log_progress: Callable[[str, str], None],
    check_abort: Callable[[], None],
    produced_out: list[str] | None = None,
    initial_seen_video_ids: list[str] | set[str] | None = None,
    seen_video_ids_out: set[str] | None = None,
) -> list[str]:
    from selenium.common.exceptions import StaleElementReferenceException
    from selenium.webdriver.common.action_chains import ActionChains
    from modules.automation.flow_selenium_firefox_bot import (
        _click_element,
        _download_blob_via_async_js,
        _download_url_with_driver_cookies,
        _wait_for_new_download,
    )

    img_dl_dir = image_download_dir or download_dir
    os.makedirs(download_dir, exist_ok=True)
    os.makedirs(img_dl_dir, exist_ok=True)
    driver = session.ensure_open()
    first_sel, first_txt = _resolve_step_locator_parts(steps[0]) if steps else ("", "")
    _sel_open_start_url(driver, start_url, first_sel, first_txt, log_progress, check_abort)
    try:
        session.loaded_url = driver.current_url or start_url
    except Exception:
        session.loaded_url = start_url
    last_project_url = session.loaded_url if "/project/" in (session.loaded_url or "") else ""
    try:
        driver.switch_to.default_content()
        zm = driver.execute_script(
            "return {dpr: window.devicePixelRatio || 1, w: window.innerWidth || 0, h: window.innerHeight || 0};"
        ) or {}
        if zm.get("w") and zm.get("h"):
            log_progress(
                "THU PHÓNG",
                f"Firefox đang ở mức thu phóng ~{int(round(float(zm.get('dpr', 1)) * 100))}% (vùng hiển thị {zm['w']}x{zm['h']} px).",
            )
    except Exception:
        pass

    produced: list[str] = produced_out if produced_out is not None else []
    pre_upload_state: dict[str, dict[str, Any]] = {}
    seed_video_ids: set[str] = {str(v).strip() for v in (initial_seen_video_ids or ()) if str(v or "").strip()}
    pre_submit_media_ids: set[str] = _sel_collect_grid_media_ids(driver)
    pre_submit_video_ids: set[str] = _sel_collect_grid_media_ids(driver, "video") | seed_video_ids
    pre_submit_error_counts: dict[str, int] = {
        "image": _sel_count_result_errors(driver, "image"),
        "video": _sel_count_result_errors(driver, "video"),
    }
    generated_image_path = str(initial_generated_image_path or "").strip()
    generated_asset: dict[str, str] = {}
    pre_image_media_ids: set[str] = set(pre_submit_media_ids)
    target_flow_voice = extract_flow_voice_name(flow_voice)
    voice_attached = False
    has_video_prompt = bool(
        str(video_prompt_text or "").strip()
        or any(str(s.get("action")) == "fill_video_prompt" and str(s.get("value") or "").strip() for s in steps)
    )
    total = len(steps)
    for idx, step in enumerate(steps, start=1):
        check_abort()
        action = str(step.get("action") or "click").strip()
        label = str(step.get("label") or f"Bước {idx}").strip()
        skip_reason = _should_skip_step(
            step,
            model_path=model_path,
            garment_path=garment_path,
            generated_image_path=generated_image_path,
            has_video_prompt=has_video_prompt,
            has_generated_asset=bool(generated_asset),
        )
        if skip_reason:
            log_progress(f"BƯỚC {idx}/{total}", f"Bỏ qua ({label} — {skip_reason}).")
            continue
        if _step_requires_generated_image_hard(step) and not (generated_asset or _has_valid_generated_image(generated_image_path)):
            raise RuntimeError(
                f"Bước {idx} ({label}): chưa tạo/tải được ảnh AI hợp lệ nên dừng trước khi chuyển sang bước tạo video."
            )
        selector, match_text = _resolve_step_locator_parts(step)
        timeout_sec = float(step.get("timeout_sec") or 30)
        raw_wait = step.get("wait_after_sec")
        wait_after = float(step_delay_sec if raw_wait is None or raw_wait == "" else raw_wait)
        value = str(step.get("value") or "")
        log_progress(f"BƯỚC {idx}/{total}", f"{label} ({action})")

        if action == "wait_seconds":
            _hold(float(value or wait_after or 3), check_abort)
            continue

        if action == "focus_chat_box":
            _sel_focus_chat_box(driver, _click_element, timeout_sec, step_delay_sec, log_progress, check_abort)
        elif action == "configure_image_settings":
            _sel_configure_flow_settings(
                driver,
                _click_element,
                mode="image",
                aspect_ratio=aspect_ratio,
                image_model=image_model,
                image_output_count=image_output_count,
                step_delay=step_delay_sec,
                timeout_sec=timeout_sec,
                log_progress=log_progress,
                check_abort=check_abort,
            )
        elif action == "configure_view_settings":
            _sel_configure_view_settings(
                driver,
                _click_element,
                view_mode="grid",
                grid_size=value.strip() or "N",
                step_delay=step_delay_sec,
                timeout_sec=timeout_sec,
                log_progress=log_progress,
                check_abort=check_abort,
            )
        elif action == "configure_video_mode":
            _sel_configure_flow_settings(
                driver,
                _click_element,
                mode="video",
                video_model=normalize_flow_video_model(video_model or DEFAULT_FLOW_VIDEO_MODEL),
                video_clip_seconds=normalize_flow_video_clip_seconds(video_clip_seconds),
                step_delay=step_delay_sec,
                timeout_sec=timeout_sec,
                log_progress=log_progress,
                check_abort=check_abort,
            )
        elif action == "wait_visible":
            if _sel_wait_for_element(driver, selector, match_text, timeout_sec, check_abort) is None:
                raise RuntimeError(f"Bước {idx} ({label}): hết {int(timeout_sec)}s chưa thấy phần tử ({selector or match_text}).")
        elif action == "wait_hidden":
            deadline = time.time() + max(1.0, timeout_sec)
            hidden_ok = False
            while time.time() < deadline:
                check_abort()
                if _sel_find_element(driver, selector, match_text) is None:
                    hidden_ok = True
                    break
                time.sleep(1.0)
            if not hidden_ok:
                raise RuntimeError(f"Bước {idx} ({label}): hết {int(timeout_sec)}s phần tử vẫn đang hiển thị ({selector or match_text}).")
        elif action in {"click", "dblclick"}:
            if _is_submit_generate_step(selector, match_text):
                if _step_requires_generated_image_hard(step) and has_video_prompt:
                    target_vid_mod = normalize_flow_video_model(video_model or DEFAULT_FLOW_VIDEO_MODEL)
                    target_clip_s = normalize_flow_video_clip_seconds(video_clip_seconds)
                    log_progress(
                        f"BƯỚC {idx}/{total}",
                        f"Kiểm tra lại model video '{target_vid_mod}' & độ dài {target_clip_s}s trước khi bấm tạo...",
                    )
                    _sel_configure_flow_settings(
                        driver,
                        _click_element,
                        mode="video",
                        video_model=target_vid_mod,
                        video_clip_seconds=target_clip_s,
                        step_delay=step_delay_sec,
                        timeout_sec=timeout_sec,
                        log_progress=log_progress,
                        check_abort=check_abort,
                    )
                pre_submit_media_ids = _sel_collect_grid_media_ids(driver)
                pre_submit_video_ids = _sel_collect_grid_media_ids(driver, "video") | seed_video_ids
                pre_submit_error_counts = {
                    "image": _sel_count_result_errors(driver, "image"),
                    "video": _sel_count_result_errors(driver, "video"),
                }
            deadline = time.time() + max(1.0, timeout_sec)
            saw_el = False
            clicked = False
            last_err: Exception | None = None
            while time.time() < deadline:
                check_abort()
                el = _sel_find_element(driver, selector, match_text)
                if el is None:
                    time.sleep(0.5)
                    continue
                saw_el = True
                if _sel_is_disabled(driver, el):
                    time.sleep(0.5)
                    continue
                try:
                    _click_element(driver, el)
                    if action == "dblclick":
                        time.sleep(0.25)
                        el2 = _sel_find_element(driver, selector, match_text)
                        if el2 is not None:
                            try:
                                ActionChains(driver).double_click(el2).perform()
                            except Exception:
                                try:
                                    _click_element(driver, el2)
                                except Exception:
                                    pass
                    clicked = True
                    break
                except (StaleElementReferenceException, Exception) as exc:
                    last_err = exc
                    time.sleep(0.35)
            if not clicked:
                if saw_el and last_err is None:
                    raise RuntimeError(f"Bước {idx} ({label}): hết {int(timeout_sec)}s nút vẫn bị vô hiệu hóa/disabled ({selector or match_text}).")
                detail = f" — {last_err}" if last_err else ""
                raise RuntimeError(f"Bước {idx} ({label}): không thể bấm phần tử ({selector or match_text}){detail}.")
        elif action in {"fill_prompt", "fill_video_prompt"}:
            default_txt = video_prompt_text if action == "fill_video_prompt" else prompt_text
            text_to_fill = value.strip() or default_txt
            if not text_to_fill:
                if step.get("optional"):
                    log_progress(f"BƯỚC {idx}/{total}", f"Bỏ qua ({label} — chưa nhập prompt).")
                    continue
                raise RuntimeError(f"Bước {idx} ({label}): chưa có nội dung Prompt để điền.")
            el = _sel_wait_for_element(driver, selector, match_text, timeout_sec, check_abort)
            if el is None:
                raise RuntimeError(f"Bước {idx} ({label}): không tìm thấy ô nhập Prompt ({selector or match_text}).")
            try:
                _sel_fill_prompt(driver, el, text_to_fill, _click_element)
            except StaleElementReferenceException:
                el = _sel_wait_for_element(driver, selector, match_text, min(10.0, timeout_sec), check_abort)
                if el is None:
                    raise RuntimeError(f"Bước {idx} ({label}): ô nhập Prompt bị render lại và không tìm thấy ({selector or match_text}).")
                _sel_fill_prompt(driver, el, text_to_fill, _click_element)
        elif action in {"upload_model", "upload_garment", "upload_generated_image"}:
            if action == "upload_model":
                slot, fpath = "model", model_path
            elif action == "upload_garment":
                slot, fpath = "garment", garment_path
            else:
                if not _has_valid_generated_image(generated_image_path) and generated_asset:
                    gen_lbl = generated_asset.get("label") or (generated_asset.get("media_id") or "")[:8] or "mới nhất"
                    log_progress(f"BƯỚC {idx}/{total}", f"Bỏ qua tải lên — dùng trực tiếp ảnh AI vừa tạo trên Flow ({gen_lbl}).")
                    continue
                slot, fpath = "generated", generated_image_path
            if not fpath or not os.path.isfile(fpath):
                if step.get("optional"):
                    log_progress(f"BƯỚC {idx}/{total}", f"Bỏ qua ({label} — không chọn file).")
                    continue
                raise RuntimeError(f"Bước {idx} ({label}): chưa có file ảnh để tải lên.")
            abs_p = os.path.abspath(fpath)
            el = _sel_find_element(driver, selector, match_text)
            if el is None and ("sidebar-upload-btn" in selector or "tải nội dung" in match_text.lower()):
                _sel_ensure_add_menu_open(driver, _click_element, check_abort)
            el = _sel_wait_for_element(driver, selector, match_text, timeout_sec, check_abort)
            if el is None:
                raise RuntimeError(f"Bước {idx} ({label}): không tìm thấy nút/ô upload ({selector or match_text}).")
            pre_upload_state[slot] = _sel_snapshot_assets(driver, os.path.basename(abs_p))
            if (el.tag_name or "").lower() == "input":
                el.send_keys(abs_p)
            else:
                driver.execute_script(
                    """
                    window.__agLastFileInput = null;
                    if (!window.__agOrigInputClick) window.__agOrigInputClick = HTMLInputElement.prototype.click;
                    HTMLInputElement.prototype.click = function() {
                        if (this.type === 'file') { window.__agLastFileInput = this; return; }
                        return window.__agOrigInputClick.apply(this, arguments);
                    };
                    """
                )
                fi = None
                try:
                    _click_element(driver, el)
                    fi_deadline = time.time() + 3.5
                    while time.time() < fi_deadline:
                        fi = driver.execute_script(
                            """
                            const c = window.__agLastFileInput;
                            if (c) {
                                if (!document.body.contains(c)) {
                                    c.style.position = 'fixed'; c.style.top = '-9999px'; c.style.opacity = '0.01';
                                    document.body.appendChild(c);
                                }
                                return c;
                            }
                            const arr = [...document.querySelectorAll('input[type="file"]')];
                            return arr.length ? arr[arr.length - 1] : null;
                            """
                        )
                        if fi is not None:
                            break
                        time.sleep(0.25)
                finally:
                    try:
                        driver.execute_script(
                            "if (window.__agOrigInputClick) HTMLInputElement.prototype.click = window.__agOrigInputClick;"
                        )
                    except Exception:
                        pass
                if fi is None:
                    raise RuntimeError(f"Bước {idx} ({label}): không tìm thấy <input type='file'> sau khi bấm.")
                fi.send_keys(abs_p)
        elif action in {"select_asset_model", "select_asset_garment", "select_asset_generated"}:
            if action == "select_asset_model":
                slot, fpath = "model", model_path
            elif action == "select_asset_garment":
                slot, fpath = "garment", garment_path
            else:
                slot, fpath = "generated", generated_image_path
            if action == "select_asset_generated" and not value.strip() and not _has_valid_generated_image(generated_image_path) and generated_asset:
                up_names = [os.path.basename(p) for p in (model_path, garment_path) if p]
                picked, match_by = _sel_select_generated_asset(
                    driver,
                    target_src=str(generated_asset.get("src") or ""),
                    target_label=str(generated_asset.get("label") or ""),
                    prev_ids=pre_image_media_ids,
                    uploaded_names=up_names,
                    item_sel=selector or ASSET_ITEM_SEL,
                    timeout_sec=timeout_sec,
                    click_fn=_click_element,
                    check_abort=check_abort,
                )
                log_progress(f"BƯỚC {idx}/{total}", f"Đã double-click chọn trực tiếp ảnh AI từ Flow: {picked} ({match_by})")
            else:
                target_name = value.strip() or (os.path.basename(fpath) if fpath and os.path.isfile(fpath) else "")
                if not target_name:
                    if step.get("optional"):
                        log_progress(f"BƯỚC {idx}/{total}", f"Bỏ qua ({label} — không chọn file).")
                        continue
                    raise RuntimeError(f"Bước {idx} ({label}): chưa có tên file ảnh để chọn trong danh sách.")
                snap = pre_upload_state.pop(slot, {"srcs": [], "had_match": False})
                picked = _sel_select_asset_by_filename(
                    driver, target_name, selector or ASSET_ITEM_SEL, snap, timeout_sec, _click_element, check_abort
                )
                log_progress(f"BƯỚC {idx}/{total}", f"Đã double-click chọn: {picked}")
            if action == "select_asset_generated" and target_flow_voice and not voice_attached:
                _hold(step_delay_sec, check_abort)
                _sel_select_flow_voice(
                    driver,
                    target_flow_voice,
                    click_fn=_click_element,
                    step_delay_sec=step_delay_sec,
                    timeout_sec=timeout_sec,
                    log_progress=log_progress,
                    check_abort=check_abort,
                )
                voice_attached = True
        elif action == "select_voice":
            want_v = extract_flow_voice_name(value.strip() or target_flow_voice)
            if want_v and not voice_attached:
                _sel_select_flow_voice(
                    driver,
                    want_v,
                    click_fn=_click_element,
                    step_delay_sec=step_delay_sec,
                    timeout_sec=timeout_sec,
                    log_progress=log_progress,
                    check_abort=check_abort,
                )
                voice_attached = True
        elif action == "wait_download_image":
            up_names = [os.path.basename(p) for p in (model_path, garment_path, generated_image_path) if p]
            dl_start = time.time()
            reuse_flow_asset = bool(has_video_prompt and not _has_valid_generated_image(generated_image_path))
            pre_image_media_ids = set(pre_submit_media_ids)
            gen_meta = {}
            gen_path, media_key = _sel_wait_and_download_image(
                driver,
                tile_sel=selector or RESULT_IMAGE_TILE_SEL,
                prev_ids=pre_submit_media_ids,
                uploaded_names=up_names,
                download_dir=download_dir,
                save_dir=img_dl_dir,
                timeout_sec=timeout_sec,
                download_url_fn=_download_url_with_driver_cookies,
                log_progress=log_progress,
                check_abort=check_abort,
                prev_error_count=pre_submit_error_counts.get("image", 0),
                max_error_retries=DEFAULT_MAX_ERROR_RETRIES,
                step_delay_sec=step_delay_sec,
                skip_download=reuse_flow_asset,
                meta_out=gen_meta,
            )
            if reuse_flow_asset:
                if not media_key and not gen_meta.get("src") and not gen_meta.get("label"):
                    raise RuntimeError(f"Bước {idx} ({label}): chưa xác định được ảnh AI vừa tạo trên Google Flow.")
                generated_asset = gen_meta
                for mk in (media_key, gen_meta.get("media_id"), gen_meta.get("src"), gen_meta.get("norm_src")):
                    if mk:
                        pre_submit_media_ids.add(mk)
                gen_lbl = gen_meta.get("label") or (gen_meta.get("media_id") or "")[:8] or "mới nhất"
                log_progress(f"BƯỚC {idx}/{total}", f"Đã tạo xong ảnh AI ({gen_lbl}) — sẽ chọn trực tiếp từ danh sách Flow.")
            else:
                if not _has_valid_generated_image(gen_path):
                    raise RuntimeError(f"Bước {idx} ({label}): file ảnh tải về không tồn tại hoặc không hợp lệ.")
                generated_image_path = gen_path
                generated_asset = {}
                for mk in (media_key, gen_meta.get("media_id"), gen_meta.get("src"), gen_meta.get("norm_src")):
                    if mk:
                        pre_submit_media_ids.add(mk)
                produced.append(gen_path)
                log_progress(f"BƯỚC {idx}/{total}", f"Đã tải ảnh AI: {os.path.basename(gen_path)}")
                target_count = normalize_flow_output_count(image_output_count)
                for extra_idx in range(2, target_count + 1):
                    remaining = max(0.0, timeout_sec - (time.time() - dl_start))
                    if remaining < 5.0:
                        break
                    if step_delay_sec > 0:
                        _hold(step_delay_sec, check_abort)
                    try:
                        extra_path, extra_key = _sel_wait_and_download_image(
                            driver,
                            tile_sel=selector or RESULT_IMAGE_TILE_SEL,
                            prev_ids=pre_submit_media_ids,
                            uploaded_names=up_names,
                            download_dir=download_dir,
                            save_dir=img_dl_dir,
                            timeout_sec=min(remaining, 25.0),
                            download_url_fn=_download_url_with_driver_cookies,
                            log_progress=log_progress,
                            check_abort=check_abort,
                            prev_error_count=_sel_count_result_errors(driver, "image"),
                            max_error_retries=0,
                            step_delay_sec=step_delay_sec,
                        )
                        if extra_key:
                            pre_submit_media_ids.add(extra_key)
                        if _has_valid_generated_image(extra_path):
                            produced.append(extra_path)
                            log_progress(
                                f"BƯỚC {idx}/{total}",
                                f"Đã tải ảnh AI ({extra_idx}/{target_count}): {os.path.basename(extra_path)}",
                            )
                    except RuntimeError as exc:
                        if str(exc) == "USER_CANCEL":
                            raise
                        break
        elif action == "wait_download_video":
            try:
                cur_u = driver.current_url or ""
                if "/project/" in cur_u:
                    last_project_url = cur_u
                    session.loaded_url = cur_u
            except Exception:
                pass
            vid_path, seen_keys = _sel_wait_and_download_video(
                driver,
                tile_sel=selector or RESULT_IMAGE_TILE_SEL,
                prev_ids=pre_submit_video_ids,
                save_path=save_path,
                download_dir=download_dir,
                timeout_sec=timeout_sec,
                wait_new_dl_fn=_wait_for_new_download,
                download_blob_fn=_download_blob_via_async_js,
                download_url_fn=_download_url_with_driver_cookies,
                log_progress=log_progress,
                check_abort=check_abort,
                prev_error_count=pre_submit_error_counts.get("video", 0),
                max_error_retries=DEFAULT_MAX_ERROR_RETRIES,
                step_delay_sec=step_delay_sec,
            )
            pre_submit_media_ids.update(seen_keys)
            pre_submit_video_ids.update(seen_keys)
            seed_video_ids.update(str(k).strip() for k in (seen_keys or ()) if str(k or "").strip())
            if seen_video_ids_out is not None:
                seen_video_ids_out.update(pre_submit_video_ids)
            produced.append(vid_path)
            log_progress(f"BƯỚC {idx}/{total}", f"Đã tải video MP4: {os.path.basename(vid_path)}")
        elif action == "download_mp4":
            before = set(os.listdir(download_dir)) if os.path.isdir(download_dir) else set()
            home_dl = os.path.expanduser("~/Downloads")
            home_before = set(os.listdir(home_dl)) if os.path.isdir(home_dl) else set()
            el = _sel_wait_for_element(driver, selector, match_text, timeout_sec, check_abort)
            if el is None:
                raise RuntimeError(f"Bước {idx} ({label}): không tìm thấy nút tải MP4 ({selector or match_text}).")
            _click_element(driver, el)
            nf = _wait_for_new_download(download_dir, before, timeout_sec=60)
            if not nf and os.path.isdir(home_dl):
                nf = _wait_for_new_download(home_dl, home_before, timeout_sec=8)
            saved = False
            if nf:
                shutil.move(nf, save_path)
                saved = os.path.exists(save_path) and os.path.getsize(save_path) > 5000
            if not saved:
                vu = driver.execute_script("return document.querySelector('video')?.currentSrc || document.querySelector('video')?.src || '';")
                if vu and vu.startswith("blob:"):
                    saved = _download_blob_via_async_js(driver, vu, save_path)
                elif vu and vu.startswith(("http://", "https://")):
                    saved = _download_url_with_driver_cookies(driver, vu, save_path)
            if not saved:
                raise RuntimeError(f"Bước {idx} ({label}): không lưu được file MP4.")
            produced.append(save_path)
        elif action == "save_image":
            img_out = re.sub(r"\.mp4$", f"_Step{idx}.png", save_path, flags=re.IGNORECASE)
            if img_out == save_path:
                img_out = f"{save_path}_Step{idx}.png"
            img_out = os.path.join(img_dl_dir, os.path.basename(img_out))
            el = _sel_wait_for_element(driver, selector or "img", match_text, timeout_sec, check_abort)
            if el is None:
                raise RuntimeError(f"Bước {idx} ({label}): không tìm thấy ảnh ({selector or match_text}).")
            src = str(el.get_attribute("src") or "").strip()
            saved = False
            if src.startswith(("http://", "https://")):
                saved = _download_url_with_driver_cookies(driver, src, img_out)
            elif src.startswith("blob:"):
                saved = _download_blob_via_async_js(driver, src, img_out)
            if not saved:
                el.screenshot(img_out)
                saved = os.path.exists(img_out) and os.path.getsize(img_out) > 1000
            if not saved:
                raise RuntimeError(f"Bước {idx} ({label}): không lưu được ảnh PNG.")
            produced.append(img_out)

        if wait_after > 0:
            _hold(wait_after, check_abort)
    try:
        cur_u = driver.current_url
        if cur_u and not (last_project_url and cur_u.rstrip("/").startswith(last_project_url.rstrip("/") + "/")):
            session.loaded_url = cur_u
    except Exception:
        pass
    if seen_video_ids_out is not None:
        seen_video_ids_out.update(pre_submit_video_ids)
    return produced


_IMAGE_PHASE_ONLY_ACTIONS = frozenset({
    "configure_image_settings",
    "upload_model",
    "select_asset_model",
    "upload_garment",
    "select_asset_garment",
    "fill_prompt",
    "wait_download_image",
    "save_image",
})

_PROJECT_NAV_STEP_IDS = frozenset({"step_1_projects_tab", "step_2_new_project"})
_PROJECT_NAV_TEXTS = frozenset({"dự án", "dự án mới", "projects", "new project"})


def _is_project_nav_step(step: dict[str, Any]) -> bool:
    sid = str(step.get("id") or "").strip().lower()
    if sid in _PROJECT_NAV_STEP_IDS:
        return True
    action = str(step.get("action") or "click").strip().lower()
    if action not in {"click", "dblclick"}:
        return False
    sel, txt = _resolve_step_locator_parts(step)
    sel_l = sel.lower()
    if any(tok in sel_l for tok in ("tab-projects", "projects-grid-new-project-button", "home-tab-pill")):
        return True
    return txt.strip().lower() in _PROJECT_NAV_TEXTS


def build_continuation_video_workflow(
    workflow: dict[str, Any],
    *,
    reuse_project: bool = True,
    project_url: str = "",
) -> dict[str, Any]:
    """Return a copy of `workflow` skipping the image-generation phase for chained clip 2..N."""
    kept: list[dict[str, Any]] = []
    for step in list((workflow or {}).get("steps") or []):
        action = str(step.get("action") or "click").strip()
        req = str(step.get("requires") or "").strip()
        if action in _IMAGE_PHASE_ONLY_ACTIONS or req == "any_media":
            continue
        if reuse_project and (action == "configure_view_settings" or _is_project_nav_step(step)):
            continue
        sel, txt = _resolve_step_locator_parts(step)
        if action in {"click", "dblclick"} and _is_submit_generate_step(sel, txt) and not _step_requires_generated_image_hard(step):
            continue
        kept.append(dict(step))
    out = dict(workflow or {})
    out["steps"] = kept
    if reuse_project and str(project_url or "").strip():
        out["start_url"] = str(project_url).strip()
    return out


def run_custom_flow_workflow(
    *,
    workflow: dict[str, Any],
    flow_browser: str,
    flow_url: str,
    prompt_text: str,
    video_prompt_text: str = "",
    model_path: str,
    garment_path: str,
    base_output_name: str,
    download_dir: str,
    session: Any,
    aspect_ratio: str = "9:16",
    image_model: str = DEFAULT_FLOW_IMAGE_MODEL,
    video_model: str = DEFAULT_FLOW_VIDEO_MODEL,
    video_clip_seconds: int = DEFAULT_FLOW_VIDEO_CLIP_SECONDS,
    image_output_count: int = DEFAULT_FLOW_IMAGE_OUTPUT_COUNT,
    flow_voice: str = "",
    step_delay_sec: float = DEFAULT_STEP_DELAY_SEC,
    progress_callback: Callable[[str, str], None] | None = None,
    check_cancel_callback: Callable[[], bool] | None = None,
    image_download_dir: str = "",
    video_download_dir: str = "",
    initial_generated_image_path: str = "",
    initial_seen_video_ids: list[str] | set[str] | None = None,
) -> dict[str, Any]:
    def log_progress(stage: str, note: str) -> None:
        print(f"\n[GOOGLE FLOW CUSTOM] [{stage}] {note}")
        if progress_callback:
            progress_callback(stage, note)

    def check_abort() -> None:
        if check_cancel_callback and check_cancel_callback():
            raise RuntimeError("USER_CANCEL")

    steps = list(workflow.get("steps") or [])
    if not steps:
        return {
            "status": "error",
            "message": "Quy trình 'Giao diện chính Flow' chưa có bước nào! Hãy thêm ít nhất 1 bước (hoặc dán HTML + quy trình).",
        }

    start_url = str(workflow.get("start_url") or flow_url or DEFAULT_MAIN_FLOW_URL).strip() or DEFAULT_MAIN_FLOW_URL
    os.makedirs(download_dir, exist_ok=True)
    if image_download_dir:
        os.makedirs(image_download_dir, exist_ok=True)
    if video_download_dir:
        os.makedirs(video_download_dir, exist_ok=True)
    save_path = os.path.join(video_download_dir or download_dir, base_output_name)
    browser = "chrome" if str(flow_browser or "").strip().lower() == "chrome" else "firefox"

    norm_ratio = normalize_flow_aspect_ratio(aspect_ratio or "9:16")
    norm_model = normalize_flow_image_model(image_model or DEFAULT_FLOW_IMAGE_MODEL)
    norm_video_model = normalize_flow_video_model(video_model or DEFAULT_FLOW_VIDEO_MODEL)
    norm_video_clip_sec = normalize_flow_video_clip_seconds(video_clip_seconds)
    norm_count = normalize_flow_output_count(image_output_count)
    norm_flow_voice = extract_flow_voice_name(flow_voice)
    norm_delay = max(0.0, float(DEFAULT_STEP_DELAY_SEC if step_delay_sec is None else step_delay_sec))

    partial_files: list[str] = []
    seen_video_ids: set[str] = set()
    try:
        if browser == "firefox":
            files = _run_steps_selenium(
                session=session,
                start_url=start_url,
                steps=steps,
                prompt_text=prompt_text,
                video_prompt_text=video_prompt_text,
                model_path=model_path,
                garment_path=garment_path,
                save_path=save_path,
                download_dir=download_dir,
                image_download_dir=image_download_dir,
                initial_generated_image_path=initial_generated_image_path,
                aspect_ratio=norm_ratio,
                image_model=norm_model,
                video_model=norm_video_model,
                video_clip_seconds=norm_video_clip_sec,
                image_output_count=norm_count,
                flow_voice=norm_flow_voice,
                step_delay_sec=norm_delay,
                log_progress=log_progress,
                check_abort=check_abort,
                produced_out=partial_files,
                initial_seen_video_ids=initial_seen_video_ids,
                seen_video_ids_out=seen_video_ids,
            )
        else:
            files = _run_steps_playwright(
                session=session,
                start_url=start_url,
                steps=steps,
                prompt_text=prompt_text,
                video_prompt_text=video_prompt_text,
                model_path=model_path,
                garment_path=garment_path,
                save_path=save_path,
                download_dir=download_dir,
                image_download_dir=image_download_dir,
                initial_generated_image_path=initial_generated_image_path,
                aspect_ratio=norm_ratio,
                image_model=norm_model,
                video_model=norm_video_model,
                video_clip_seconds=norm_video_clip_sec,
                image_output_count=norm_count,
                flow_voice=norm_flow_voice,
                step_delay_sec=norm_delay,
                log_progress=log_progress,
                check_abort=check_abort,
                produced_out=partial_files,
                initial_seen_video_ids=initial_seen_video_ids,
                seen_video_ids_out=seen_video_ids,
            )
        live_url = str(getattr(session, "loaded_url", "") or "").strip()
        return {
            "status": "success",
            "files": files,
            "project_url": live_url,
            "seen_video_ids": sorted(str(v).strip() for v in seen_video_ids if str(v or "").strip()),
        }
    except Exception as exc:
        msg = str(exc)
        if msg == "USER_CANCEL":
            log_progress("ĐÃ HỦY", "Đã dừng quy trình theo yêu cầu.")
        else:
            log_progress("LỖI QUY TRÌNH", msg)
        saved_partial = [p for p in partial_files if p and os.path.isfile(p)]
        return {"status": "error", "message": msg, "files": saved_partial}
