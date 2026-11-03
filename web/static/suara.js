const POLA_HARI = /^\s*(?:[-*•]\s*)?\**\s*(Hari\s+\d+(?:(?:\s*,\s*(?:dan\s+)?|\s+dan\s+|\s*&\s*|\s*(?:sampai|-|–)\s*)(?:Hari\s+)?\d+)*)/i;
const POLA_BUTIR = /^\s*(?:[-*•]|\d+[.)])\s+/;

function rapikanLabelHari(label) {
  return label
    .replace(/\s+/g, " ")
    .replace(/\s*,\s*/g, ", ")
    .replace(/\s+Hari\s+/gi, " ")
    .replace(/,\s*dan\s+|\s*&\s*/i, " dan ")
    .replace(/\s*(?:-|–)\s*/, " sampai ")
    .replace(/^hari/i, "Hari")
    .trim();
}

function hanyaJudul(baris) {
  const polos = baris.replace(/\*+/g, "").trim();
  return /:$/.test(polos) || /^Hari\s+[\d\s,&\-–]*(?:(?:dan|sampai)\s+(?:Hari\s+)?\d+\s*)*$/i.test(polos);
}

function potongHari(teks) {
  const hasil = [];
  let kini = null;
  (teks || "").replace(/\r/g, "").split("\n").forEach(baris => {
    const cocok = baris.match(POLA_HARI);
    if (cocok) {
      kini = { label: rapikanLabelHari(cocok[1]), baris: [baris.trim()], tutup: false };
      hasil.push(kini);
      return;
    }
    if (!kini || kini.tutup) return;
    const isi = baris.trim();
    if (!isi) {
      const menungguIsi = kini.baris.length === 1 && hanyaJudul(kini.baris[0]);
      if (!menungguIsi) kini.tutup = true;
      return;
    }
    if (kini.baris.length > 1 && !POLA_BUTIR.test(baris)) {
      kini.tutup = true;
      return;
    }
    kini.baris.push(isi);
  });
  return hasil.map(({ label, baris }) => ({ label, teks: teksUntukSuara(baris) }));
}

function teksUntukSuara(baris) {
  return baris
    .map(b => b
      .replace(/\[S\d{1,2}(?:\s*,\s*S?\d{1,2})*\]/g, "")
      .replace(POLA_BUTIR, "")
      .replace(/\*+/g, "")
      .replace(/\s+([.,;:])/g, "$1")
      .replace(/\s+/g, " ")
      .trim()
      .replace(/:$/, "."))
    .filter(Boolean)
    .map(b => /[.!?]$/.test(b) ? b : b + ".")
    .join(" ");
}

function teksBalasan(gelembung) {
  const salinan = gelembung.cloneNode(true);
  salinan.querySelectorAll(".cite").forEach(el => el.remove());
  return salinan.textContent;
}

const IKON_PUTAR = '<svg viewBox="0 0 12 12" aria-hidden="true" focusable="false"><path d="M3 1.8v8.4L10 6z" fill="currentColor"/></svg>';
const IKON_HENTI = '<svg viewBox="0 0 12 12" aria-hidden="true" focusable="false"><rect x="2.5" y="2.5" width="7" height="7" fill="currentColor"/></svg>';

const pembaca = (function () {
  const audio = new Audio();
  const simpanan = new Map();
  let tombolAktif = null;
  let ucapan = null;

  function lepas() {
    if (!tombolAktif) return;
    tombolAktif.classList.remove("memuat");
    tombolAktif.setAttribute("aria-pressed", "false");
    tombolAktif.querySelector(".dengar-ikon").innerHTML = IKON_PUTAR;
    tombolAktif = null;
  }

  function henti() {
    audio.pause();
    if (ucapan && window.speechSynthesis) window.speechSynthesis.cancel();
    ucapan = null;
    lepas();
  }

  audio.addEventListener("ended", lepas);
  audio.addEventListener("error", lepas);

  async function ambilAudio(teks) {
    if (simpanan.has(teks)) return simpanan.get(teks);
    const res = await fetch("/api/suara", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ teks })
    });
    if (!res.ok) throw new Error("suara AI tidak tersedia");
    const alamat = URL.createObjectURL(await res.blob());
    simpanan.set(teks, alamat);
    return alamat;
  }

  function suaraPeramban(teks, tombol) {
    if (!("speechSynthesis" in window)) return false;
    const u = new SpeechSynthesisUtterance(teks);
    u.lang = "id-ID";
    const indo = window.speechSynthesis.getVoices().find(v => /^id/i.test(v.lang));
    if (indo) u.voice = indo;
    u.onend = () => { if (tombolAktif === tombol) lepas(); };
    u.onerror = u.onend;
    ucapan = u;
    window.speechSynthesis.speak(u);
    return true;
  }

  async function putar(tombol, teks, catatan) {
    const sama = tombolAktif === tombol;
    henti();
    if (sama) return;

    tombolAktif = tombol;
    tombol.classList.add("memuat");
    tombol.setAttribute("aria-pressed", "true");
    tombol.querySelector(".dengar-ikon").innerHTML = IKON_HENTI;

    try {
      const alamat = await ambilAudio(teks);
      if (tombolAktif !== tombol) return;
      audio.src = alamat;
      await audio.play();
      tombol.classList.remove("memuat");
    } catch (e) {
      if (tombolAktif !== tombol) return;
      tombol.classList.remove("memuat");
      if (suaraPeramban(teks, tombol)) {
        catatan.hidden = false;
      } else {
        catatan.textContent = "Suara belum bisa diputar di peramban ini.";
        catatan.hidden = false;
        lepas();
      }
    }
  }

  function hentiBilaHilang() {
    if (tombolAktif && !tombolAktif.isConnected) henti();
  }

  return { putar, henti, hentiBilaHilang };
})();

function pasangPembacaJadwal(giliran) {
  if (giliran.dataset.dengar) return;
  const gelembung = giliran.querySelector(".bubble");
  if (!gelembung || gelembung.classList.contains("dots")) return;

  const hari = potongHari(teksBalasan(gelembung)).filter(h => h.teks);
  giliran.dataset.dengar = "1";
  if (!hari.length) return;

  const bilah = document.createElement("div");
  bilah.className = "dengar";

  const label = document.createElement("span");
  label.className = "dengar-label";
  label.textContent = "Dengarkan jadwal";
  bilah.appendChild(label);

  const catatan = document.createElement("p");
  catatan.className = "dengar-catatan";
  catatan.hidden = true;
  catatan.textContent = "Suara AI sedang tidak tersedia, jadi jadwal dibacakan dengan suara bawaan peramban.";

  hari.forEach(h => {
    const tombol = document.createElement("button");
    tombol.type = "button";
    tombol.className = "dengar-hari";
    tombol.setAttribute("aria-pressed", "false");
    tombol.innerHTML = `<span class="dengar-ikon">${IKON_PUTAR}</span><span class="dengar-nama"></span>`;
    tombol.querySelector(".dengar-nama").textContent = h.label;
    tombol.addEventListener("click", () => pembaca.putar(tombol, h.teks, catatan));
    bilah.appendChild(tombol);
  });

  bilah.appendChild(catatan);
  gelembung.after(bilah);
}

(function pembacaJadwal() {
  const log = document.getElementById("log");
  if (!log || !window.MutationObserver) return;

  new MutationObserver(catatan => {
    if (catatan.some(c => c.removedNodes.length)) pembaca.hentiBilaHilang();
    catatan.forEach(c => c.addedNodes.forEach(n => {
      if (n.nodeType === 1 && n.classList.contains("turn") && n.classList.contains("bot")) {
        pasangPembacaJadwal(n);
      }
    }));
  }).observe(log, { childList: true });

  log.querySelectorAll(".turn.bot").forEach(pasangPembacaJadwal);
})();

const LAJU_REKAMAN = 16000;
const BATAS_REKAM_MS = 30000;

function pcmKeWav(sampel, laju) {
  const data = new DataView(new ArrayBuffer(44 + sampel.length * 2));
  const tulis = (posisi, teks) => {
    for (let i = 0; i < teks.length; i++) data.setUint8(posisi + i, teks.charCodeAt(i));
  };
  tulis(0, "RIFF");
  data.setUint32(4, 36 + sampel.length * 2, true);
  tulis(8, "WAVE");
  tulis(12, "fmt ");
  data.setUint32(16, 16, true);
  data.setUint16(20, 1, true);
  data.setUint16(22, 1, true);
  data.setUint32(24, laju, true);
  data.setUint32(28, laju * 2, true);
  data.setUint16(32, 2, true);
  data.setUint16(34, 16, true);
  tulis(36, "data");
  data.setUint32(40, sampel.length * 2, true);
  for (let i = 0; i < sampel.length; i++) {
    const nilai = Math.max(-1, Math.min(1, sampel[i]));
    data.setInt16(44 + i * 2, nilai < 0 ? nilai * 0x8000 : nilai * 0x7fff, true);
  }
  return new Blob([data], { type: "audio/wav" });
}

async function rekamanKeWav(rekaman) {
  const Konteks = window.AudioContext || window.webkitAudioContext;
  const konteks = new Konteks();
  try {
    const sumber = await konteks.decodeAudioData(await rekaman.arrayBuffer());
    const panjang = Math.max(1, Math.ceil(sumber.duration * LAJU_REKAMAN));
    const luring = new OfflineAudioContext(1, panjang, LAJU_REKAMAN);
    const putar = luring.createBufferSource();
    putar.buffer = sumber;
    putar.connect(luring.destination);
    putar.start();
    const hasil = await luring.startRendering();
    return pcmKeWav(hasil.getChannelData(0), LAJU_REKAMAN);
  } finally {
    konteks.close();
  }
}

(function masukanSuara() {
  const tombol = document.getElementById("mic");
  const kotak = document.getElementById("input");
  const status = document.getElementById("micStatus");
  if (!tombol || !kotak) return;

  const bisaRekam = navigator.mediaDevices && navigator.mediaDevices.getUserMedia
    && window.MediaRecorder && (window.AudioContext || window.webkitAudioContext);
  if (!bisaRekam) {
    tombol.hidden = true;
    return;
  }

  let perekam = null;
  let aliran = null;
  let potongan = [];
  let pewaktu = null;

  function tampilkanStatus(teks) {
    if (!status) return;
    status.textContent = teks;
    status.hidden = !teks;
  }

  function aturTombol(keadaan) {
    tombol.classList.toggle("merekam", keadaan === "rekam");
    tombol.classList.toggle("memproses", keadaan === "proses");
    tombol.setAttribute("aria-pressed", keadaan === "rekam" ? "true" : "false");
    tombol.disabled = keadaan === "proses";
  }

  async function mulai() {
    try {
      aliran = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 }
      });
    } catch (e) {
      tampilkanStatus(e && e.name === "NotAllowedError"
        ? "Izin mikrofon ditolak. Izinkan mikrofon pada pengaturan peramban."
        : "Mikrofon tidak ditemukan.");
      return;
    }
    potongan = [];
    perekam = new MediaRecorder(aliran);
    perekam.addEventListener("dataavailable", e => { if (e.data.size) potongan.push(e.data); });
    perekam.addEventListener("stop", olahRekaman);
    perekam.start();
    aturTombol("rekam");
    tampilkanStatus("Merekam. Klik tombol mikrofon lagi kalau sudah selesai bicara.");
    pewaktu = setTimeout(henti, BATAS_REKAM_MS);
  }

  function henti() {
    clearTimeout(pewaktu);
    if (perekam && perekam.state !== "inactive") perekam.stop();
  }

  async function olahRekaman() {
    const jenis = perekam.mimeType || "audio/webm";
    perekam = null;
    aliran.getTracks().forEach(t => t.stop());
    aturTombol("proses");
    tampilkanStatus("Mengubah suara menjadi teks...");
    try {
      const wav = await rekamanKeWav(new Blob(potongan, { type: jenis }));
      const res = await fetch("/api/transkripsi", {
        method: "POST",
        headers: { "Content-Type": "audio/wav" },
        body: wav
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "transkripsi gagal");
      const teks = (data.teks || "").trim();
      if (!teks) {
        tampilkanStatus("Tidak ada ucapan yang terdengar. Coba lagi.");
        return;
      }
      const awal = kotak.value.trim();
      kotak.value = awal ? `${awal} ${teks}` : teks;
      kotak.dispatchEvent(new Event("input"));
      tampilkanStatus("");
    } catch (e) {
      tampilkanStatus("Suara belum bisa diubah menjadi teks. Coba lagi atau ketik pesannya.");
    } finally {
      aturTombol("diam");
      kotak.focus();
    }
  }

  tombol.addEventListener("click", () => {
    if (perekam) {
      henti();
      return;
    }
    if (kotak.disabled || tombol.disabled) return;
    mulai();
  });
})();
