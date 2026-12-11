/**
 * CareQueue — Digital Queue Management System for Health Camps
 * Handles navigation, client-side validation, live queue auto-refresh,
 * token status polling, and offline QR code SVG generation.
 */

document.addEventListener("DOMContentLoaded", () => {
    initMobileNav();
    initAlertDismiss();
    initPasswordToggle();
    initRegistrationForm();
    initLiveQueueBoard();
    initLiveTokenTracker();
    initQrRenderers();
});

/* --------------------------------------------------------------------------
   1. Mobile Navigation & Flash Alerts
   -------------------------------------------------------------------------- */
function initMobileNav() {
    const toggle = document.getElementById("navToggle");
    const nav = document.getElementById("mainNav");
    if (!toggle || !nav) return;

    toggle.addEventListener("click", () => {
        const isOpen = nav.classList.toggle("open");
        toggle.setAttribute("aria-expanded", String(isOpen));
    });
}

function initAlertDismiss() {
    document.querySelectorAll(".alert-close").forEach((btn) => {
        btn.addEventListener("click", () => {
            const alert = btn.closest(".alert");
            if (alert) alert.remove();
        });
    });
}

function initPasswordToggle() {
    const btn = document.getElementById("togglePasswordBtn");
    const input = document.getElementById("password");
    if (!btn || !input) return;

    btn.addEventListener("click", () => {
        const showing = input.type === "text";
        input.type = showing ? "password" : "text";
        btn.textContent = showing ? "Show" : "Hide";
    });
}

/* --------------------------------------------------------------------------
   2. Patient Registration Form Validation & Department Preview
   -------------------------------------------------------------------------- */
function initRegistrationForm() {
    const form = document.getElementById("registrationForm");
    if (!form) return;

    const deptSelect = document.getElementById("department_id");
    const previewText = document.getElementById("deptPreviewText");
    const previewDetails = document.getElementById("deptPreviewDetails");
    const previewRoom = document.getElementById("previewRoom");
    const previewDoctor = document.getElementById("previewDoctor");
    const previewAvail = document.getElementById("previewAvail");

    const updateDeptPreview = () => {
        if (!deptSelect || !previewDetails) return;
        const opt = deptSelect.options[deptSelect.selectedIndex];
        if (!opt || !opt.value) {
            previewDetails.style.display = "none";
            if (previewText) previewText.style.display = "block";
            return;
        }
        if (previewText) previewText.style.display = "none";
        previewDetails.style.display = "block";
        previewRoom.textContent = opt.dataset.room || "-";
        previewDoctor.textContent = opt.dataset.doctor || "-";
        previewAvail.textContent = opt.dataset.avail || "-";
    };

    if (deptSelect) {
        deptSelect.addEventListener("change", updateDeptPreview);
        updateDeptPreview();
    }

    form.addEventListener("submit", (event) => {
        let valid = true;

        const setErr = (id, msg) => {
            const el = document.getElementById(id);
            if (el) el.textContent = msg;
            if (msg) valid = false;
        };

        const nameVal = (document.getElementById("patient_name")?.value || "").trim();
        setErr(
            "err_patient_name",
            nameVal.length < 2 ? "Please enter at least 2 characters for the patient name." : ""
        );

        const ageRaw = document.getElementById("age")?.value || "";
        const ageNum = Number(ageRaw);
        setErr(
            "err_age",
            ageRaw === "" || Number.isNaN(ageNum) || ageNum < 0 || ageNum > 120
                ? "Enter a valid age between 0 and 120."
                : ""
        );

        const genderVal = document.getElementById("gender")?.value || "";
        setErr("err_gender", !genderVal ? "Please select a gender." : "");

        const phoneDigits = (document.getElementById("phone")?.value || "").replace(/\D/g, "");
        setErr(
            "err_phone",
            phoneDigits.length !== 10 ? "Enter a valid 10-digit mobile number." : ""
        );

        const deptVal = deptSelect?.value || "";
        setErr("err_department_id", !deptVal ? "Please choose a medical department." : "");

        if (!valid) {
            event.preventDefault();
        }
    });
}

/* --------------------------------------------------------------------------
   3. Live Queue Board Auto-Refresh (Every 5 Seconds)
   -------------------------------------------------------------------------- */
function initLiveQueueBoard() {
    const board = document.getElementById("liveQueueBoard");
    if (!board) return;

    const apiUrl = board.dataset.apiUrl;
    const updatedLabel = document.getElementById("lastUpdatedLabel");
    const refreshBtn = document.getElementById("manualRefreshBtn");

    const fetchAndRender = async () => {
        try {
            const res = await fetch(apiUrl, { cache: "no-store" });
            if (!res.ok) return;
            const data = await res.json();
            if (!data || !Array.isArray(data.departments)) return;

            data.departments.forEach((dept) => {
                const card = board.querySelector(`[data-dept-id="${dept.id}"]`);
                if (!card) return;

                const servingEl = card.querySelector(".serving-token");
                const waitingEl = card.querySelector(".waiting-count");
                const completedEl = card.querySelector(".completed-count");
                const estEl = card.querySelector(".est-wait");
                const nextListEl = card.querySelector(".next-waiting-list");

                if (servingEl) servingEl.textContent = dept.currently_serving || "---";
                if (waitingEl) waitingEl.textContent = String(dept.waiting_count);
                if (completedEl) completedEl.textContent = String(dept.completed_count);
                if (estEl) estEl.textContent = `${dept.estimated_wait_minutes} mins`;

                if (nextListEl) {
                    nextListEl.innerHTML = "";
                    if (dept.next_waiting && dept.next_waiting.length > 0) {
                        dept.next_waiting.forEach((tok) => {
                            const chip = document.createElement("span");
                            chip.className = "token-chip";
                            chip.textContent = tok;
                            nextListEl.appendChild(chip);
                        });
                    } else {
                        const empty = document.createElement("span");
                        empty.className = "text-muted";
                        empty.textContent = "No patients waiting";
                        nextListEl.appendChild(empty);
                    }
                }
            });

            if (updatedLabel) {
                updatedLabel.textContent = `Last synced at ${new Date().toLocaleTimeString()}`;
            }
        } catch (err) {
            console.warn("Live queue refresh error:", err);
        }
    };

    if (refreshBtn) {
        refreshBtn.addEventListener("click", fetchAndRender);
    }

    setInterval(fetchAndRender, 5000);
}

/* --------------------------------------------------------------------------
   4. Single Token Status Auto-Refresh (Every 5 Seconds)
   -------------------------------------------------------------------------- */
function initLiveTokenTracker() {
    const wrapper = document.querySelector("[data-live-token]");
    if (!wrapper) return;

    const tokenNumber = wrapper.dataset.liveToken;
    if (!tokenNumber) return;

    const pollToken = async () => {
        try {
            const res = await fetch(`/api/token/${encodeURIComponent(tokenNumber)}`, {
                cache: "no-store",
            });
            if (!res.ok) return;
            const data = await res.json();
            if (!data.found) return;

            const badge = document.getElementById("tokenStatusBadge");
            const serving = document.getElementById("tokenCurrentlyServing");
            const ahead = document.getElementById("tokenPatientsAhead");
            const wait = document.getElementById("tokenEstWait");
            const docAvail = document.getElementById("tokenDocAvail");

            if (badge) {
                badge.textContent = data.queue_status;
                badge.className = `status-pill status-${String(data.queue_status).toLowerCase()}`;
            }
            if (serving) serving.textContent = data.currently_serving_token || "None yet";
            if (ahead) ahead.textContent = String(data.patients_ahead);
            if (wait) wait.textContent = `${data.estimated_wait_minutes} mins`;
            if (docAvail) docAvail.textContent = data.doctor_availability;

            const steps = wrapper.querySelectorAll(".p-step");
            if (steps.length === 3) {
                const st = data.queue_status;
                steps.forEach((s) => s.classList.remove("done", "current"));
                if (st === "Waiting") {
                    steps[0].classList.add("done", "current");
                } else if (st === "Serving") {
                    steps[0].classList.add("done");
                    steps[1].classList.add("done", "current");
                } else if (st === "Completed") {
                    steps[0].classList.add("done");
                    steps[1].classList.add("done");
                    steps[2].classList.add("done", "current");
                }
            }
        } catch (err) {
            console.warn("Token status refresh error:", err);
        }
    };

    setInterval(pollToken, 5000);
}

/* --------------------------------------------------------------------------
   5. Offline QR Code SVG Generator (QR Versions 1-5, Byte Mode, EC Level L)
   -------------------------------------------------------------------------- */
function initQrRenderers() {
    document.querySelectorAll(".qr-render").forEach((el) => {
        const text = el.dataset.qrText || "";
        const size = parseInt(el.dataset.qrSize || "140", 10);
        if (!text) return;
        const svg = buildQrSvg(text, size);
        if (svg) {
            el.innerHTML = "";
            el.appendChild(svg);
        }
    });
}

function buildQrSvg(text, pixelSize) {
    const bytes = new TextEncoder().encode(text);
    // Single-block EC Level L specs for QR Versions 1..5
    const specs = [
        { ver: 1, size: 21, dataCw: 19, ecCw: 7, align: [] },
        { ver: 2, size: 25, dataCw: 34, ecCw: 10, align: [6, 18] },
        { ver: 3, size: 29, dataCw: 55, ecCw: 15, align: [6, 22] },
        { ver: 4, size: 33, dataCw: 80, ecCw: 20, align: [6, 26] },
        { ver: 5, size: 37, dataCw: 108, ecCw: 26, align: [6, 30] },
    ];
    const spec = specs.find((s) => bytes.length + 2 <= s.dataCw);
    if (!spec) return null;

    // 1. Encode data bitstream (Byte mode 0100 + 8-bit length + bytes + terminator)
    const bits = [];
    const pushBits = (val, len) => {
        for (let i = len - 1; i >= 0; i--) bits.push((val >>> i) & 1);
    };
    pushBits(0b0100, 4);
    pushBits(bytes.length, 8);
    bytes.forEach((b) => pushBits(b, 8));
    const maxDataBits = spec.dataCw * 8;
    const termLen = Math.min(4, maxDataBits - bits.length);
    pushBits(0, termLen);
    while (bits.length % 8 !== 0) bits.push(0);
    const padBytes = [0xec, 0x11];
    let padIdx = 0;
    while (bits.length < maxDataBits) {
        pushBits(padBytes[padIdx % 2], 8);
        padIdx++;
    }

    const dataCodewords = [];
    for (let i = 0; i < bits.length; i += 8) {
        let b = 0;
        for (let j = 0; j < 8; j++) b = (b << 1) | bits[i + j];
        dataCodewords.push(b);
    }

    // 2. Reed-Solomon error correction over GF(256) with poly 0x11d
    const gfMul = (a, b) => {
        let r = 0;
        for (let i = 0; i < 8; i++) {
            if (b & 1) r ^= a;
            const hi = a & 0x80;
            a = (a << 1) & 0xff;
            if (hi) a ^= 0x1d;
            b >>>= 1;
        }
        return r;
    };

    const rsGenerator = (degree) => {
        let poly = [1];
        let root = 1;
        for (let i = 0; i < degree; i++) {
            const next = new Array(poly.length + 1).fill(0);
            for (let j = 0; j < poly.length; j++) {
                next[j] ^= poly[j];
                next[j + 1] ^= gfMul(poly[j], root);
            }
            poly = next;
            root = gfMul(root, 2);
        }
        return poly;
    };

    const gen = rsGenerator(spec.ecCw);
    const rem = new Array(spec.ecCw).fill(0);
    dataCodewords.forEach((cw) => {
        const factor = cw ^ rem.shift();
        rem.push(0);
        for (let i = 0; i < spec.ecCw; i++) {
            rem[i] ^= gfMul(gen[i + 1], factor);
        }
    });

    const allCodewords = dataCodewords.concat(rem);

    // 3. Build matrix with function patterns
    const n = spec.size;
    const modules = Array.from({ length: n }, () => new Array(n).fill(false));
    const isFunc = Array.from({ length: n }, () => new Array(n).fill(false));

    const setMod = (r, c, val, func = true) => {
        if (r >= 0 && r < n && c >= 0 && c < n) {
            modules[r][c] = Boolean(val);
            if (func) isFunc[r][c] = true;
        }
    };

    const drawFinder = (top, left) => {
        for (let dr = -1; dr <= 7; dr++) {
            for (let dc = -1; dc <= 7; dc++) {
                const r = top + dr;
                const c = left + dc;
                if (r < 0 || r >= n || c < 0 || c >= n) continue;
                const inOuter = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
                const onBorder = dr === 0 || dr === 6 || dc === 0 || dc === 6;
                const inCenter = dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4;
                setMod(r, c, inOuter && (onBorder || inCenter), true);
            }
        }
    };

    drawFinder(0, 0);
    drawFinder(0, n - 7);
    drawFinder(n - 7, 0);

    // Timing patterns
    for (let i = 8; i < n - 8; i++) {
        setMod(6, i, i % 2 === 0, true);
        setMod(i, 6, i % 2 === 0, true);
    }

    // Alignment patterns
    if (spec.align.length >= 2) {
        for (const ar of spec.align) {
            for (const ac of spec.align) {
                if (isFunc[ar][ac]) continue;
                for (let dr = -2; dr <= 2; dr++) {
                    for (let dc = -2; dc <= 2; dc++) {
                        const dark = Math.max(Math.abs(dr), Math.abs(dc)) !== 1;
                        setMod(ar + dr, ac + dc, dark, true);
                    }
                }
            }
        }
    }

    // Reserve format info cells & dark module
    for (let i = 0; i < 9; i++) {
        if (i !== 6) {
            isFunc[8][i] = true;
            isFunc[i][8] = true;
        }
    }
    for (let i = 0; i < 8; i++) {
        isFunc[8][n - 1 - i] = true;
        if (i < 7) isFunc[n - 1 - i][8] = true;
    }
    setMod(n - 8, 8, true, true);

    // 4. Place data + EC bits in zig-zag order
    const allBits = [];
    allCodewords.forEach((cw) => {
        for (let b = 7; b >= 0; b--) allBits.push((cw >>> b) & 1);
    });

    let bitIdx = 0;
    for (let right = n - 1; right >= 1; right -= 2) {
        if (right === 6) right = 5;
        for (let vert = 0; vert < n; vert++) {
            for (let j = 0; j < 2; j++) {
                const c = right - j;
                const upward = ((right + 1) & 2) === 0;
                const r = upward ? n - 1 - vert : vert;
                if (!isFunc[r][c] && bitIdx < allBits.length) {
                    modules[r][c] = allBits[bitIdx++] === 1;
                }
            }
        }
    }

    // 5. Apply Mask 0 ((r + c) % 2 === 0) and write EC-L Mask-0 format info (0x77c4)
    for (let r = 0; r < n; r++) {
        for (let c = 0; c < n; c++) {
            if (!isFunc[r][c] && (r + c) % 2 === 0) {
                modules[r][c] = !modules[r][c];
            }
        }
    }

    // Format info for EC Level L (01) + Mask 0 (000): 15-bit BCH masked with 0x5412 = 0x77c4
    const fmt = 0x77c4;
    for (let i = 0; i < 15; i++) {
        const bit = ((fmt >>> i) & 1) === 1;
        if (i < 6) modules[i][8] = bit;
        else if (i < 8) modules[i + 1][8] = bit;
        else modules[n - 15 + i][8] = bit;

        if (i < 8) modules[8][n - 1 - i] = bit;
        else if (i < 9) modules[8][7] = bit;
        else modules[8][14 - i] = bit;
    }

    // 6. Render crisp SVG with 2-module quiet zone
    const quiet = 2;
    const total = n + quiet * 2;
    const svgNS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(svgNS, "svg");
    svg.setAttribute("width", String(pixelSize));
    svg.setAttribute("height", String(pixelSize));
    svg.setAttribute("viewBox", `0 0 ${total} ${total}`);
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "QR Code");

    const bg = document.createElementNS(svgNS, "rect");
    bg.setAttribute("width", String(total));
    bg.setAttribute("height", String(total));
    bg.setAttribute("fill", "#ffffff");
    svg.appendChild(bg);

    let pathData = "";
    for (let r = 0; r < n; r++) {
        for (let c = 0; c < n; c++) {
            if (modules[r][c]) {
                pathData += `M${c + quiet},${r + quiet}h1v1h-1z`;
            }
        }
    }
    const path = document.createElementNS(svgNS, "path");
    path.setAttribute("d", pathData);
    path.setAttribute("fill", "#0f172a");
    svg.appendChild(path);

    return svg;
}
