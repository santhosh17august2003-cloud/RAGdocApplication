import math
import re
from io import BytesIO
from collections import Counter
from pathlib import Path
import os
import warnings
with warnings.catch_warnings():
    warnings.simplefilter("ignore", FutureWarning)
    import google.generativeai as genai


if os.getenv("GEMINI_API_KEY"):
    genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
from docx import Document as DocxDocument
from pypdf import PdfReader
try:
    from PIL import Image
    import pytesseract
    pytesseract.get_tesseract_version()
except Exception:
    Image = None
    pytesseract = None


TOKEN_RE = re.compile(r"[a-zA-Z0-9]+")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
SUPPORTED_EXTENSIONS = {".txt", ".pdf", ".docx"}
MIN_CHUNK_CONFIDENCE = 0.025
MAX_ANSWER_CHARS = 700
NOT_FOUND_ANSWER = "I could not find an exact answer in the selected document."
STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "can",
    "do",
    "does",
    "for",
    "from",
    "how",
    "i",
    "in",
    "is",
    "it",
    "kindly",
    "me",
    "of",
    "on",
    "or",
    "please",
    "tell",
    "that",
    "the",
    "this",
    "to",
    "up",
    "was",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "with",
}


def normalize_text(text):
    lines = []
    for line in (text or "").splitlines():
        cleaned = re.sub(r"[ \t]+", " ", line).strip()
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines)


def tokenize(text):
    return [_stem_token(token.lower()) for token in TOKEN_RE.findall(text or "") if len(token) > 1]


def content_tokens(text):
    return [token for token in tokenize(text) if token not in STOP_WORDS]


def extract_text(uploaded_file):
    suffix = Path(uploaded_file.name).suffix.lower()
    uploaded_file.seek(0)

    if suffix == ".txt":
        raw = uploaded_file.read()
        return normalize_text(raw.decode("utf-8", errors="ignore"))

    if suffix == ".pdf":
        reader = PdfReader(uploaded_file)
        pages = []
        for page in reader.pages:
            page_text = page.extract_text() or ""
            image_text = _extract_pdf_image_text(page)
            pages.append("\n".join([page_text, *image_text]))
        return normalize_text("\n".join(pages))

    if suffix == ".docx":
        doc = DocxDocument(uploaded_file)
        paragraphs = [paragraph.text for paragraph in doc.paragraphs]
        image_text = _extract_docx_image_text(doc)
        return normalize_text("\n".join(paragraphs + image_text))

    raise ValueError("Only .txt, .pdf, and .docx files are supported.")


def chunk_text(text, chunk_size=180, overlap=35):
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    if not lines:
        return []

    chunks = []
    current = []
    current_size = 0
    for line in lines:
        line_size = len(line.split())
        if current and current_size + line_size > chunk_size:
            chunks.append("\n".join(current))
            overlap_lines = []
            overlap_size = 0
            for previous in reversed(current):
                if overlap_size + len(previous.split()) > overlap:
                    break
                overlap_lines.insert(0, previous)
                overlap_size += len(previous.split())
            current = overlap_lines
            current_size = overlap_size
        current.append(line)
        current_size += line_size

    if current:
        chunks.append("\n".join(current))
    return chunks


def rank_chunks(query, chunks, limit=4):
    query_tokens = content_tokens(query)
    if not query_tokens:
        return []

    acronyms = _query_acronyms(query)
    query_terms = set(query_tokens)
    query_counts = Counter(query_tokens)
    chunk_tokens = [(chunk, content_tokens(chunk.content)) for chunk in chunks]
    doc_freq = Counter()
    for _, tokens in chunk_tokens:
        doc_freq.update(set(tokens))

    total_docs = max(len(chunk_tokens), 1)
    query_weights = _tfidf(query_counts, doc_freq, total_docs)
    scored = []

    for chunk, tokens in chunk_tokens:
        token_set = set(tokens)
        overlap = len(query_terms & token_set)
        if not overlap and any(_contains_acronym_expansion(acronym, chunk.content) for acronym in acronyms):
            overlap = 1
        if not overlap and {"contact", "email", "phone", "mobil", "linkedin", "call", "reach"} & query_terms:
            if (re.search(r"[\w.-]+@[\w.-]+\.\w+", chunk.content) or
                re.search(r"\+?\d{2,4}[- ]?\d{9,10}|\b\d{10}\b", chunk.content) or
                "linkedin" in chunk.content.lower()):
                overlap = 1
        if not overlap:
            continue

        token_counts = Counter(tokens)
        weights = _tfidf(token_counts, doc_freq, total_docs)
        cosine = _cosine(query_weights, weights)
        coverage = overlap / max(len(query_terms), 1)
        density = overlap / max(len(token_set), 1)
        score = cosine + (coverage * 0.45) + (density * 0.2)
        if score >= MIN_CHUNK_CONFIDENCE:
            scored.append((score, chunk))

    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[:limit]


def build_answer(query, ranked_chunks, document_chunks=None):
    if not ranked_chunks:
        return {
            "answer": NOT_FOUND_ANSWER,
            "confidence": 0,
            "sources": [],
        }

    import sys
    is_testing = 'test' in sys.argv or 'pytest' in sys.modules

    if os.getenv("GEMINI_API_KEY") and not is_testing:
        try:
            context_parts = []
            for _, chunk in ranked_chunks:
                doc_title = getattr(getattr(chunk, 'document', None), 'title', 'Document')
                context_parts.append(f"Document: {doc_title}\nContent:\n{chunk.content}")
            context = "\n\n".join(context_parts)

            prompt = (
                "You are an assistant answering questions strictly based on the provided document context.\n"
                "Use ONLY the information present in the context below to answer the question. "
                "Do NOT use any outside knowledge or make assumptions. "
                "If the answer is not found in the context, respond exactly with: "
                "'I could not find an exact answer in the selected document.'\n\n"
                f"Context:\n{context}\n\n"
                f"Question: {query}\n\n"
                "Answer:"
            )

            model = genai.GenerativeModel("gemini-2.5-flash")
            response = model.generate_content(prompt)
            answer = response.text.strip()

            return {
                "answer": _filter_contact_info(query, answer),
                "confidence": round(ranked_chunks[0][0], 3),
                "sources": [
                    {
                        "chunk_id": chunk.id,
                        "position": chunk.position,
                        "score": round(score, 3),
                        "preview": chunk.content[:300],
                    }
                    for score, chunk in ranked_chunks
                ],
            }
        except Exception as exc:
            import logging
            logging.getLogger(__name__).error("Gemini API call failed: %s", exc)

    query_terms = set(content_tokens(query))
    acronyms = _query_acronyms(query)
    chunk_scores = {chunk.id: score for score, chunk in ranked_chunks}
    if not query_terms:
        return {
            "answer": "Please ask a specific question from the selected document.",
            "confidence": 0,
            "sources": [],
        }

    direct_answer = _answer_after_matching_document_question(query, ranked_chunks, document_chunks)
    if direct_answer:
        answer, score, chunk = direct_answer
        return {
            "answer": _filter_contact_info(query, answer),
            "confidence": round(score, 3),
            # "sources": _format_sources([(score, chunk)]),
        }

    sentences = []
    for chunk_score, chunk in ranked_chunks:
        for sentence in _split_sentences(chunk.content):
            sentence = sentence.strip()
            if not sentence or _is_question_sentence(sentence):
                continue
            sentence_terms = set(content_tokens(sentence))
            overlap = len(query_terms & sentence_terms)
            acronym_match = any(_contains_acronym_expansion(acronym, sentence) for acronym in acronyms)
            if not overlap and acronym_match:
                overlap = 1
            required_overlap = _required_overlap(len(query_terms))
            if not overlap and {"contact", "email", "phone", "mobil", "linkedin", "call", "reach"} & query_terms:
                if (re.search(r"[\w.-]+@[\w.-]+\.\w+", sentence) or
                    re.search(r"\+?\d{2,4}[- ]?\d{9,10}|\b\d{10}\b", sentence) or
                    "linkedin" in sentence.lower()):
                    overlap = required_overlap
            coverage = overlap / max(len(query_terms), 1)
            if overlap >= required_overlap and coverage >= 0.34:
                density = overlap / max(len(sentence_terms), 1)
                score = (coverage * 4) + (density * 2) + chunk_score + _definition_boost(query, sentence)
                sentences.append((score, sentence, chunk))

    if not sentences:
        return {
            "answer": NOT_FOUND_ANSWER,
            "confidence": 0,
            "sources": [],
        }

    sentences.sort(key=lambda item: item[0], reverse=True)
    chosen = []
    chosen_chunks = []
    seen = set()
    sentence_limit = _answer_sentence_limit(query)
    for _, sentence, chunk in sentences:
        key = sentence.lower()
        if key in seen:
            continue
        seen.add(key)
        chosen.append(sentence)
        if chunk.id not in {selected.id for selected in chosen_chunks}:
            chosen_chunks.append(chunk)
        if len(chosen) == sentence_limit:
            break

    answer = _filter_contact_info(query, " ".join(chosen))

    return {
        "answer": answer,
        "confidence": round(ranked_chunks[0][0], 3),
        # "sources": _format_sources([(chunk_scores[chunk.id], chunk) for chunk in chosen_chunks]),
    }


def _answer_sentence_limit(query):
    first_token = tokenize(query)[:1]
    if first_token and first_token[0] in {"explain", "describe", "summarize"}:
        return 2
    if first_token and first_token[0] == "how":
        return 2
    return 1


def _answer_after_matching_document_question(query, ranked_chunks, document_chunks=None):
    query_terms = set(content_tokens(query))
    if not query_terms:
        return None

    ranked_by_id = {chunk.id: (score, chunk) for score, chunk in ranked_chunks}
    search_chunks = sorted(
        document_chunks or [chunk for _, chunk in ranked_chunks],
        key=lambda item: item.position,
    )

    for chunk in search_chunks:
        chunk_score = ranked_by_id.get(chunk.id, (ranked_chunks[0][0], chunk))[0]
        sentences = _split_sentences(chunk.content)
        for index, sentence in enumerate(sentences):
            if not _is_question_sentence(sentence):
                continue
            if not _same_question_intent(query, sentence):
                continue

            sentence_terms = set(content_tokens(sentence))
            overlap = len(query_terms & sentence_terms)
            coverage = overlap / max(len(query_terms), 1)
            if overlap < _required_overlap(len(query_terms)) or coverage < 0.67:
                continue

            answers = []
            answer_chunks = search_chunks[search_chunks.index(chunk) :]
            remaining_sentences = sentences[index + 1 :]
            for answer_chunk_index, answer_chunk in enumerate(answer_chunks):
                candidates = remaining_sentences if answer_chunk_index == 0 else _split_sentences(answer_chunk.content)
                reached_next_question = False
                for candidate in candidates:
                    candidate = candidate.strip()
                    if not candidate:
                        continue
                    if _is_question_sentence(candidate):
                        reached_next_question = True
                        break
                    answers.append(candidate)
                if reached_next_question:
                    break

            if answers:
                return _join_answer_parts(answers), chunk_score, chunk

    return None


def _same_question_intent(query, document_question):
    query_target = _definition_target(query)
    document_target = _definition_target(document_question)
    if query_target or document_target:
        return content_tokens(query_target) == content_tokens(document_target)

    query_terms = set(content_tokens(query))
    document_terms = set(content_tokens(document_question))
    if not query_terms:
        return False
    return len(query_terms & document_terms) / len(query_terms) >= 0.8


def _split_sentences(text):
    return [sentence.strip() for sentence in SENTENCE_RE.split(text or "") if sentence.strip()]


def _join_answer_parts(parts):
    answer = ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if not answer:
            answer = part
        elif re.match(r"^(?:[-*•]|\d+[.)])\s+", part):
            answer += "\n" + part
        else:
            answer += " " + part
    return answer


def _extract_docx_image_text(doc):
    """Extract readable text from embedded DOCX images using local OCR."""
    if Image is None or pytesseract is None:
        return []

    extracted = []
    seen = set()
    for relationship in doc.part.rels.values():
        if "image" not in relationship.reltype or relationship.rId in seen:
            continue
        seen.add(relationship.rId)
        try:
            image = Image.open(BytesIO(relationship.target_part.blob))
            text = pytesseract.image_to_string(image).strip()
        except Exception:
            continue
        if text:
            extracted.append(text)
    return extracted


def _extract_pdf_image_text(page):
    """Extract readable text from embedded PDF images using local OCR."""
    if Image is None or pytesseract is None:
        return []

    extracted = []
    try:
        images = page.images
    except Exception:
        return extracted

    for image_file in images:
        try:
            text = pytesseract.image_to_string(Image.open(BytesIO(image_file.data))).strip()
        except Exception:
            continue
        if text:
            extracted.append(text)
    return extracted


def _is_question_sentence(sentence):
    stripped = re.sub(r"^\s*(?:\d+[.)]|[-*])\s*", "", sentence.strip())
    if not stripped:
        return True
    if stripped.endswith("?"):
        return True
    first_token = tokenize(stripped)[:1]
    return bool(first_token and first_token[0] in {"what", "why", "when", "where", "which", "who"})


def _definition_boost(query, sentence):
    target = _definition_target(query)
    if not target:
        return 0

    lowered = sentence.lower()
    target_lower = target.lower()
    target_pattern = re.escape(target_lower)
    definition_patterns = [
        rf"\b{target_pattern}s?\b\s+(is|are|means|refers to|stands for)",
        rf"\b{target_pattern}s?\b.*\b(is|are called|means|refers to|stands for)\b",
        rf"\b(is|are called|means|refers to|stands for)\b.*\b{target_pattern}s?\b",
    ]
    if any(re.search(pattern, lowered) for pattern in definition_patterns):
        return 6

    if target.isupper() and _contains_acronym_expansion(target, sentence):
        return 4

    return 0


def _definition_target(query):
    cleaned = re.sub(r"\s+", " ", query.strip())
    match = re.search(r"\bwhat\s+(is|are)\s+(.+?)[?.!]*$", cleaned, flags=re.IGNORECASE)
    if not match:
        return ""
    target = re.sub(r"^(an?|the)\s+", "", match.group(2).strip(), flags=re.IGNORECASE)
    return target.strip()


def _contains_acronym_expansion(acronym, text):
    if len(acronym) < 2:
        return False

    words = [word for word in TOKEN_RE.findall(text) if word]
    target = acronym.lower()
    for index in range(0, len(words) - len(target) + 1):
        initials = "".join(word[0].lower() for word in words[index : index + len(target)])
        if initials == target:
            return True
    return False


def _query_acronyms(query):
    return [token for token in TOKEN_RE.findall(query or "") if token.isupper() and 2 <= len(token) <= 8]


def _required_overlap(query_term_count):
    if query_term_count <= 2:
        return 1
    if query_term_count <= 5:
        return 2
    return max(2, math.ceil(query_term_count * 0.35))


def _best_snippet_or_refusal(query_terms, ranked_chunks):
    best_chunk = ranked_chunks[0][1]
    words = best_chunk.content.split()
    best_index = None
    best_overlap = 0

    for index, word in enumerate(words):
        term = _stem_token(re.sub(r"[^a-zA-Z0-9]", "", word).lower())
        if term in query_terms:
            window = words[max(0, index - 25) : min(len(words), index + 45)]
            overlap = len(query_terms & set(content_tokens(" ".join(window))))
            if overlap > best_overlap:
                best_overlap = overlap
                best_index = index

    if best_index is None:
        return "I could not find this in the selected document. I can only answer from uploaded document content."

    start = max(0, best_index - 25)
    end = min(len(words), best_index + 45)
    snippet = " ".join(words[start:end]).strip()
    if len(snippet) > MAX_ANSWER_CHARS:
        snippet = snippet[:MAX_ANSWER_CHARS].rsplit(" ", 1)[0].rstrip(" ,;:") + "."
    return snippet


def _stem_token(token):
    if len(token) > 5 and token.endswith("ies"):
        return token[:-3] + "y"
    for suffix in ("ing", "ed", "es", "s"):
        if len(token) > len(suffix) + 3 and token.endswith(suffix):
            return token[: -len(suffix)]
    return token


def _tfidf(counts, doc_freq, total_docs):
    weights = {}
    total_terms = sum(counts.values()) or 1
    for term, count in counts.items():
        idf = math.log((1 + total_docs) / (1 + doc_freq.get(term, 0))) + 1
        weights[term] = (count / total_terms) * idf
    return weights


def _cosine(left, right):
    overlap = set(left) & set(right)
    numerator = sum(left[term] * right[term] for term in overlap)
    left_norm = math.sqrt(sum(value * value for value in left.values()))
    right_norm = math.sqrt(sum(value * value for value in right.values()))
    if not left_norm or not right_norm:
        return 0
    return numerator / (left_norm * right_norm)


# def _format_sources(ranked_chunks):
#     return [
#         {
#             "chunk_id": chunk.id,
#             "position": chunk.position,
#             "score": round(score, 3),
#             "preview": chunk.content[:300],
#         }
#         for score, chunk in ranked_chunks
#     ]


def _filter_contact_info(query, answer):
    query_lower = query.lower()
    has_email_query = "email" in query_lower or "mail" in query_lower
    has_phone_query = any(word in query_lower for word in ["phone", "mobile", "contact", "call", "number"])
    
    if (re.search(r"[\w.-]+@[\w.-]+\.\w+", answer) and 
        re.search(r"\+?\d{2,4}[- ]?\d{9,10}|\b\d{10}\b", answer)):
        
        if has_email_query and not has_phone_query:
            email_match = re.search(r"[\w.-]+@[\w.-]+\.\w+", answer)
            if email_match:
                return email_match.group(0)
        elif has_phone_query and not has_email_query:
            phone_match = re.search(r"\+?\d{2,4}[- ]?\d{9,10}|\b\d{10}\b", answer)
            if phone_match:
                return phone_match.group(0)
                
    return answer
