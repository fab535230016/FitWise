"""Modul retrieval: embed query, cari dokumen relevan di ChromaDB, rekonstruksi dokumen penuh."""

from __future__ import annotations
import re
from dataclasses import dataclass, field

from src.config import config


@dataclass
class RetrievedChunk:
    text: str
    source: str
    distance: float
    metadata: dict


@dataclass
class RetrievedDocument:
    source: str
    full_text: str
    best_distance: float | None
    num_chunks: int
    num_hit_chunks: int
    is_core: bool
    hit_chunks: list[str] = field(default_factory=list)
    jalur: str = ""


@dataclass
class InfoJalur:
    cedera_tanpa_dokumen: list[str] = field(default_factory=list)
    dokumen_tanpa_jalur: list[str] = field(default_factory=list)


class Retriever:

    def __init__(self, embedding_model=None):
        import chromadb

        self._model = embedding_model
        self._client = chromadb.PersistentClient(path=config.CHROMA_DB_PATH)
        self._collection = self._client.get_or_create_collection(name=config.COLLECTION_NAME)
        self._cache_vektor: dict[str, list[tuple[str, list[float]]]] = {}

    def retrieve_full_documents(
        self,
        query: str,
        top_k_chunks: int | None = None,
        max_conditional_documents: int | None = None,
    ) -> list[RetrievedDocument]:
        top_k_chunks = top_k_chunks or config.TOP_K_CHUNKS_FOR_RANKING
        max_conditional_documents = (
            max_conditional_documents or config.MAX_CONDITIONAL_DOCUMENTS
        )

        all_sources = self.list_all_sources()
        core_sources = [s for s in all_sources if _cocok(s, config.CORE_DOCUMENT_KEYWORDS)]

        chunk_hits = self.retrieve(query, top_k=top_k_chunks)

        best_distance_per_source: dict[str, float] = {}
        for c in chunk_hits:
            if c.source in core_sources:
                continue
            if c.source not in best_distance_per_source:
                best_distance_per_source[c.source] = c.distance

        ranked_sources = sorted(best_distance_per_source.items(), key=lambda kv: kv[1])
        top_conditional_sources = ranked_sources[:max_conditional_documents]

        final_sources = [(s, None) for s in core_sources] + [
            (s, d) for s, d in top_conditional_sources
        ]

        results = []
        for source, best_distance in final_sources:
            chunks = self._document_chunks(source)
            hits = [c for c in chunk_hits if c.source == source]
            hits.sort(key=lambda c: c.distance)
            results.append(
                RetrievedDocument(
                    source=source,
                    full_text="\n\n".join(chunks),
                    best_distance=best_distance,
                    num_chunks=len(chunks),
                    num_hit_chunks=len(hits),
                    is_core=source in core_sources,
                    hit_chunks=[c.text for c in hits],
                )
            )
        return results

    def retrieve_three_lanes(
        self,
        profile: dict,
        general_query: str,
    ) -> tuple[list[RetrievedDocument], InfoJalur]:
        """Retrieval tiga jalur: prinsip, gerakan, dan cedera."""
        info = InfoJalur()
        all_sources = self.list_all_sources()

        kata_prinsip = config.CORE_DOCUMENT_KEYWORDS + config.PRINCIPLE_DOCUMENT_KEYWORDS
        prinsip_wajib = [s for s in all_sources if _cocok(s, kata_prinsip)]
        dokumen_kelamin = [
            s for s in all_sources
            if _cocok(s, config.SEX_DOCUMENT_KEYWORDS) and s not in prinsip_wajib
        ]
        prinsip_profil = dokumen_kelamin if profile.get("jenis_kelamin") else []
        gerakan = [
            s for s in all_sources
            if _cocok(s, config.MOVEMENT_DOCUMENT_KEYWORDS) and s not in prinsip_wajib
        ]
        kata_cedera = tuple(k for _, _, kunci in config.INJURY_BODY_PARTS for k in kunci)
        kandidat_cedera = [s for s in all_sources if _cocok(s, kata_cedera)]

        terpetakan = set(prinsip_wajib) | set(dokumen_kelamin) | set(gerakan) | set(kandidat_cedera)
        info.dokumen_tanpa_jalur = [s for s in all_sources if s not in terpetakan]

        sumber_tetap = prinsip_wajib + prinsip_profil + gerakan
        hits_umum = (
            self.retrieve(general_query, top_k=config.TOP_K_CHUNKS_FOR_RANKING, sources=sumber_tetap)
            if sumber_tetap and general_query
            else []
        )

        hasil = [self._build_document(s, hits_umum, None, True, "prinsip") for s in prinsip_wajib]
        hasil += [self._build_document(s, hits_umum, None, False, "prinsip") for s in prinsip_profil]
        hasil += [self._build_document(s, hits_umum, None, True, "gerakan") for s in gerakan]
        terpilih = {d.source for d in hasil}

        for cedera in profile.get("riwayat_cedera") or []:
            tercakup = False
            for kunci in bagian_tubuh_cedera(cedera):
                kandidat = [s for s in kandidat_cedera if _cocok(s, kunci)]
                if not kandidat:
                    continue
                hits = self.retrieve(
                    f"cedera {cedera}",
                    top_k=config.TOP_K_CHUNKS_FOR_RANKING,
                    sources=kandidat,
                )
                peringkat = _peringkat_dokumen(hits)
                if config.INJURY_MAX_DISTANCE is not None:
                    peringkat = [(s, d) for s, d in peringkat if d <= config.INJURY_MAX_DISTANCE]
                if not peringkat:
                    continue
                tercakup = True
                for source, jarak in peringkat[: config.INJURY_DOCUMENTS_PER_INJURY]:
                    if source in terpilih:
                        continue
                    hasil.append(self._build_document(source, hits, jarak, False, "cedera"))
                    terpilih.add(source)
            if not tercakup:
                info.cedera_tanpa_dokumen.append(cedera)

        return hasil, info

    def _build_document(
        self,
        source: str,
        hits: list[RetrievedChunk],
        best_distance: float | None,
        is_core: bool,
        jalur: str,
    ) -> RetrievedDocument:
        chunks = self._document_chunks(source)
        cocok = sorted((c for c in hits if c.source == source), key=lambda c: c.distance)
        return RetrievedDocument(
            source=source,
            full_text="\n\n".join(chunks),
            best_distance=best_distance,
            num_chunks=len(chunks),
            num_hit_chunks=len(cocok),
            is_core=is_core,
            hit_chunks=[c.text for c in cocok],
            jalur=jalur,
        )

    def list_all_sources(self) -> list[str]:
        result = self._collection.get(include=["metadatas"])
        return sorted({m.get("source", "unknown") for m in result["metadatas"]})

    def _is_core_document(self, source: str) -> bool:
        kata = config.CORE_DOCUMENT_KEYWORDS
        if config.RETRIEVAL_MODE == "tiga_jalur":
            kata = kata + config.PRINCIPLE_DOCUMENT_KEYWORDS + config.MOVEMENT_DOCUMENT_KEYWORDS
        return _cocok(source, kata)

    def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        sources: list[str] | None = None,
    ) -> list[RetrievedChunk]:
        top_k = top_k or config.TOP_K
        query_embedding = self._embed_query(query)

        argumen = {"query_embeddings": [query_embedding], "n_results": top_k}
        if sources:
            argumen["where"] = {"source": {"$in": list(sources)}}
        results = self._collection.query(**argumen)

        retrieved = []
        docs = results["documents"][0]
        metadatas = results["metadatas"][0]
        distances = results["distances"][0]

        for text, meta, dist in zip(docs, metadatas, distances):
            retrieved.append(
                RetrievedChunk(
                    text=text,
                    source=meta.get("source", "unknown"),
                    distance=dist,
                    metadata=meta,
                )
            )
        return retrieved

    def _embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self._ensure_model_loaded()
        output = self._model.encode(
            texts,
            return_dense=True,
            return_sparse=False,
            return_colbert_vecs=False,
        )
        return [v.tolist() for v in output["dense_vecs"]]

    def _ensure_model_loaded(self):
        if self._model is None:
            from FlagEmbedding import BGEM3FlagModel
            self._model = BGEM3FlagModel(
                config.EMBEDDING_MODEL,
                use_fp16=config.EMBEDDING_USE_FP16,
                device=config.EMBEDDING_DEVICE,
            )

    def _document_chunks(self, source: str) -> list[str]:
        result = self._collection.get(
            where={"source": source},
            include=["documents", "metadatas"],
        )
        pairs = list(zip(result["documents"], result["metadatas"]))
        pairs.sort(key=lambda p: p[1].get("chunk_index", 0))
        return [text for text, _ in pairs]

    def get_full_document(self, source: str) -> str:
        return "\n\n".join(self._document_chunks(source))

    def chunk_vectors(self, source: str) -> list[tuple[str, list[float]]]:
        """Teks dan vektor setiap chunk satu dokumen, urut sesuai chunk_index, diambil dari ChromaDB."""
        if source not in self._cache_vektor:
            result = self._collection.get(
                where={"source": source},
                include=["documents", "metadatas", "embeddings"],
            )
            baris = sorted(
                zip(result["documents"], result["metadatas"], result["embeddings"]),
                key=lambda r: r[1].get("chunk_index", 0),
            )
            self._cache_vektor[source] = [(t, [float(x) for x in e]) for t, _, e in baris]
        return self._cache_vektor[source]

    def describe_documents(self) -> list[dict]:
        """Ringkas isi basis pengetahuan untuk ditampilkan di antarmuka."""
        hasil = []
        for source in sorted(self.list_all_sources()):
            potongan = self._document_chunks(source)
            hasil.append({
                "source": source,
                "is_core": self._is_core_document(source),
                "num_chunks": len(potongan),
                "characters": sum(len(t) for t in potongan),
            })
        hasil.sort(key=lambda d: (not d["is_core"], -d["num_chunks"]))
        return hasil

    def collection_count(self) -> int:
        return self._collection.count()


def bagian_tubuh_cedera(cedera: str) -> list[tuple[str, ...]]:
    teks = cedera.lower()
    cocok = [
        (nama, kunci)
        for nama, pola, kunci in config.INJURY_BODY_PARTS
        if any(re.search(p, teks) for p in pola)
    ]
    nama_cocok = {nama for nama, _ in cocok}
    tergantikan = {
        umum
        for spesifik, daftar in config.INJURY_LEBIH_SPESIFIK.items()
        if spesifik in nama_cocok
        for umum in daftar
    }
    return [kunci for nama, kunci in cocok if nama not in tergantikan]


def _cocok(source: str, keywords: tuple[str, ...]) -> bool:
    source_lower = source.lower()
    return any(kw.lower() in source_lower for kw in keywords)


def _peringkat_dokumen(hits: list[RetrievedChunk]) -> list[tuple[str, float]]:
    terbaik: dict[str, float] = {}
    for c in hits:
        if c.source not in terbaik or c.distance < terbaik[c.source]:
            terbaik[c.source] = c.distance
    return sorted(terbaik.items(), key=lambda kv: kv[1])


def format_full_documents_for_prompt(documents: list[RetrievedDocument]) -> str:
    parts = []
    for i, d in enumerate(documents, start=1):
        parts.append(f"[Sumber {i}: {d.source} -- dokumen lengkap]\n{d.full_text}")
    return "\n\n---\n\n".join(parts)


def format_context_for_prompt(chunks: list[RetrievedChunk]) -> str:
    parts = []
    for i, c in enumerate(chunks, start=1):
        parts.append(f"[Sumber {i}: {c.source}]\n{c.text}")
    return "\n\n---\n\n".join(parts)


def collect_evaluation_contexts(
    documents: list[RetrievedDocument],
    mode: str | None = None,
    chunks_per_document: int | None = None,
) -> list[str]:
    """Susun konteks untuk penilai RAGAs sesuai EVAL_CONTEXT_MODE."""
    mode = mode or config.EVAL_CONTEXT_MODE
    n = chunks_per_document or config.EVAL_CHUNKS_PER_DOCUMENT

    if mode == "full_document":
        return [d.full_text for d in documents]

    if mode != "retrieved_chunks":
        raise ValueError(f"Mode konteks evaluasi tidak dikenal: {mode}")

    contexts: list[str] = []
    for d in documents:
        potongan = d.hit_chunks[:n]
        if not potongan:
            potongan = d.full_text.split("\n\n")[:n]
        for teks in potongan:
            if teks.strip():
                contexts.append(f"[{d.source}]\n{teks.strip()}")
    return contexts
