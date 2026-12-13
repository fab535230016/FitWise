const FIELDS = [
  { label: "Tujuan latihan", wajib: true },
  { label: "Frekuensi per minggu", wajib: true },
  { label: "Level pengalaman", wajib: true },
  { label: "Riwayat cedera", wajib: true },
  { label: "Usia", wajib: true },
  { label: "Jenis kelamin", wajib: false },
  { label: "Berat badan", wajib: false }
];
const EMPTY = "(belum diisi)";
const TIDAK_DISEBUT = "(tidak disebutkan)";
const SARAN = [
  "Kenapa gerakan itu perlu dihindari?",
  "Aku belum paham teknik gerakan yang pertama.",
  "Berapa lama sampai kelihatan hasilnya?",
  "Kalau cuma punya dumbbell gimana?",
  "Perlu pemanasan seperti apa?"];
const GERAKAN_TAMPIL_AWAL = 3;
const JEDA_BINGKAI_MS = 1150;
const KURANGI_GERAK = typeof window.matchMedia === "function"
  && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const BATAS_WAKTU_MS = 180000;
const ULASAN_PER_HALAMAN = 6;
const FORMAT_TANGGAL_ULASAN = new Intl.DateTimeFormat("id-ID", {
  day: "numeric", month: "short", year: "numeric"
});
const SASARAN_MUNCUL = [
  ".hero-inner",
  ".statistik .stat",
  ".judul-bagian",
  "#cara .kartu",
  "#sumber .kartu",
  "#tanya details"
];
const DURASI_ANGKA_MS = 1800;
const TAMPIL_PENUH_MS = 1500;
const TAMPIL_SINGKAT_MS = 900;
const PENDEKKAN_SAAT_MUAT_ULANG = true;
const JEDA_PENGAMAN_EKSTRA_MS = 4000;
const MEREK_JEDA_HURUF_MS = 42;
const MEREK_TAHAN_TERBUKA_MS = 2600;
const MEREK_TAHAN_TERTUTUP_MS = 1200;

const log = document.getElementById("log");
const form = document.getElementById("form");
const input = document.getElementById("input");
const send = document.getElementById("send");
const dot = document.getElementById("dot");
const statusText = document.getElementById("statusText");
const profileEl = document.getElementById("profile");
const progressEl = document.getElementById("progress");
const progressLabel = document.getElementById("progressLabel");

let sessionId = null;
let busy = false;
let ulasanTermuat = 0;
let sasaranMuncul = [];
let munculSudahDisiapkan = false;
const pengamatPeraga = "IntersectionObserver" in window
  ? new IntersectionObserver(entri => {
      entri.forEach(e => {
        const kotak = e.target;
        if (!kotak._mulai) return;
        if (e.isIntersecting && !kotak._dijeda) kotak._mulai();
        else kotak._henti(true);
      });
    }, { threshold: 0.35 })
  : null;

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text == null ? "" : String(text);
  return div.innerHTML;
}

function formatAngka(nilai) {
  return nilai === null || nilai === undefined ? "–" : String(nilai).replace(".", ",");
}

function animasiAngka(el) {
  const cocok = el.textContent.trim().match(/^([\d.,]+)(.*)$/);
  if (!cocok) return;
  const sasaran = parseFloat(cocok[1].replace(/[.,]/g, ""));
  if (!isFinite(sasaran)) return;

  const akhiran = cocok[2];
  const durasi = DURASI_ANGKA_MS;
  const awal = performance.now();

  function langkah(sekarang) {
    if (el.dataset.nilai) { el.textContent = el.dataset.nilai; return; }
    const bagian = Math.min((sekarang - awal) / durasi, 1);

    const mulus = 1 - Math.pow(1 - bagian, 3);
    el.textContent = Math.round(sasaran * mulus) + akhiran;
    if (bagian < 1) requestAnimationFrame(langkah);
  }
  requestAnimationFrame(langkah);
}

function sembunyikanSasaran() {
  sasaranMuncul = [];
  SASARAN_MUNCUL.forEach(pemilih => {
    document.querySelectorAll(pemilih).forEach(el => sasaranMuncul.push(el));
  });
  if (!sasaranMuncul.length) return;

  if (KURANGI_GERAK || !("IntersectionObserver" in window)) {
    sasaranMuncul.forEach(el => el.classList.add("muncul", "tampil"));
    sasaranMuncul = [];
    return;
  }

  sasaranMuncul.forEach(el => el.classList.add("muncul"));
}

function siapkanMuncul() {
  const elemen = sasaranMuncul;
  if (!elemen.length) return;

  const pengamat = new IntersectionObserver((entri, diri) => {
    entri.forEach(e => {
      if (!e.isIntersecting) return;
      const el = e.target;

      const saudara = [...(el.parentElement ? el.parentElement.children : [])]
        .filter(n => n.classList.contains("muncul"));
      const urutan = Math.max(saudara.indexOf(el), 0);
      el.style.transitionDelay = Math.min(urutan * 70, 280) + "ms";

      el.classList.add("tampil");
      el.querySelectorAll(".stat-angka").forEach(animasiAngka);
      if (el.classList.contains("stat-angka")) animasiAngka(el);
      diri.unobserve(el);
    });
  }, { threshold: 0.18, rootMargin: "0px 0px -40px 0px" });

  elemen.forEach(el => pengamat.observe(el));
}

function siapkanMunculSekali() {
  if (munculSudahDisiapkan) return;
  munculSudahDisiapkan = true;
  siapkanMuncul();
}

function renderProfile(rows) {
  const data = rows || FIELDS.map(f => ({ label: f.label, value: EMPTY, wajib: f.wajib }));

  const wajib = data.filter(r => r.wajib !== false);
  const filled = wajib.filter(r => r.value !== EMPTY).length;

  progressEl.innerHTML = wajib
    .map((r, i) => `<div class="seg${i < filled ? " filled" : ""}"></div>`).join("");
  progressLabel.textContent = `${filled} dari ${wajib.length} informasi wajib terisi`;

  profileEl.innerHTML = data.map(row => {
    const kosong = row.value === EMPTY || row.value === TIDAK_DISEBUT;
    const empty = kosong ? " empty" : "";
    return `<div class="field"><span class="k">${escapeHtml(row.label)}</span>` +
           `<span class="v${empty}">${escapeHtml(row.value)}</span></div>`;
  }).join("");
}

function addTurn(who, text, kind, citations, exercises) {
  const wrap = document.createElement("div");
  wrap.className = "turn " + (kind || (who === "Kamu" ? "user" : "bot"));
  const body = citations ? renderRencana(text, citations, exercises) : escapeHtml(text);
  wrap.innerHTML = `<div class="who">${escapeHtml(who)}</div>` +
                   `<div class="bubble">${body}</div>`;
  log.appendChild(wrap);
  log.scrollTop = log.scrollHeight;
  return wrap;
}

function addTyping() {
  const wrap = document.createElement("div");
  wrap.className = "turn bot";
  wrap.innerHTML = `<div class="who">FitWise</div>` +
    `<div class="bubble dots"><span></span><span></span><span></span></div>`;
  log.appendChild(wrap);
  log.scrollTop = log.scrollHeight;
  return wrap;
}

function setBusy(value) {
  busy = value;
  send.disabled = value;
  input.disabled = value;
  if (!value) input.focus();
}

async function post(url, payload) {

  const pembatal = new AbortController();
  const pewaktu = setTimeout(() => pembatal.abort(), BATAS_WAKTU_MS);
  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: pembatal.signal
    });
    return { ok: res.ok, data: await res.json() };
  } finally {
    clearTimeout(pewaktu);
  }
}

async function checkHealth() {
  try {
    const data = await (await fetch("/api/health")).json();
    if (data.ready) {
      dot.className = "dot on";
      statusText.textContent = `siap — ${data.chunks} potongan terindeks`;
    } else {
      dot.className = data.error ? "dot off" : "dot";
      statusText.textContent = data.error ? "gagal disiapkan" : "menyiapkan model...";
      if (!data.error) setTimeout(checkHealth, 2500);
    }
  } catch (e) {
    dot.className = "dot off";
    statusText.textContent = "tidak terhubung";
  }
}

function renderMarkers(text, citations) {
  const map = {};
  (citations || []).forEach(c => { map[c.marker] = c; });
  return escapeHtml(text).replace(/\[S\d{1,2}(?:\s*,\s*S?\d{1,2})*\]/g, whole =>
    (whole.match(/\d{1,2}/g) || []).map(n => renderSatuPenanda(n, map)).join(" "));
}

const POLA_HARI_LATIHAN = /^\s*Hari\s+(\d+(?:\s*(?:,|dan)\s*(?:Hari\s+)?\d+)*)\s*(?:,\s*([^:]+?))?\s*:\s*(.+)$/i;
const POLA_HARI_ISTIRAHAT = /^\s*Hari\s+(\d+(?:\s*(?:,|dan)\s*(?:Hari\s+)?\d+)*)\s+(?:dipakai|digunakan|adalah|merupakan)\s+(?:untuk\s+)?(?:hari\s+)?istirahat\.?\s*$/i;
const POLA_TAKARAN = /^\s*Takaran\b/i;

function pecahGerakan(teks) {
  return teks
    .replace(/\.\s*$/, "")
    .split(/;\s*|,\s*(?![^\[]*\])|\s+dan\s+(?![^\[]*\])/i)
    .map(t => t.trim().replace(/^(?:dan|serta)\s+/i, ""))
    .filter(Boolean);
}

function labelHari(nomor) {
  const daftar = nomor.match(/\d+/g) || [];
  return "Hari " + daftar.join(" & ");
}

function namaIlustrasi(teks) {
  return teks.toLowerCase()
    .replace(/\[S\d+(?:\s*,\s*S?\d+)*\]/gi, "")
    .replace(/[-‐‑‒–—_/]+/g, " ")
    .replace(/\b(push|pull|chin)ups?\b/g, kata => kata.replace("up", " up"))
    .replace(/[.\s]+$/g, "").trim().replace(/\s+/g, " ");
}

function kartuHari(baris, citations, namaDenganGambar) {
  const istirahat = baris.match(POLA_HARI_ISTIRAHAT);
  const latihan = baris.match(POLA_HARI_LATIHAN);
  const istirahatSingkat = latihan && /^istirahat[.!]?\s*$/i.test(latihan[3].trim());
  if (istirahat || istirahatSingkat) {
    return `<div class="hari istirahat"><div class="hari-kepala">${escapeHtml(labelHari((istirahat || latihan)[1]))}</div>` +
           `<div class="hari-fokus">Istirahat</div></div>`;
  }
  if (!latihan) return null;
  const fokus = latihan[2] ? `<div class="hari-fokus">${escapeHtml(latihan[2].trim())}</div>` : "";
  const pil = pecahGerakan(latihan[3])
    .map(g => {
      const tertulis = namaIlustrasi(g);
      const ilustrasi = namaDenganGambar?.get(tertulis);
      let catatan = "";
      if (ilustrasi && namaIlustrasi(ilustrasi) !== tertulis) {
        catatan = `<small class="info-ilustrasi">→ Ilustrasi: ${escapeHtml(ilustrasi)}</small>`;
      } else if (namaDenganGambar && !ilustrasi) {
        catatan = '<small class="info-ilustrasi">Ilustrasi belum tersedia untuk nama ini</small>';
      }
      return `<span class="pil-gerakan">${renderMarkers(g, citations)}${catatan}</span>`;
    })
    .join("");
  return `<div class="hari"><div class="hari-kepala">${escapeHtml(labelHari(latihan[1]))}</div>` +
         `${fokus}<div class="daftar-pil">${pil}</div></div>`;
}

function renderRencana(text, citations, exercises) {
  const namaDenganGambar = Array.isArray(exercises) ? new Map(
    exercises.filter(e => e.gambar && e.gambar.length)
      .flatMap(e => [e.nama, e.disebut_sebagai, ...(e.alias || [])]
        .filter(Boolean).map(alias => [namaIlustrasi(alias), e.nama]))
  ) : null;
  const keluaran = [];
  let kartu = [];
  const tutupJadwal = () => {
    if (kartu.length) {
      keluaran.push(`<div class="jadwal-mingguan">${kartu.join("")}</div>`);
      kartu = [];
    }
  };
  for (const baris of (text || "").split("\n")) {
    const k = kartuHari(baris, citations, namaDenganGambar);
    if (k) { kartu.push(k); continue; }
    if (!baris.trim() && kartu.length) continue;
    tutupJadwal();
    if (POLA_TAKARAN.test(baris)) {
      keluaran.push(`<div class="takaran">${renderMarkers(baris, citations)}</div>`);
    } else {
      keluaran.push(renderMarkers(baris, citations));
    }
  }
  tutupJadwal();
  return keluaran.join("\n").replace(/\n*(<div class="(?:jadwal-mingguan|takaran)")/g, "$1")
                            .replace(/(<\/div>)\n+/g, "$1");
}

function renderSatuPenanda(n, map) {
  const info = map["S" + n];
  if (!info || !info.valid) {
    return `<span class="cite unknown" title="Sumber tidak dikenali"
                  aria-label="Sumber S${n} tidak dikenali">S${n}</span>`;
  }
  const label = escapeHtml(info.source);

  return `<button type="button" class="cite" data-marker="S${n}"
                  title="${label}" aria-label="Lihat sumber S${n}: ${label}"
          >S${n}</button>`;
}

function sorotSumber(tombol) {
  const turn = tombol.closest(".turn");
  if (!turn) return;
  const jejak = turn.querySelector("details.trace");
  if (!jejak) return;

  jejak.open = true;
  const dokumen = jejak.querySelector(
    `.doc[data-marker="${tombol.dataset.marker}"]`
  );
  if (!dokumen) return;

  jejak.querySelectorAll(".doc.disorot").forEach(d => d.classList.remove("disorot"));
  dokumen.classList.add("disorot");
  const kurangiGerak = typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  dokumen.scrollIntoView({ block: "nearest", behavior: kurangiGerak ? "auto" : "smooth" });
  setTimeout(() => dokumen.classList.remove("disorot"), 2200);
}

function addMeta(turn, data) {
  const g = data.grounding || {};
  const row = document.createElement("div");
  row.className = "meta-row";
  let html = "";
  if (g.total_sentences) {
    const all = g.marked_sentences === g.total_sentences;
    html += `<span class="pill${all ? "" : " neutral"}">` +
            `${g.marked_sentences}/${g.total_sentences} kalimat bersumber</span>`;
  }
  if (data.revision_attempts) {
    html += `<span class="pill neutral">disusun ulang ${data.revision_attempts}x</span>`;
  }
  if (data.sources && data.sources.length) {
    html += `<span>${data.sources.length} dokumen dipakai</span>`;
  }
  row.innerHTML = html;
  if (html) turn.appendChild(row);
}

function addCopy(turn, text) {
  const b = document.createElement("button");
  b.className = "copy";
  b.type = "button";
  b.textContent = "Salin rencana";
  b.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(text);
      b.textContent = "Tersalin";
      setTimeout(() => { b.textContent = "Salin rencana"; }, 1800);
    } catch (e) {
      b.textContent = "Gagal menyalin";
    }
  });
  const row = turn.querySelector(".meta-row");
  if (row) row.appendChild(b); else turn.appendChild(b);
}

function addGerakan(turn, exercises) {
  if (!exercises || !exercises.length) return;

  const bagian = document.createElement("section");
  bagian.className = "gerakan";

  const kepala = document.createElement("div");
  kepala.className = "gerakan-kepala";
  const judul = document.createElement("h3");
  judul.textContent = "Panduan gerakan";
  const jumlah = document.createElement("span");
  jumlah.className = "gerakan-jumlah";
  jumlah.textContent = `${exercises.length} gerakan`;
  kepala.appendChild(judul);
  kepala.appendChild(jumlah);
  bagian.appendChild(kepala);

  const catatan = document.createElement("p");
  catatan.className = "gerakan-catatan";
  catatan.textContent =
    "Foto dan tata cara di bawah diambil dari katalog gerakan, bukan dari " +
    "model bahasa. Isi rencana di atas tetap bersumber dari literatur ilmiah " +
    "yang penandanya bisa kamu telusuri.";
  bagian.appendChild(catatan);

  const daftar = document.createElement("div");
  daftar.className = "gerakan-daftar";
  const kartu = exercises.map(gerakan => {
    const el = kartuGerakan(gerakan);
    daftar.appendChild(el);
    return el;
  });
  bagian.appendChild(daftar);

  if (kartu.length > GERAKAN_TAMPIL_AWAL) {
    const tersisa = kartu.length - GERAKAN_TAMPIL_AWAL;
    kartu.slice(GERAKAN_TAMPIL_AWAL).forEach(el => el.classList.add("sembunyi"));

    const tombol = document.createElement("button");
    tombol.type = "button";
    tombol.className = "gerakan-lainnya";
    tombol.textContent = `Tampilkan ${tersisa} gerakan lainnya`;
    tombol.addEventListener("click", () => {
      kartu.forEach(el => el.classList.remove("sembunyi"));
      tombol.remove();
    });
    bagian.appendChild(tombol);
  }

  const sumber = (exercises[0] && exercises[0].sumber_media) || {};
  const lisensi = document.createElement("p");
  lisensi.className = "gerakan-lisensi";
  lisensi.textContent =
    `Ilustrasi berasal dari ${sumber.nama || "katalog terbuka"}` +
    (sumber.lisensi ? ` dengan lisensi ${sumber.lisensi}` : "") +
    ". Panduan ini bersifat umum; hentikan latihan bila timbul nyeri dan " +
    "periksakan diri ke tenaga kesehatan.";
  bagian.appendChild(lisensi);

  turn.appendChild(bagian);

  if (!KURANGI_GERAK) {
    kartu.forEach(el => el.classList.add("masuk"));
    requestAnimationFrame(() => {
      kartu.forEach((el, i) => {
        el.style.transitionDelay = Math.min(i * 60, 300) + "ms";
        el.classList.add("tampil");
      });
    });
  }
}

function kartuGerakan(gerakan) {
  const kartu = document.createElement("article");
  kartu.className = "gerakan-kartu";

  const gambar = bangunGambar(gerakan);
  if (gambar) kartu.appendChild(gambar);

  const isi = document.createElement("div");
  isi.className = "gerakan-isi";

  const nama = document.createElement("h4");
  nama.textContent = gerakan.nama;
  isi.appendChild(nama);

  if (gerakan.nama_id) {
    const arti = document.createElement("p");
    arti.className = "gerakan-arti";
    arti.textContent = gerakan.nama_id;
    isi.appendChild(arti);
  }

  const disebut = (gerakan.disebut_sebagai || "").toLowerCase();
  if (disebut && disebut !== gerakan.nama.toLowerCase().replace(/-/g, " ")) {
    const rujuk = document.createElement("p");
    rujuk.className = "gerakan-rujuk";
    rujuk.textContent = `Disebut pada rencana sebagai "${gerakan.disebut_sebagai}"`;
    isi.appendChild(rujuk);
  }

  const tag = document.createElement("div");
  tag.className = "gerakan-tag";
  if (gerakan.pola_gerak) tag.appendChild(tagGerakan(gerakan.pola_gerak, "pola"));
  if (gerakan.alat) tag.appendChild(tagGerakan(gerakan.alat));
  (gerakan.kelompok_otot_utama || []).slice(0, 2)
    .forEach(otot => tag.appendChild(tagGerakan(otot)));
  if (tag.childElementCount) isi.appendChild(tag);

  const langkah = gerakan.langkah || [];
  if (langkah.length) {
    const daftar = document.createElement("ol");
    daftar.className = "gerakan-langkah";
    langkah.forEach(baris => {
      const li = document.createElement("li");
      li.textContent = baris;
      daftar.appendChild(li);
    });
    isi.appendChild(daftar);
  }

  if (gerakan.poin_kunci) {
    const kunci = document.createElement("p");
    kunci.className = "gerakan-kunci";
    kunci.innerHTML = "<b>Perhatikan.</b> " + escapeHtml(gerakan.poin_kunci);
    isi.appendChild(kunci);
  }

  kartu.appendChild(isi);
  return kartu;
}

function tagGerakan(teks, kelas) {
  const el = document.createElement("span");
  el.className = "tag" + (kelas ? " " + kelas : "");
  el.textContent = teks;
  return el;
}

function bangunGambar(gerakan) {
  const gambar = gerakan.gambar || [];
  if (!gambar.length) return null;

  const kotak = document.createElement("div");
  kotak.className = "gerakan-gambar";
  const bingkai = document.createElement("div");
  bingkai.className = "gerakan-bingkai";

  const lapisan = [];
  gambar.forEach((item, i) => {
    const foto = document.createElement("img");
    foto.src = item.url;
    foto.alt = `${gerakan.nama} — ${item.keterangan}`;
    foto.loading = "lazy";
    foto.className = "gerakan-bidang" + (i === 0 ? " aktif" : "");
    foto.addEventListener("error", () => {
      foto.remove();
      if (!bingkai.querySelector("img")) kotak.classList.add("gagal");
    });
    bingkai.appendChild(foto);
    lapisan.push(foto);
  });

  const keterangan = document.createElement("figcaption");
  keterangan.className = "gerakan-keterangan";
  keterangan.textContent = gambar[0].keterangan || "";
  bingkai.appendChild(keterangan);
  kotak.appendChild(bingkai);

  if (lapisan.length > 1) {
    kotak.appendChild(kendaliPeraga(kotak, lapisan, gambar, keterangan));
    if (pengamatPeraga) pengamatPeraga.observe(kotak);
  }
  return kotak;
}

function kendaliPeraga(kotak, lapisan, gambar, keterangan) {
  let indeks = 0;
  let pewaktu = null;

  const tombol = document.createElement("button");
  tombol.type = "button";
  tombol.className = "gerakan-putar";

  function tampilkan(i) {
    indeks = i % lapisan.length;
    lapisan.forEach((el, n) => el.classList.toggle("aktif", n === indeks));
    keterangan.textContent = gambar[indeks].keterangan || "";
  }

  function mulai() {
    if (pewaktu) return;
    pewaktu = setInterval(() => tampilkan(indeks + 1), JEDA_BINGKAI_MS);
    tombol.textContent = "Jeda";
    tombol.setAttribute("aria-pressed", "true");
  }

  function henti(sementara) {
    clearInterval(pewaktu);
    pewaktu = null;
    if (sementara) return;
    tombol.textContent = "Putar";
    tombol.setAttribute("aria-pressed", "false");
  }

  tombol.addEventListener("click", () => {
    if (pewaktu) { kotak._dijeda = true; henti(); }
    else { kotak._dijeda = false; mulai(); }
  });

  kotak._mulai = mulai;
  kotak._henti = henti;

  kotak._dijeda = KURANGI_GERAK;
  henti();
  return tombol;
}

const LABEL_JALUR = { prinsip: "jalur prinsip", gerakan: "jalur gerakan", cedera: "jalur cedera" };
const PDFJS_URL = "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.min.js";
const PDFJS_WORKER = "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";
let pdfjsSiap = null;
const cachePdf = {};

function muatPdfjs() {
  if (window.pdfjsLib) return Promise.resolve(window.pdfjsLib);
  if (!pdfjsSiap) {
    pdfjsSiap = new Promise((resolve, reject) => {
      const tag = document.createElement("script");
      tag.src = PDFJS_URL;
      tag.onload = () => {
        window.pdfjsLib.GlobalWorkerOptions.workerSrc = PDFJS_WORKER;
        resolve(window.pdfjsLib);
      };
      tag.onerror = () => { pdfjsSiap = null; reject(new Error("pdf.js gagal dimuat")); };
      document.head.appendChild(tag);
    });
  }
  return pdfjsSiap;
}

function normalTeks(t) {
  return String(t || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
}

async function gambarHalaman(wadah) {
  if (wadah.dataset.dimuat) return;
  wadah.dataset.dimuat = "1";
  const url = `/api/dokumen/${encodeURIComponent(wadah.dataset.sumber)}`;
  const nomor = Number(wadah.dataset.halaman);
  try {
    const pdfjs = await muatPdfjs();
    cachePdf[url] = cachePdf[url] || pdfjs.getDocument(url).promise;
    const dok = await cachePdf[url];
    const halaman = await dok.getPage(nomor);
    const dasar = halaman.getViewport({ scale: 1 });
    const skala = Math.min(2, (wadah.clientWidth || 320) * (window.devicePixelRatio || 1) / dasar.width);
    const viewport = halaman.getViewport({ scale: skala });
    const kanvas = document.createElement("canvas");
    kanvas.width = viewport.width;
    kanvas.height = viewport.height;
    const ctx = kanvas.getContext("2d");
    await halaman.render({ canvasContext: ctx, viewport }).promise;
    const target = normalTeks(wadah.dataset.sorot);
    const isi = await halaman.getTextContent();
    ctx.fillStyle = "rgba(255, 214, 0, 0.38)";
    for (const item of isi.items) {
      const kata = normalTeks(item.str);
      if (kata.length < 12 || !target.includes(kata)) continue;
      const tx = pdfjs.Util.transform(viewport.transform, item.transform);
      const tinggi = Math.hypot(tx[2], tx[3]);
      ctx.fillRect(tx[4], tx[5] - tinggi, item.width * viewport.scale, tinggi * 1.15);
    }
    wadah.innerHTML = "";
    wadah.appendChild(kanvas);
  } catch (e) {
    wadah.innerHTML = `<a class="halaman-tautan" href="${url}#page=${nomor}" target="_blank" rel="noopener">` +
      `Buka halaman ${nomor} di PDF</a>`;
  }
}

function addTrace(turn, retrieval) {
  if (!retrieval || !retrieval.length) return;
  const docs = retrieval.map(d => {
    const tag = LABEL_JALUR[d.jalur] || (d.is_core ? "dokumen inti" : "dokumen tambahan");
    const halaman = (d.hit_pages || []).map(h => {
      const url = `/api/dokumen/${encodeURIComponent(d.source)}`;
      return `<figure class="halaman-pdf">
        <div class="halaman-kanvas" data-sumber="${escapeHtml(d.source)}" data-halaman="${h.halaman}"
             data-sorot="${escapeHtml(h.sorot || "")}"><span class="halaman-muat">memuat halaman ${h.halaman}...</span></div>
        <figcaption><a href="${url}#page=${h.halaman}" target="_blank" rel="noopener">Halaman ${h.halaman}</a></figcaption>
      </figure>`;
    }).join("");
    return `<div class="doc" data-marker="${escapeHtml(d.marker)}">
      <div class="doc-head">
        <span class="cite">${escapeHtml(d.marker)}</span>
        <span class="tag">${tag}</span>
        <span class="name">${escapeHtml(d.source)}</span>
      </div>
      <div class="doc-meta">${d.num_hit_chunks} potongan dari dokumen ini masuk peringkat teratas.
        Bagian yang dipakai ditandai warna kuning.</div>
      ${halaman ? `<div class="daftar-halaman">${halaman}</div>` : ""}
    </div>`;
  }).join("");

  const el = document.createElement("details");
  el.className = "trace";
  el.innerHTML = `<summary>Lihat dokumen yang diambil (${retrieval.length})</summary>` +
                 `<div class="trace-body">${docs}</div>`;
  el.addEventListener("toggle", () => {
    if (el.open) el.querySelectorAll(".halaman-kanvas").forEach(gambarHalaman);
  });
  turn.appendChild(el);
}

const STATUS_SITASI = {
  didukung: { ikon: "\u2713", label: "Didukung dokumen", kelas: "ok" },
  dipindah: { ikon: "\u21aa", label: "Penanda dipindah", kelas: "pindah" },
  dilepas: { ikon: "\u2715", label: "Penanda dilepas", kelas: "lepas" },
};

function addPemeriksaanSitasi(turn, pemeriksaan) {
  const segmen = (pemeriksaan && pemeriksaan.segmen) || [];
  if (!segmen.length) return;
  const unik = [];
  const terlihat = new Set();
  for (const s of segmen) {
    const kunci = (s.bagian || "").toLowerCase() + "|" + (s.penanda || []).join(",");
    if (terlihat.has(kunci)) continue;
    terlihat.add(kunci);
    unik.push(s);
  }
  const statusDari = s => (s.dipindah_ke && s.dipindah_ke.length) ? "dipindah"
    : (s.putusan === "DIDUKUNG" ? "didukung" : (s.putusan ? "dilepas" : null));
  const hitung = { didukung: 0, dipindah: 0, dilepas: 0 };
  const baris = unik.map(s => {
    const status = statusDari(s);
    if (!status) return "";
    hitung[status] += 1;
    const st = STATUS_SITASI[status];
    const asal = (s.penanda || []).map(n => "S" + n).join(", ");
    const tujuan = (s.dipindah_ke || []).map(n => "S" + n).join(", ");
    const keterangan = status === "dipindah" ? `${asal} \u2192 ${tujuan}` : asal;
    return `<div class="sitasi-baris ${st.kelas}">
      <span class="sitasi-status">${st.ikon} ${st.label}</span>
      <span class="sitasi-penanda">${escapeHtml(keterangan)}</span>
      <div class="sitasi-bagian">${escapeHtml(s.bagian || "")}</div>
      ${s.alasan ? `<div class="sitasi-alasan">${escapeHtml(s.alasan)}</div>` : ""}
    </div>`;
  }).join("");
  const ringkasan = `${hitung.didukung + hitung.dipindah} penanda terverifikasi` +
    (hitung.dipindah ? `, ${hitung.dipindah} dipindah ke dokumen yang tepat` : "") +
    (hitung.dilepas ? `, ${hitung.dilepas} dilepas` : "");
  const el = document.createElement("details");
  el.className = "trace bukti-penanda";
  el.innerHTML = `<summary>Hasil pemeriksaan sitasi (${ringkasan})</summary>` +
    `<div class="trace-body"><p class="bukti-catatan">Sebelum rencana ditampilkan, setiap bagian yang diberi ` +
    `penanda diperiksa terhadap isi dokumen yang dirujuknya. Penanda yang menunjuk dokumen yang salah dipindahkan, ` +
    `dan penanda pada bagian yang tidak ditemukan di dokumen mana pun dilepas.</p>${baris}</div>`;
  turn.appendChild(el);
}

function addVerifikasi(turn, verifikasi) {
  if (!verifikasi || !verifikasi.length) return;
  const valid = verifikasi.filter(v => v.valid);
  const palingMirip = valid.filter(v => v.paling_mirip).length;
  const rata = valid.length
    ? valid.reduce((jumlah, v) => jumlah + v.kemiripan, 0) / valid.length
    : null;
  const baris = verifikasi.map(v => {
    if (!v.valid) {
      return `<div class="doc bukti tidak-valid">
        <div class="doc-head"><span class="cite unknown">${escapeHtml(v.penanda)}</span>
          <span class="tag">tidak merujuk dokumen yang diambil</span></div>
        <div class="bukti-kalimat">${escapeHtml(v.kalimat)}</div>
      </div>`;
    }
    const banding = v.pembanding
      ? `${escapeHtml(v.pembanding)} paling tinggi ${formatAngka(v.kemiripan_pembanding)}`
      : "tidak ada dokumen lain";
    return `<div class="doc bukti${v.paling_mirip ? "" : " kalah"}">
      <div class="doc-head">
        <span class="cite">${escapeHtml(v.penanda)}</span>
        <span class="bukti-skor">kemiripan ${formatAngka(v.kemiripan)}</span>
        <span class="tag">${v.paling_mirip ? "dokumen yang dirujuk paling mirip" : "dokumen lain lebih mirip"}</span>
      </div>
      <div class="bukti-kalimat">${escapeHtml(v.kalimat)}</div>
      <div class="doc-meta">chunk ke-${v.chunk_index} dari ${escapeHtml(v.sumber)} · dokumen lain: ${banding}</div>
      <div class="snippet">${escapeHtml(v.cuplikan)}...</div>
    </div>`;
  }).join("");
  const ringkasan = `${palingMirip} dari ${valid.length} penanda paling mirip dengan dokumen yang dirujuk` +
    (rata === null ? "" : `, rata-rata kemiripan ${formatAngka(rata.toFixed(2))}`);
  const el = document.createElement("details");
  el.className = "trace bukti-penanda";
  el.innerHTML = `<summary>Cek bukti penanda sumber (${ringkasan})</summary>` +
    `<div class="trace-body"><p class="bukti-catatan">Setiap kalimat bertanda diubah menjadi vektor oleh ` +
    `BGE-M3, lalu dibandingkan dengan vektor semua chunk dokumen yang diambil memakai cosine similarity. ` +
    `Yang ditampilkan adalah chunk paling mirip pada dokumen yang dirujuk, beserta skor tertinggi dari ` +
    `dokumen lain sebagai pembanding.</p>${baris}</div>`;
  turn.appendChild(el);
}

function addFeedback(turn, data) {
  const box = document.createElement("div");
  box.className = "feedback";
  box.innerHTML = `
    <div class="q">Menurutmu rencana ini berguna?</div>
    <div class="fb-buttons">
      <button class="fb" data-rating="berguna" type="button">Berguna</button>
      <button class="fb" data-rating="tidak_berguna" type="button">Belum berguna</button>
    </div>
    <div class="fb-reason">
      <input type="text" class="fb-alasan" placeholder="Alasannya (boleh dikosongkan)" maxlength="500">
      <button class="fb" data-send="1" type="button">Kirim</button>
    </div>
    <label class="fb-izin">
      <input type="checkbox" class="fb-tampil">
      <span>Tampilkan alasanku di bagian Ulasan Pengguna, tanpa identitas</span>
    </label>`;

  let picked = null;
  const reason = box.querySelector(".fb-reason");
  const reasonInput = box.querySelector(".fb-alasan");
  const izin = box.querySelector(".fb-izin");
  const tampilInput = box.querySelector(".fb-tampil");

  box.querySelectorAll(".fb[data-rating]").forEach(btn => {
    btn.addEventListener("click", () => {
      picked = btn.dataset.rating;
      box.querySelectorAll(".fb[data-rating]")
         .forEach(b => b.classList.remove("picked"));
      btn.classList.add("picked");
      reason.classList.add("show");
      izin.classList.add("show");
      reasonInput.focus();
    });
  });

  async function submit() {
    if (!picked || perluTanyaIzin(box, reasonInput, tampilInput, submit)) return;
    const alasan = reasonInput.value.trim();
    const tampil = tampilInput.checked && alasan.length > 0;
    try {
      const res = await post("/api/feedback", {
        session_id: sessionId,
        rating: picked,
        reason: alasan,
        profile: Object.fromEntries((data.profile || []).map(r => [r.label, r.value])),
        sources: data.sources || [],
        plan_excerpt: (data.plan || "").slice(0, 300),
        tampilkan: tampil
      });
      if (!res.ok) throw new Error("masukan ditolak peladen");
      box.innerHTML = tampil
        ? `<div class="fb-done">Terima kasih, ulasanmu sudah tampil di bagian <a href="#ulasan">Ulasan Pengguna</a>.</div>`
        : `<div class="fb-done">Terima kasih, masukanmu sudah tercatat.</div>`;
      muatUlasan();
    } catch (e) {
      box.innerHTML = `<div class="q">Gagal mengirim masukan. Coba lagi nanti.</div>`;
    }
  }

  box.querySelector('.fb[data-send]').addEventListener("click", submit);
  reasonInput.addEventListener("keydown", e => { if (e.key === "Enter") submit(); });
  turn.appendChild(box);
}

function perluTanyaIzin(box, reasonInput, tampilInput, kirim) {
  if (tampilInput.checked || !reasonInput.value.trim() || box.dataset.izinDitanya) return false;
  box.dataset.izinDitanya = "1";
  const izin = box.querySelector(".fb-izin");
  izin.classList.add("perlu-dicek");
  const peringatan = document.createElement("div");
  peringatan.className = "fb-peringatan";
  peringatan.setAttribute("role", "alert");
  peringatan.innerHTML = `
    <p>Kotak izin belum dicentang, jadi alasanmu hanya tersimpan dan tidak tampil di bagian Ulasan Pengguna. Mau ditampilkan tanpa identitas?</p>
    <div class="fb-peringatan-tombol">
      <button class="fb" type="button" data-pilih="tampil">Ya, tampilkan</button>
      <button class="fb" type="button" data-pilih="simpan">Kirim tanpa ditampilkan</button>
    </div>`;
  izin.after(peringatan);
  const tombol = peringatan.querySelectorAll("button");
  function pilih(tampil) {
    tombol.forEach(b => { b.disabled = true; });
    tampilInput.checked = tampil;
    kirim();
  }
  tombol[0].addEventListener("click", () => pilih(true));
  tombol[1].addEventListener("click", () => pilih(false));
  peringatan.scrollIntoView({ block: "nearest", behavior: "smooth" });
  return true;
}

function addChips(turn) {
  const label = document.createElement("div");
  label.className = "chips-label";
  label.textContent = "Kamu bisa tanya lanjutan, misalnya:";
  const box = document.createElement("div");
  box.className = "chips";
  SARAN.forEach(teks => {
    const b = document.createElement("button");
    b.className = "chip";
    b.type = "button";
    b.textContent = teks;
    b.addEventListener("click", () => {
      if (busy) return;
      input.value = teks;
      form.requestSubmit();
    });
    box.appendChild(b);
  });
  turn.appendChild(label);
  turn.appendChild(box);
}

function siapkanCetak() {
  const lama = document.getElementById("cetakArea");
  if (lama) lama.remove();
  const area = document.createElement("div");
  area.id = "cetakArea";
  const tanggal = new Intl.DateTimeFormat("id-ID", { dateStyle: "long", timeStyle: "short" })
    .format(new Date());
  area.innerHTML = `<div class="cetak-kepala"><b>FitWise</b> · Percakapan · ${escapeHtml(tanggal)}</div>`;
  const salinan = log.cloneNode(true);
  salinan.removeAttribute("id");
  salinan.className = "cetak-log";
  salinan.querySelectorAll(".sembunyi").forEach(el => el.classList.remove("sembunyi"));
  salinan.querySelectorAll(".feedback, .chips, .chips-label, .copy, details, .gerakan-putar, .gerakan-lainnya, button.cite")
    .forEach(el => {
      if (el.matches("button.cite")) {
        const label = document.createElement("span");
        label.className = "cite";
        label.textContent = el.textContent;
        el.replaceWith(label);
      } else {
        el.remove();
      }
    });
  area.appendChild(salinan);
  document.body.appendChild(area);
  document.body.classList.add("cetak-chat");
}

function selesaiCetak() {
  document.body.classList.remove("cetak-chat");
  const area = document.getElementById("cetakArea");
  if (area) area.remove();
}

async function muatBasisPengetahuan() {
  const wadah = document.getElementById("sumberDaftar");
  const angka = document.getElementById("angkaKb");
  try {
    const data = await (await fetch("/api/knowledge-base")).json();
    if (!data.documents) throw new Error("belum siap");

    const isiStat = (id, nilai) => {
      const el = document.getElementById(id);
      if (el) { el.dataset.nilai = String(nilai); el.textContent = nilai; }
    };
    isiStat("statDokumen", data.total_documents);
    isiStat("statPotongan", data.total_chunks.toLocaleString("id-ID"));
    isiStat("statKarakter", Math.round(data.total_characters / 1000) + "rb");

    angka.innerHTML = [
      [data.total_documents, "dokumen ilmiah"],
      [data.total_chunks.toLocaleString("id-ID"), "potongan terindeks"],
      [Math.round(data.total_characters / 1000) + "rb", "karakter"],
      ["1024", "dimensi vektor"]
    ].map(([n, l]) =>
      `<div class="kartu"><div class="nilai">${n}</div>` +
      `<div class="label">${l}</div></div>`).join("");

    wadah.innerHTML = data.documents.map(d =>
      `<div class="sumber-baris">
         <span class="kat">${escapeHtml(d.kategori)}` +
      (d.is_core ? ' <span class="inti">inti</span>' : '') + `</span>
         <span class="berkas">${escapeHtml(d.source)}</span>
         <span class="jml">${d.num_chunks} potongan</span>
       </div>`).join("");
  } catch (e) {
    wadah.innerHTML = '<div class="sumber-baris">' +
      '<span class="berkas">Daftar sumber tersedia setelah sistem siap.</span></div>';
  }
}

async function muatUlasan(tambah = false) {
  const ringkasan = document.getElementById("ulasanRingkasan");
  const daftar = document.getElementById("ulasanDaftar");
  const tombol = document.getElementById("ulasanLagi");
  if (!ringkasan || !daftar || !tombol) return;

  const lewati = tambah ? ulasanTermuat : 0;
  try {
    const res = await fetch(`/api/ulasan?batas=${ULASAN_PER_HALAMAN}&lewati=${lewati}`);
    const data = await res.json();
    if (!res.ok || !data.ringkasan) throw new Error("belum siap");

    const r = data.ringkasan;
    const persen = r.proporsi_berguna === null ? "–" : Math.round(r.proporsi_berguna * 100) + "%";
    ringkasan.innerHTML = [
      [r.total.toLocaleString("id-ID"), "penilaian masuk"],
      [persen, "menilai berguna"],
      [data.jumlah_ulasan.toLocaleString("id-ID"), "ulasan ditampilkan"]
    ].map(([n, l]) =>
      `<div class="ulasan-angka"><div class="nilai">${n}</div><div class="label">${l}</div></div>`
    ).join("");

    const kartu = data.ulasan.map(kartuUlasan).join("");
    if (tambah) {
      daftar.insertAdjacentHTML("beforeend", kartu);
    } else {
      daftar.innerHTML = kartu || `<div class="ulasan-kosong">Belum ada ulasan yang ditampilkan.
        Susun rencanamu, lalu beri penilaian di akhir rencana.</div>`;
    }
    ulasanTermuat = lewati + data.ulasan.length;
    tombol.hidden = ulasanTermuat >= data.jumlah_ulasan;
  } catch (e) {
    if (!tambah) {
      ringkasan.innerHTML = "";
      daftar.innerHTML = `<div class="ulasan-kosong">Ulasan tersedia setelah sistem siap.</div>`;
    }
    tombol.hidden = true;
  }
}

function kartuUlasan(u) {
  const berguna = u.rating === "berguna";
  const tanggalSah = /^\d{4}-\d{2}-\d{2}$/.test(u.tanggal || "");
  const tanggal = tanggalSah
    ? `<time datetime="${u.tanggal}">${FORMAT_TANGGAL_ULASAN.format(new Date(u.tanggal + "T00:00:00"))}</time>`
    : "";
  const konteks = Object.values(u.konteks || {}).map(escapeHtml).join(" · ");
  return `<article class="ulasan-kartu">
      <div class="ulasan-kepala">
        <span class="ulasan-nilai ${berguna ? "berguna" : "belum"}">${berguna ? "Berguna" : "Belum berguna"}</span>
        ${tanggal}
      </div>
      <blockquote>${escapeHtml(u.alasan)}</blockquote>
      ${konteks ? `<div class="ulasan-konteks">${konteks}</div>` : ""}
    </article>`;
}

(function tukarTema() {
  const kotak = Array.from(document.querySelectorAll(".tema-kotak"));
  if (!kotak.length) return;

  const akar = document.documentElement;

  function terapkan(tema) {
    akar.setAttribute("data-tema", tema);
    kotak.forEach(el => {
      el.setAttribute("aria-pressed", el.dataset.tema === tema ? "true" : "false");
    });
  }

  terapkan(akar.getAttribute("data-tema") === "gelap" ? "gelap" : "terang");

  kotak.forEach(el => {
    el.addEventListener("click", () => {
      const tema = el.dataset.tema;
      try { localStorage.setItem("fitwise_tema", tema); } catch (e) {}
      terapkan(tema);
    });
  });
})();

sembunyikanSasaran();

if (document.getElementById("pemuat")) {
  document.addEventListener("fitwise:siap", siapkanMunculSekali, { once: true });

  setTimeout(siapkanMunculSekali, 15000);
} else {
  siapkanMunculSekali();
}

(function layarPemuatan() {
  const pemuat = document.getElementById("pemuat");
  if (!pemuat) return;

  const bilah = pemuat.querySelector(".pemuat-garis span");
  const keterangan = pemuat.querySelector(".pemuat-teks");

  let pernah = false;
  try {
    pernah = sessionStorage.getItem("fitwise_pemuat") === "1";
    sessionStorage.setItem("fitwise_pemuat", "1");
  } catch (e) {
    
  }

  const durasi = (PENDEKKAN_SAAT_MUAT_ULANG && pernah)
    ? TAMPIL_SINGKAT_MS
    : TAMPIL_PENUH_MS;

  const awal = performance.now();
  let sudah = false;
  let siapHalaman = false;

  document.body.classList.add("terkunci");

  function gambarBilah(sekarang) {
    if (sudah || !bilah) return;
    const bagian = Math.min((sekarang - awal) / durasi, 1);
    bilah.style.width = (bagian * 100).toFixed(1) + "%";
    if (bagian < 1) requestAnimationFrame(gambarBilah);
  }

  function bukaTirai() {
    if (sudah) return;
    sudah = true;
    if (bilah) bilah.style.width = "100%";

    document.body.classList.remove("terkunci");
    document.dispatchEvent(new CustomEvent("fitwise:siap"));

    pemuat.classList.add("selesai");
    if (!KURANGI_GERAK) {
      document.body.classList.add("zoom-keluar");
      setTimeout(() => document.body.classList.remove("zoom-keluar"), 1000);
    }
    setTimeout(() => pemuat.remove(), 700);
  }

  function cobaBuka() {
    if (sudah || !siapHalaman) return;
    const sisa = durasi - (performance.now() - awal);
    if (sisa > 0) setTimeout(cobaBuka, sisa);
    else bukaTirai();
  }

  if (KURANGI_GERAK) {
    pemuat.remove();
    document.body.classList.remove("terkunci");
    document.dispatchEvent(new CustomEvent("fitwise:siap"));
    return;
  }

  requestAnimationFrame(gambarBilah);

  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(() => {
      if (!sudah && keterangan) keterangan.textContent = "Menyiapkan tampilan";
    });
  }

  function tandaiSiap() {
    siapHalaman = true;
    if (!sudah && keterangan) keterangan.textContent = "Hampir siap";
    cobaBuka();
  }

  if (document.readyState === "complete") tandaiSiap();
  else window.addEventListener("load", tandaiSiap, { once: true });

  setTimeout(bukaTirai, durasi + JEDA_PENGAMAN_EKSTRA_MS);
})();

(function ukurNav() {
  const bilah = document.querySelector("nav");
  if (!bilah) return;

  function perbarui() {
    document.documentElement.style.setProperty(
      "--tinggi-nav", bilah.offsetHeight + "px"
    );
  }

  perbarui();
  window.addEventListener("resize", perbarui);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(perbarui);
})();

(function animasiMerek() {
  const merek = document.querySelector(".brand");
  if (!merek) return;

  const tanda = merek.querySelector(".tanda");
  const wordmark = merek.querySelector(".wordmark");
  if (!tanda || !wordmark) return;

  const teksAwal = wordmark.firstChild;
  if (teksAwal && teksAwal.nodeType === Node.TEXT_NODE) {
    const kumpulan = document.createDocumentFragment();
    Array.from(teksAwal.textContent).forEach(karakter => {
      const el = document.createElement("span");
      el.className = "huruf";
      el.textContent = karakter;
      kumpulan.appendChild(el);
    });
    wordmark.replaceChild(kumpulan, teksAwal);
  }
  const titik = wordmark.querySelector(".titik");
  if (titik) titik.classList.add("huruf");

  const huruf = Array.from(wordmark.querySelectorAll(".huruf"));

  function ukurLebar() {
    merek.style.setProperty("--lebar-merek", wordmark.offsetWidth + 4 + "px");
  }
  ukurLebar();
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(ukurLebar);
  window.addEventListener("resize", ukurLebar);

  if (KURANGI_GERAK) {
    merek.classList.add("terbuka");
    return;
  }

  merek.classList.add("berputar");

  let pewaktu = null;
  let berjalan = false;

  function jadwalkan(fn, ms) {
    clearTimeout(pewaktu);
    pewaktu = setTimeout(fn, ms);
  }

  function buka() {
    tanda.style.transitionDelay = "0ms";
    huruf.forEach((el, i) => {
      el.style.transitionDelay = (220 + i * MEREK_JEDA_HURUF_MS) + "ms";
    });
    merek.classList.add("terbuka");
    jadwalkan(tutup, 220 + huruf.length * MEREK_JEDA_HURUF_MS + MEREK_TAHAN_TERBUKA_MS);
  }

  function tutup() {
    huruf.forEach((el, i) => {
      el.style.transitionDelay = ((huruf.length - 1 - i) * MEREK_JEDA_HURUF_MS) + "ms";
    });
    tanda.style.transitionDelay = (huruf.length * MEREK_JEDA_HURUF_MS + 140) + "ms";
    merek.classList.remove("terbuka");
    jadwalkan(buka, huruf.length * MEREK_JEDA_HURUF_MS + MEREK_TAHAN_TERTUTUP_MS + 300);
  }

  function mulai() {
    if (berjalan) return;
    berjalan = true;
    requestAnimationFrame(buka);
  }

  function henti() {
    berjalan = false;
    clearTimeout(pewaktu);
  }

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) henti();
    else mulai();
  });

  if (document.getElementById("pemuat")) {
    document.addEventListener("fitwise:siap", mulai, { once: true });
    setTimeout(mulai, 15000);
  } else {
    mulai();
  }
})();

log.addEventListener("click", (event) => {
  const tombol = event.target.closest("button.cite[data-marker]");
  if (tombol) sorotSumber(tombol);
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = input.value.trim();
  if (!message || busy) return;

  addTurn("Kamu", message);
  input.value = "";
  input.style.height = "auto";
  setBusy(true);
  const typing = addTyping();

  try {
    const { ok, data } = await post("/api/chat", { message, session_id: sessionId });
    typing.remove();

    if (data.session_id) sessionId = data.session_id;

    if (!ok) {
      const info = data.filled_fields !== undefined
        ? `\n\nProfilmu masih tersimpan (${data.filled_fields} dari ` +
          `${data.total_fields} terisi). Coba kirim ulang pesanmu.`
        : "";
      addTurn("FitWise", (data.error || "Terjadi kesalahan.") + info, "error");
      if (data.profile) renderProfile(data.profile);
      return;
    }

    renderProfile(data.profile);
    const siap = data.status === "rencana_siap";
    const lanjutan = data.status === "jawaban_lanjutan";
    const body = siap ? data.plan : data.message;
    const turn = addTurn("FitWise", body || "", null,
                         (siap || lanjutan) ? data.citations : null, data.exercises);

    if (lanjutan) {
      addMeta(turn, data);
      addGerakan(turn, data.exercises);
      addTrace(turn, data.retrieval);
      addPemeriksaanSitasi(turn, data.pemeriksaan_sitasi);
    }

    if (siap) {
      addMeta(turn, data);
      addCopy(turn, data.plan || "");
      if (data.compliance && data.compliance.patuh === false) {
        const el = document.createElement("div");
        el.className = "notice";
        el.textContent = "Catatan kepatuhan: " +
          (data.compliance.pelanggaran || []).join(", ");
        turn.appendChild(el);
      }
      addGerakan(turn, data.exercises);
      addTrace(turn, data.retrieval);
      addPemeriksaanSitasi(turn, data.pemeriksaan_sitasi);
      addFeedback(turn, data);
      addChips(turn);
    }

  } catch (e) {
    typing.remove();
    const pesan = e.name === "AbortError"
      ? "Server tidak membalas dalam 3 menit. Biasanya ini karena layanan model " +
        "sedang sibuk atau kuota harian habis. Tunggu sebentar lalu kirim ulang pesanmu."
      : "Gagal menghubungi server. Pastikan server masih jalan, lalu coba lagi.";
    addTurn("FitWise", pesan, "error");
  } finally {
    setBusy(false);
  }
});

input.addEventListener("input", () => {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 130) + "px";
});

input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});

document.getElementById("reset").addEventListener("click", async () => {
  if (busy) return;
  await post("/api/reset", { session_id: sessionId });
  log.innerHTML = "";
  renderProfile(null);
  addTurn("FitWise", "Halo! Kamu mau program latihan seperti apa?");
  input.focus();
});

document.getElementById("cetak").addEventListener("click", () => {
  if (busy) return;
  siapkanCetak();
  window.print();
});

window.addEventListener("afterprint", selesaiCetak);

renderProfile(null);

addTurn("FitWise", "Halo! Kamu mau program latihan seperti apa?");

checkHealth();

document.querySelectorAll('a[href="#chat"]').forEach(a => {
  a.addEventListener("click", () => setTimeout(() => input.focus(), 400));
});

(function () {
  var kotak = document.getElementById('mulaiCepat'), isian = document.getElementById('input');
  if (kotak && isian) {
    kotak.addEventListener('click', function (e) {
      var chip = e.target.closest('.mc-chip');
      if (!chip) return;
      isian.value = chip.textContent.trim(); isian.focus(); kotak.classList.add('sembunyi');
    });
  } 
  var tautan = document.querySelectorAll('nav .tautan a');
  var bagian = [].map.call(tautan, function (a) { return document.querySelector(a.getAttribute('href')); });
  if (tautan.length && window.IntersectionObserver) {
    var pengamat = new IntersectionObserver(function (masuk) {
      masuk.forEach(function (x) {
        if (!x.isIntersecting) return;
        var i = bagian.indexOf(x.target);
        if (i < 0) return;
        tautan.forEach(function (a) { a.classList.remove('aktif'); });
        tautan[i].classList.add('aktif');
      });
    }, { rootMargin: '-45% 0px -50% 0px' });
    bagian.forEach(function (b) { if (b) pengamat.observe(b); });
  }

  var profil = document.getElementById('profile');
  if (profil && window.MutationObserver) {
    new MutationObserver(function () {
      profil.querySelectorAll('.field').forEach(function (f) {
        var v = f.querySelector('.v');
        f.classList.toggle('terisi', !(!v || /belum diisi/i.test(v.textContent)));
      });
      if (kotak && !/belum diisi/i.test(profil.textContent)) kotak.classList.add('sembunyi');
    }).observe(profil, { childList: true, subtree: true, characterData: true });
  }
})();

muatBasisPengetahuan();

document.getElementById("ulasanLagi")?.addEventListener("click", () => muatUlasan(true));

muatUlasan();
