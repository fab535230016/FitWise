# Peta Kode FitWise

Daftar letak setiap function, class, konstanta, dan bagian CSS beserta nomor barisnya. Urutan di dalam setiap file mengikuti alur program dari atas ke bawah: konstanta, function utama, lalu function pembantu yang dipanggilnya.

## Alur program dan file yang terlibat

| Tahap | File | Function utama |
|---|---|---|
| Ingest (offline) | `src/ingest.py`, `src/chunking.py` | `ingest`, `chunk_text` |
| Server menyala | `web/app.py` | `lifespan`, `warm_up` |
| Pesan masuk | `web/app.py`, `web/session.py` | `chat`, `SessionStore.get_or_create` |
| Pilih jalur | `src/pipeline.py` | `TrainingPlanPipeline.run` |
| Dialogue Analyzer | `src/generator.py`, `src/dialogue_state.py` | `analyze_dialogue`, `merge_profile` |
| Retrieval | `src/retriever.py` | `Retriever.retrieve_full_documents` |
| Plan Generator | `src/generator.py` | `generate_plan`, `build_plan_prompt` |
| Compliance Checker | `src/generator.py`, `src/pipeline.py` | `check_compliance`, `regenerate_plan_with_feedback` |
| Penanda sumber | `src/citations.py` | `build_citation_map`, `count_sentences_with_marker` |
| Verifikasi penanda | `src/verifikasi.py` | `verifikasi_penanda` |
| Ilustrasi gerakan | `src/exercise_media.py` | `kumpulkan_media` |
| Tampil di layar | `web/static/app.js` | listener `submit`, `renderMarkers`, `addVerifikasi` |

## `src/config.py`

| Baris | Nama | Jenis | Keterangan |
|---:|---|---|---|
| 13 | `BASE_DIR` | konstanta | Folder utama proyek |
| 15 | `VALID_ARMS` | konstanta | Daftar arm evaluasi yang dikenal |
| 16 | `VALID_CONTEXT_MODES` | konstanta | Mode konteks evaluasi |
| 18 | `ARM_DESIGN` | konstanta | Tabel arm: (pakai konteks?, pakai instruksi grounding?) |
| 27 | `Config` | class | Semua angka pengaturan (model, chunk, retrieval, temperature, retry) |
| 83 | `Config.MAX_DOCUMENTS` | method | Alias MAX_CONDITIONAL_DOCUMENTS |
| 87 | `config` | konstanta | Object pengaturan yang di-import semua modul |
| 90 | `validate_config` | function | Kumpulkan peringatan konfigurasi tanpa menghentikan program. |

## `src/ingest.py`

| Baris | Nama | Jenis | Keterangan |
|---:|---|---|---|
| 16 | `_REF_NUMBERED` | konstanta |  |
| 19 | `_REF_BRACKET` | konstanta |  |
| 22 | `_REF_JOURNAL` | konstanta |  |
| 25 | `_REF_MARKER` | konstanta |  |
| 28 | `_YEAR` | konstanta |  |
| 31 | `ingest` | function | Jalankan seluruh ingest: chunk, embed, simpan ke ChromaDB |
| 62 | `build_chunks_from_directory` | function | Chunk semua dokumen dan buang chunk daftar pustaka |
| 97 | `load_documents_from_dir` | function | Baca file .pdf/.txt dan beri peringatan PDF hasil scan |
| 117 | `extract_text_from_pdf` | function | Ekstrak teks PDF dengan pypdf |
| 122 | `path_page_count` | function | Hitung jumlah halaman PDF |
| 129 | `looks_like_reference_block` | function | Tebak apakah sebuah chunk berisi daftar pustaka atau boilerplate jurnal. |
| 142 | `load_embedding_model` | function | Muat BGE-M3 untuk ingest |
| 153 | `embed_texts` | function | Ubah teks jadi vektor dense 1024 |

## `src/chunking.py`

| Baris | Nama | Jenis | Keterangan |
|---:|---|---|---|
| 9 | `Chunk` | class | Data satu chunk (teks, nomor, sumber, metadata) |
| 16 | `chunk_file` | function | Baca file lalu panggil chunk_text |
| 28 | `chunk_text` | function | Algoritma chunking 800 karakter dengan overlap 150 |
| 87 | `_split_into_paragraphs` | function | Pecah teks di baris kosong |
| 92 | `_split_into_sentences` | function | Pecah teks per kalimat |
| 98 | `_hard_split` | function | Pecah paksa teks yang masih melebihi limit setelah dipecah per kalimat. |

## `src/retriever.py`

| Baris | Nama | Jenis | Keterangan |
|---:|---|---|---|
| 10 | `RetrievedChunk` | class | Data chunk hasil pencarian (teks, sumber, jarak) |
| 18 | `RetrievedDocument` | class | Data dokumen utuh hasil retrieval |
| 28 | `Retriever` | class | Class retrieval berbasis ChromaDB + BGE-M3 |
| 30 | `Retriever.__init__` | method | Buka ChromaDB dan siapkan cache vektor |
| 38 | `Retriever.retrieve_full_documents` | method | Retrieval dua jalur: dokumen inti + maksimal 4 dokumen tambahan dari 10 chunk terdekat |
| 86 | `Retriever.list_all_sources` | method | Daftar semua nama file di collection |
| 90 | `Retriever._is_core_document` | method | Cek apakah dokumen termasuk dokumen inti |
| 94 | `Retriever.retrieve` | method | Cari N chunk terdekat dengan collection.query |
| 119 | `Retriever._embed_query` | method | Ubah query jadi vektor |
| 122 | `Retriever.embed_texts` | method | Ubah daftar teks jadi vektor BGE-M3 |
| 132 | `Retriever._ensure_model_loaded` | method | Lazy loading BGE-M3 |
| 141 | `Retriever._document_chunks` | method | Ambil semua chunk satu dokumen, urut chunk_index |
| 150 | `Retriever.get_full_document` | method | Sambung semua chunk jadi dokumen utuh |
| 153 | `Retriever.chunk_vectors` | method | Teks dan vektor setiap chunk satu dokumen, urut sesuai chunk_index, diambil dari ChromaDB. |
| 167 | `Retriever.describe_documents` | method | Ringkas isi basis pengetahuan untuk ditampilkan di antarmuka. |
| 181 | `Retriever.collection_count` | method | Jumlah chunk di ChromaDB |
| 185 | `format_full_documents_for_prompt` | function | Susun teks konteks [Sumber 1], [Sumber 2], ... |
| 192 | `format_context_for_prompt` | function | Versi konteks per chunk (tidak dipakai pipeline utama) |
| 199 | `collect_evaluation_contexts` | function | Susun konteks untuk penilai RAGAs sesuai EVAL_CONTEXT_MODE. |

## `src/dialogue_state.py`

| Baris | Nama | Jenis | Keterangan |
|---:|---|---|---|
| 6 | `INITIAL_PROFILE` | konstanta | Bentuk profil kosong (7 slot + catatan) |
| 18 | `REQUIRED_FIELDS` | konstanta | 5 slot wajib |
| 27 | `OPTIONAL_FIELDS` | konstanta | 2 slot opsional |
| 33 | `DISPLAY_FIELDS` | konstanta | Urutan slot di panel profil |
| 36 | `FIELD_LABELS` | konstanta | Label slot untuk tampilan |
| 47 | `BELUM_DIISI` | konstanta | Teks slot wajib kosong |
| 50 | `TIDAK_DISEBUTKAN` | konstanta | Teks slot opsional kosong |
| 53 | `FIELD_QUESTIONS` | konstanta | Pertanyaan untuk setiap slot wajib |
| 74 | `PRIA` | konstanta | Variasi penulisan pria |
| 78 | `WANITA` | konstanta | Variasi penulisan wanita |
| 81 | `AFFIRMATIVE_WORDS` | konstanta | Kata jawaban setuju |
| 88 | `NEGATIVE_WORDS` | konstanta | Kata jawaban menolak |
| 94 | `merge_profile` | function | Gabungkan hasil ekstraksi ke profil dengan aturan penyaringan |
| 129 | `_angka_wajar` | function | Terima angka hanya bila masuk di rentang yang masuk akal. |
| 143 | `_normalkan_jenis_kelamin` | function | Samakan ragam penulisan jenis kelamin menjadi dua nilai baku. |
| 155 | `get_missing_fields` | function | Slot wajib yang masih kosong |
| 167 | `build_clarifying_question` | function | Susun pertanyaan untuk slot yang kurang |
| 179 | `_summarize_known` | function | Ringkasan 'Oke, catat ya ...' |
| 202 | `build_confirmation_question` | function | Tampilkan ringkasan profil dan minta pengguna memastikannya. |
| 213 | `build_profile_summary` | function | Susun ringkasan profil sebagai daftar berlabel. |
| 226 | `format_field` | function | Ubah satu nilai profil menjadi teks yang enak dibaca pengguna. |
| 248 | `is_affirmative` | function | True untuk pembenaran singkat seperti 'ya' atau 'sudah benar'. |
| 258 | `is_negative` | function | True untuk penolakan singkat seperti 'belum' atau 'ada yang salah'. |
| 266 | `_words` | function | Pecah pesan jadi kata tanpa tanda baca |

## `src/generator.py`

| Baris | Nama | Jenis | Keterangan |
|---:|---|---|---|
| 11 | `TRANSIENT_MARKERS` | konstanta | Ciri error sementara (boleh retry) |
| 19 | `PERMANENT_MARKERS` | konstanta | Ciri error permanen (langsung berhenti) |
| 25 | `DIALOGUE_ANALYZER_PROMPT` | konstanta | Prompt template Dialogue Analyzer |
| 77 | `analyze_dialogue` | function | Ekstrak slot profil dari satu pesan pengguna. |
| 95 | `PROMPT_HEADER` | konstanta | Blok 1 prompt rencana: peran + profil |
| 103 | `CONTEXT_BLOCK` | konstanta | Blok 2: konteks ilmiah |
| 109 | `ATURAN_GROUNDED` | konstanta | 13 aturan grounding dan penanda [Sn], dipakai prompt rencana dan prompt revisi |
| 173 | `TASK_GROUNDED` | konstanta | Blok 3: judul tugas + ATURAN_GROUNDED |
| 179 | `TASK_PLAIN` | konstanta | Blok 3 untuk arm tanpa grounding |
| 186 | `STYLE_RULES` | konstanta | Blok 4: aturan gaya chat |
| 209 | `generate_plan` | function | Jalur RAG utama yang dipakai pipeline produksi. |
| 214 | `generate_plan_baseline_non_rag` | function | Lengan pembanding tanpa retrieval. |
| 219 | `generate_plan_for_arm` | function | Hasilkan rencana latihan untuk satu lengan evaluasi. |
| 243 | `build_plan_prompt` | function | Susun prompt plan generator untuk satu lengan evaluasi. |
| 268 | `COMPLIANCE_CHECK_PROMPT` | konstanta | Prompt template Compliance Checker |
| 287 | `_TIDAK_PATUH` | konstanta | Teks yang berarti tidak patuh |
| 290 | `_PATUH` | konstanta | Teks yang berarti patuh |
| 293 | `check_compliance` | function | Periksa rencana terhadap constraint riwayat cedera pengguna. |
| 307 | `_normalkan_patuh` | function | Ubah nilai "patuh" dari model menjadi boolean agar teks "false" tidak lolos. |
| 322 | `REVISION_PROMPT` | konstanta | Prompt template penyusunan ulang, memuat ATURAN_GROUNDED lengkap |
| 347 | `regenerate_plan_with_feedback` | function | Susun ulang rencana yang melanggar batasan, dengan pelanggaran sebagai umpan balik. |
| 367 | `FOLLOWUP_PROMPT` | konstanta | Prompt template pertanyaan lanjutan |
| 399 | `answer_followup` | function | Jawab pertanyaan lanjutan memakai konteks yang sama, tanpa retrieval ulang. |
| 419 | `_generate_text` | function | Panggil Gemini, keluaran teks |
| 433 | `_generate_json` | function | Panggil Gemini, keluaran JSON |
| 448 | `_get_client` | function | Buat klien google-genai dengan API key |
| 459 | `_generation_config` | function | Atur temperature, seed, JSON mode |
| 470 | `_call_with_retry` | function | Jalankan call(model) dengan percobaan ulang dan model cadangan. |
| 514 | `is_transient_error` | function | True jika galat berpeluang hilang dengan mencoba ulang. |
| 522 | `_backoff_delay` | function | Jeda yang menggandakan diri, diberi acakan agar tidak serempak. |
| 528 | `_extract_text` | function | Ambil teks respons, atau lempar galat yang menyebutkan finish_reason. |
| 551 | `_parse_json_response` | function | Uraikan JSON, dengan satu upaya perbaikan otomatis bila sintaksnya rusak. |

## `src/citations.py`

| Baris | Nama | Jenis | Keterangan |
|---:|---|---|---|
| 7 | `MARKER_PATTERN` | konstanta | Regex penanda [S1] dan [S1, S3] |
| 10 | `count_sentences_with_marker` | function | Hitung kalimat bertanda sumber sah dibanding seluruh kalimat isi. |
| 36 | `build_citation_map` | function | Petakan setiap penanda yang dipakai ke nama berkas sumbernya. |
| 50 | `used_marker_numbers` | function | Nomor sumber yang muncul pada teks, urut dan tanpa pengulangan. |
| 57 | `marker_numbers` | function | Nomor sumber pada satu penanda, termasuk penanda gabungan seperti [S1, S3]. |
| 62 | `strip_source_markers` | function | Buang penanda sumber agar teks dapat dinilai setara dengan lengan lain. |

## `src/verifikasi.py`

| Baris | Nama | Jenis | Keterangan |
|---:|---|---|---|
| 12 | `PANJANG_KALIMAT_MINIMUM` | konstanta | Kalimat <= 25 karakter diabaikan |
| 15 | `PANJANG_CUPLIKAN` | konstanta | Panjang cuplikan chunk bukti |
| 18 | `verifikasi_penanda` | function | Untuk setiap penanda, cari chunk paling mirip pada dokumen yang dirujuk dan bandingkan dengan dokumen lain. |
| 61 | `kalimat_bertanda` | function | Ambil kalimat yang memuat penanda beserta nomor sumbernya, dengan penanda dibuang dari teks. |
| 74 | `_matriks_dokumen` | function | Ambil vektor semua chunk tiap dokumen dari ChromaDB |
| 84 | `_normalkan` | function | Normalkan vektor (panjang 1) |
| 90 | `_skor_terbaik` | function | Cosine similarity tertinggi dan indeks chunk-nya |
| 98 | `ringkas_verifikasi` | function | Ringkasan untuk antarmuka dan evaluasi: jumlah penanda, rata-rata kemiripan, dan jumlah yang paling mirip. |

## `src/exercise_media.py`

| Baris | Nama | Jenis | Keterangan |
|---:|---|---|---|
| 32 | `_PEMISAH` | konstanta | Regex tanda hubung/garis miring |
| 35 | `_SPASI` | konstanta | Regex spasi ganda |
| 38 | `_VARIAN_RAPAT` | konstanta | pushup -> push up, dst. |
| 42 | `ExerciseMedia` | class | Satu gerakan yang terdeteksi pada teks rencana. |
| 58 | `ExerciseMedia.to_dict` | method | Ubah ke dict untuk JSON |
| 75 | `kumpulkan_media` | function | Ambil ilustrasi dan tata cara untuk gerakan yang disebut pada teks. |
| 118 | `deteksi_gerakan` | function | Kembalikan pasangan (id gerakan, alias yang tertulis) sesuai urutan muncul. |
| 137 | `_pola_alias` | function | Susun satu ekspresi reguler gabungan dari seluruh alias katalog. |
| 159 | `normalisasi` | function | Samakan bentuk penulisan sebelum pencocokan alias. |
| 172 | `muat_katalog` | function | Baca katalog gerakan sekali, lalu simpan di memori. |
| 181 | `_url_gambar` | function | Pakai berkas lokal bila tersedia, jatuh ke sumber daring bila belum diunduh. |
| 189 | `ringkasan_katalog` | function | Ringkasan isi katalog untuk kebutuhan antarmuka dan lampiran skripsi. |
| 206 | `bersihkan_cache` | function | Kosongkan cache katalog, dipakai pengujian dan pemuatan ulang katalog. |

## `src/pipeline.py`

| Baris | Nama | Jenis | Keterangan |
|---:|---|---|---|
| 36 | `PipelineResult` | class | Wadah seluruh keluaran satu turn |
| 54 | `TrainingPlanPipeline` | class | Alur utama sistem, dengan seluruh ketergantungan Gemini disuntikkan lewat konstruktor agar dapat diuji secara luring. |
| 57 | `TrainingPlanPipeline.__init__` | method | Terima Retriever + 7 function (dependency injection) |
| 84 | `TrainingPlanPipeline.reset` | method | Kosongkan profil dan state |
| 92 | `TrainingPlanPipeline.run` | method | Pilih jalur balasan untuk satu pesan (6 status) |
| 202 | `TrainingPlanPipeline._tolak_bila_di_luar_cakupan` | method | Tolak usia di bawah 18 |
| 221 | `TrainingPlanPipeline._build_plan` | method | Query -> retrieval -> rencana -> kepatuhan -> penanda -> gerakan -> verifikasi |
| 300 | `TrainingPlanPipeline._build_retrieval_query` | method | Susun query dari profil |
| 313 | `TrainingPlanPipeline._verifikasi_penanda` | method | Jalankan verifikasi penanda tanpa menggagalkan rencana |

## `web/app.py`

| Baris | Nama | Jenis | Keterangan |
|---:|---|---|---|
| 28 | `STATIC_DIR` | konstanta | Folder web/static |
| 31 | `KATEGORI_DOKUMEN` | konstanta | Label kategori dokumen untuk bagian Sumber |
| 44 | `state` | konstanta | Status server: store sesi, retriever, siap/error |
| 53 | `ChatRequest` | class | Validasi /api/chat (pesan 1-2.000 karakter) |
| 58 | `ResetRequest` | class | Validasi /api/reset |
| 62 | `FeedbackRequest` | class | Validasi /api/feedback |
| 73 | `lifespan` | function | Persiapan saat server menyala |
| 100 | `warm_up` | function | Muat model embedding dan hitung isi basis pengetahuan satu kali di awal. |
| 111 | `default_pipeline_factory` | function | Buat pipeline baru yang berbagi Retriever |
| 117 | `app` | konstanta | Object FastAPI |
| 121 | `index` | function | `GET '/'`  GET /: kirim index.html |
| 126 | `health` | function | `GET '/api/health'`  GET /api/health |
| 136 | `knowledge_base` | function | `GET '/api/knowledge-base'`  Ringkasan isi basis pengetahuan untuk bagian sumber pada halaman. |
| 152 | `kategori` | function | Cari label kategori dokumen |
| 161 | `katalog_gerakan` | function | `GET '/api/katalog-gerakan'`  Ringkasan katalog ilustrasi gerakan beserta rujukan lisensinya. |
| 167 | `chat` | function | `POST '/api/chat'`  POST /api/chat: jalankan pipeline di dalam lock sesi |
| 219 | `profile_rows` | function | Baris profil untuk panel antarmuka. |
| 236 | `retrieval_rows` | function | Rangkum dokumen terambil beserta potongan yang memicunya. |
| 257 | `reset` | function | `POST '/api/reset'`  POST /api/reset |
| 266 | `feedback` | function | `POST '/api/feedback'`  POST /api/feedback |
| 283 | `feedback_summary` | function | `GET '/api/feedback/summary'`  GET /api/feedback/summary |
| 290 | `ulasan` | function | `GET '/api/ulasan'`  GET /api/ulasan |

## `web/session.py`

| Baris | Nama | Jenis | Keterangan |
|---:|---|---|---|
| 11 | `SESSION_TTL_SECONDS` | konstanta | Masa hidup sesi: 30 menit |
| 14 | `MAX_SESSIONS` | konstanta | Maksimal 200 sesi |
| 18 | `Session` | class | Data satu sesi (pipeline, waktu, lock) |
| 26 | `SessionStore` | class | Simpan satu pipeline per sesi, lengkap dengan pembersihan sesi lama. |
| 29 | `SessionStore.__init__` | method | Siapkan dictionary sesi |
| 41 | `SessionStore.get_or_create` | method | Ambil sesi lama atau buat baru |
| 62 | `SessionStore._purge_expired` | method | Hapus sesi tidak aktif > 30 menit |
| 70 | `SessionStore._enforce_capacity` | method | Hapus sesi terlama bila > 200 |
| 78 | `SessionStore.reset` | method | Kosongkan pipeline sesi |
| 84 | `SessionStore.count` | method | Jumlah sesi aktif |

## `web/feedback.py`

| Baris | Nama | Jenis | Keterangan |
|---:|---|---|---|
| 10 | `VALID_RATINGS` | konstanta | berguna / tidak_berguna |
| 13 | `MAX_REASON_LENGTH` | konstanta | Alasan maks 500 karakter |
| 16 | `PUBLIC_PROFILE_FIELDS` | konstanta | Kolom profil yang boleh tampil publik |
| 19 | `MAX_PUBLIC_CONTEXT_LENGTH` | konstanta | Batas panjang konteks publik |
| 22 | `FeedbackStore` | class | Simpan umpan balik sebagai JSON Lines agar mudah diolah ulang. |
| 25 | `FeedbackStore.__init__` | method | Siapkan path file dan lock |
| 29 | `FeedbackStore.record` | method | Tulis satu baris JSON ke feedback.jsonl |
| 62 | `FeedbackStore.summary` | method | Total dan proporsi berguna |
| 73 | `FeedbackStore.public_reviews` | method | Ulasan yang boleh tampil di antarmuka, terbaru lebih dahulu. |
| 91 | `FeedbackStore._public_view` | method | Potong ulasan jadi data aman ditampilkan |
| 105 | `FeedbackStore.read_all` | method | Baca semua baris feedback.jsonl |

## `main.py`

| Baris | Nama | Jenis | Keterangan |
|---:|---|---|---|
| 14 | `HELP_TEXT` | konstanta | Daftar perintah CLI |
| 23 | `print_profile` | function | Cetak profil di terminal |
| 31 | `main` | function | Loop percakapan di terminal |

## `web/static/app.js`

Susunan: konstanta dan elemen DOM di atas, lalu function urut sesuai bagian halaman, lalu event listener dan inisialisasi di bawah.

| Baris | Function | Keterangan |
|---:|---|---|
| 70 | `escapeHtml` | Ubah teks jadi aman untuk HTML |
| 76 | `formatAngka` | Ganti titik desimal jadi koma |
| 80 | `animasiAngka` | Animasi angka statistik naik |
| 101 | `sembunyikanSasaran` | Siapkan elemen untuk animasi muncul |
| 117 | `siapkanMuncul` | Munculkan bagian saat discroll |
| 141 | `siapkanMunculSekali` | Jalankan siapkanMuncul satu kali |
| 147 | `renderProfile` | Gambar panel Profil Tercatat dan bilah kemajuan |
| 165 | `addTurn` | Tambah bubble chat |
| 176 | `addTyping` | Animasi tiga titik saat menunggu |
| 186 | `setBusy` | Kunci/buka kolom input |
| 193 | `post` | fetch POST dengan batas waktu 3 menit |
| 210 | `checkHealth` | Cek /api/health, ulang tiap 2,5 detik |
| 227 | `renderMarkers` | Ubah [S1] jadi tombol (setelah escape) |
| 234 | `renderSatuPenanda` | Gambar satu tombol penanda |
| 247 | `sorotSumber` | Buka panel dokumen dan sorot dokumen yang diklik |
| 267 | `addMeta` | Keterangan x/y kalimat bersumber, revisi, jumlah dokumen |
| 287 | `addCopy` | Tombol Salin rencana |
| 305 | `addGerakan` | Bagian Panduan gerakan (3 kartu pertama + tombol lainnya) |
| 377 | `kartuGerakan` | Satu kartu gerakan |
| 437 | `tagGerakan` | Label kecil di kartu gerakan |
| 444 | `bangunGambar` | Foto posisi awal/akhir |
| 481 | `kendaliPeraga` | Putar/jeda pergantian foto |
| 523 | `addTrace` | Panel Lihat dokumen yang diambil |
| 551 | `addVerifikasi` | Panel Cek bukti penanda sumber (kemiripan vektor) |
| 592 | `addFeedback` | Formulir umpan balik |
| 657 | `perluTanyaIzin` | Tanya izin tampil bila alasan diisi tanpa centang |
| 684 | `addChips` | 5 saran pertanyaan lanjutan |
| 706 | `siapkanCetak` | Siapkan salinan chat untuk dicetak |
| 734 | `selesaiCetak` | Bersihkan setelah cetak |
| 740 | `muatBasisPengetahuan` | Isi statistik dan bagian Sumber |
| 777 | `muatUlasan` | Ambil ulasan per halaman |
| 817 | `kartuUlasan` | Satu kartu ulasan |
| 1058 | listener `submit` | Kirim pesan ke /api/chat lalu gambar balasan |
| 1140 | listener tombol reset | Panggil /api/reset dan kosongkan chat |
| 1149 | listener tombol Cetak PDF | Panggil siapkanCetak lalu window.print |

## `web/static/app.css`

CSS terdiri atas dua lapis. Lapis 1 adalah gaya dasar, lapis 2 adalah desain FitWise yang menimpa lapis 1. Di dalam setiap lapis, aturan diurutkan sesuai bagian halaman dari atas ke bawah.

| Lapis | Bagian | Baris |
|---|---|---|
| 1 | Dasar: variabel warna, reset, body | 1–34 |
| 1 | Navigasi: logo, menu, tombol tema | 35–69 |
| 1 | Beranda dan statistik | 70–116 |
| 1 | Chat: bubble, penanda, profil, panel dokumen, bukti penanda, gerakan, umpan balik | 117–411 |
| 1 | Cara Kerja | 412–441 |
| 1 | Sumber | 442–472 |
| 1 | Tanya Jawab | 473–491 |
| 1 | Footer | 492–500 |
| 2 | Dasar: variabel warna, reset, body | 501–581 |
| 2 | Layar pemuatan | 582–638 |
| 2 | Navigasi: logo, menu, tombol tema | 639–767 |
| 2 | Beranda dan statistik | 768–834 |
| 2 | Chat: bubble, penanda, profil, panel dokumen, bukti penanda, gerakan, umpan balik | 835–924 |
| 2 | Beranda dan statistik | 925–929 |
| 2 | Chat: bubble, penanda, profil, panel dokumen, bukti penanda, gerakan, umpan balik | 930–1043 |
| 2 | Cara Kerja | 1044–1058 |
| 2 | Sumber | 1059–1061 |
| 2 | Ulasan Pengguna | 1062–1130 |
| 2 | Tanya Jawab | 1131–1154 |
| 2 | Cetak PDF | 1155–1170 |
| 2 | Aksesibilitas (fokus, reduced motion) | 1171–1177 |

## `web/static/index.html`

| Baris | Bagian halaman |
|---:|---|
| 30 | `<div id="pemuat" role="status" aria-label="Memuat FitWise">` |
| 38 | `<nav>` |
| 81 | `<section class="hero">` |
| 99 | `<section class="statistik">` |
| 106 | `<section id="chat">` |
| 148 | `<section id="cara">` |
| 195 | `<section id="sumber">` |
| 204 | `<section id="ulasan">` |
| 219 | `<section id="tanya">` |
| 280 | `<footer>` |
