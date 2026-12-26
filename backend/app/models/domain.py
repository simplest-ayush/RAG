"""Domain objects passed between services."""

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class PaperSource:
    document_id: str
    title: str
    short_name: str
    source_url: str
    # Regular expressions that indicate a query is about this paper.
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class PageText:
    page_number: int  # 1-based, matches the PDF viewer
    text: str


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    document_id: str
    document_title: str
    source_url: str
    page_number: int
    chunk_text: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class RetrievedPassage:
    chunk: Chunk
    score: float
    rank: int


@dataclass(frozen=True)
class RetrievalResult:
    passages: list[RetrievedPassage]
    search_query: str
    top_k: int
    min_score: float
    best_score: float | None
    balanced_documents: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Interaction:
    answer_id: str
    question: str
    answer: str
    created_at: str


@dataclass(frozen=True)
class FeedbackItem:
    answer_id: str
    helpful: bool
    comment: str
    updated_at: str


@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def __add__(self, other: "TokenUsage") -> "TokenUsage":
        return TokenUsage(
            self.prompt_tokens + other.prompt_tokens,
            self.completion_tokens + other.completion_tokens,
        )
