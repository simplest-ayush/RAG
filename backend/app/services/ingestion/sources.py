"""The five research papers this application answers questions about."""

from app.models.domain import PaperSource

PAPERS: tuple[PaperSource, ...] = (
    PaperSource(
        "1706.03762",
        "Attention Is All You Need",
        "Transformer",
        "https://arxiv.org/pdf/1706.03762.pdf",
        (r"\btransformer\b", r"attention is all you need"),
    ),
    PaperSource(
        "1810.04805",
        "BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding",
        "BERT",
        "https://arxiv.org/pdf/1810.04805.pdf",
        (r"\bbert\b",),
    ),
    PaperSource(
        "2005.14165",
        "Language Models are Few-Shot Learners",
        "GPT-3",
        "https://arxiv.org/pdf/2005.14165.pdf",
        (r"\bgpt-?3\b", r"few-shot learners"),
    ),
    PaperSource(
        "1910.10683",
        "Exploring the Limits of Transfer Learning with a Unified Text-to-Text Transformer",
        "T5",
        "https://arxiv.org/pdf/1910.10683.pdf",
        (r"\bt5\b", r"text-to-text"),
    ),
    PaperSource(
        "1907.11692",
        "RoBERTa: A Robustly Optimized BERT Pretraining Approach",
        "RoBERTa",
        "https://arxiv.org/pdf/1907.11692.pdf",
        (r"\broberta\b",),
    ),
)

PAPERS_BY_ID = {paper.document_id: paper for paper in PAPERS}
