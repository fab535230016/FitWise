const fs = require("fs");
const path = require("path");
let JSDOM;
try {
  ({ JSDOM } = require("jsdom"));
} catch (e) {
  console.error("Butuh jsdom. Jalankan dulu: npm install jsdom");
  process.exit(2);
}

const folder = path.join(__dirname, "..", "web", "static");
const kodeSuara = fs.readFileSync(path.join(folder, "suara.js"), "utf8");

let gagal = 0;
function cek(nama, syarat) {
  if (syarat) console.log("  ok   " + nama);
  else { console.log("  GAGAL " + nama); gagal++; }
}
function sama(a, b) { return JSON.stringify(a) === JSON.stringify(b); }

function muat(html, kode) {
  const dom = new JSDOM(`<!DOCTYPE html><html lang="id"><head><title>FitWise — Penyusun Rencana Latihan Beban Berbasis Literatur Ilmiah</title></head><body>${html}</body></html>`,
    { runScripts: "dangerously", pretendToBeVisual: true, url: "http://localhost/" });
  kode.forEach(isi => {
    const skrip = dom.window.document.createElement("script");
    skrip.textContent = isi;
    dom.window.document.body.appendChild(skrip);
  });
  return dom.window;
}

const tunggu = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  console.log("Pemotongan jadwal per hari");
  const w = muat("", [kodeSuara]);

  const pola1 = w.potongHari([
    "Untuk mencapai hipertrofi, latih tiap otot dua kali seminggu [S1].",
    "",
    "Hari 1, tubuh bagian atas:",
    "- Pola mendorong, misalnya bench press, 3 set [S1].",
    "- Pola menarik, misalnya barbell row, 3 set [S1, S4].",
    "",
    "Hari 3 dipakai untuk istirahat.",
    "",
    "Hari 6 dan Hari 7 dipakai untuk istirahat.",
    "",
    "Dalam setiap sesi, gunakan beban 30 sampai 100 persen [S1]."
  ].join("\n"));
  cek("label hari terbaca", sama(pola1.map(h => h.label), ["Hari 1", "Hari 3", "Hari 6 dan 7"]));
  cek("penanda sumber dan tanda butir dibuang",
      pola1[0].teks === "Hari 1, tubuh bagian atas. Pola mendorong, misalnya bench press, 3 set. Pola menarik, misalnya barbell row, 3 set.");
  cek("paragraf penutup tidak ikut dibacakan", !pola1.some(h => h.teks.includes("Dalam setiap sesi")));
  cek("hari istirahat dibacakan apa adanya", pola1[1].teks === "Hari 3 dipakai untuk istirahat.");

  const pola2 = w.potongHari("Hari 1: Tubuh bagian bawah\n- Squat 3 set [S2].\n\nHari 6 dan 7: Istirahat");
  cek("judul dengan titik dua", sama(pola2.map(h => h.label), ["Hari 1", "Hari 6 dan 7"]));
  cek("kalimat tanpa titik diberi titik", pola2[1].teks === "Hari 6 dan 7: Istirahat.");

  const pola3 = w.potongHari("Hari 4, 5, 6, dan 7, istirahat.");
  cek("deretan beberapa hari", pola3[0].label === "Hari 4, 5, 6 dan 7");

  const pola4 = w.potongHari("**Hari 2**\n\n- Bench press, 3 set\n- Row, 3 set\n\nCatatan penutup.");
  cek("judul tebal yang diikuti baris kosong tetap mengambil butirnya",
      pola4.length === 1 && pola4[0].teks === "Hari 2. Bench press, 3 set. Row, 3 set.");

  const pola5 = w.potongHari("Hari 1:\n- Squat\nLakukan pemanasan lebih dahulu.");
  cek("baris bukan butir menutup jadwal hari", pola5[0].teks === "Hari 1. Squat.");

  cek("teks tanpa jadwal tidak menghasilkan tombol", w.potongHari("Sudah benar? Kalau sudah, bilang ya.").length === 0);
  cek("kata Hari di tengah kalimat diabaikan", w.potongHari("Pada Hari 1 kamu melatih dada.").length === 0);
  cek("rentang hari", w.potongHari("Hari 1-3: tubuh bagian atas")[0].label === "Hari 1 sampai 3");

  console.log("Rekaman suara menjadi WAV");
  const wav = w.pcmKeWav(new Float32Array([0, 0.5, -0.5, 1, -1, 2]), 16000);
  const isiWav = new Uint8Array(await new Promise(r => {
    const pembaca = new w.FileReader();
    pembaca.onload = () => r(pembaca.result);
    pembaca.readAsArrayBuffer(wav);
  }));
  const bacaTeks = (a, b) => String.fromCharCode(...isiWav.slice(a, b));
  const tampilan = new DataView(isiWav.buffer);
  cek("berkas diawali penanda RIFF dan WAVE", bacaTeks(0, 4) === "RIFF" && bacaTeks(8, 12) === "WAVE");
  cek("format PCM 16 bit mono 16 kHz",
      tampilan.getUint16(20, true) === 1 && tampilan.getUint16(22, true) === 1
      && tampilan.getUint32(24, true) === 16000 && tampilan.getUint16(34, true) === 16);
  cek("ukuran data sesuai jumlah sampel", wav.size === 44 + 6 * 2 && tampilan.getUint32(40, true) === 12);
  cek("sampel di luar rentang dipotong", tampilan.getInt16(44 + 5 * 2, true) === 32767
      && tampilan.getInt16(44 + 4 * 2, true) === -32768);
  cek("jenis berkas audio/wav", wav.type === "audio/wav");

  console.log("Tombol dengarkan pada balasan");
  const w2 = muat(`<div id="log"></div>`, [kodeSuara]);
  const log = w2.document.getElementById("log");
  const giliran = w2.document.createElement("div");
  giliran.className = "turn bot";
  giliran.innerHTML = `<div class="who">FitWise</div><div class="bubble">Hari 1, tubuh bagian atas:
- Bench press, 3 set <button class="cite">S1</button>.

Hari 2 dipakai untuk istirahat.</div>`;
  log.appendChild(giliran);
  await tunggu(20);
  const tombol = [...giliran.querySelectorAll(".dengar-hari")].map(b => b.textContent.trim());
  cek("satu tombol per hari", sama(tombol, ["Hari 1", "Hari 2"]));
  cek("bilah diletakkan tepat setelah gelembung",
      giliran.querySelector(".bubble").nextElementSibling.classList.contains("dengar"));
  const sapaan = w2.document.createElement("div");
  sapaan.className = "turn bot";
  sapaan.innerHTML = `<div class="who">FitWise</div><div class="bubble">Halo! Kamu mau program latihan seperti apa?</div>`;
  log.appendChild(sapaan);
  await tunggu(20);
  cek("balasan tanpa jadwal tidak diberi tombol", !sapaan.querySelector(".dengar"));

  console.log(gagal === 0 ? "\nSemua lolos." : `\n${gagal} gagal.`);
  process.exit(gagal === 0 ? 0 : 1);
})();
