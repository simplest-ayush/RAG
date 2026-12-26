# Implementation notes

## Extraction and cleaning
PyMuPDF text blocks keep two-column pages in reading order. The cleaner removes arXiv side stamps,
text repeated in page margins, runs of tiny figure labels, and reference lists. It expands
ligatures and repairs words hyphenated across lines, keeping real hyphens such as "fine-tuning"
when the paper uses that spelling elsewhere. Table cells are joined with ` | `; table structure is
otherwise not reconstructed.

## Chunking
Text is split by paragraph, then sentence, then word only if needed, and packed to at most 800
characters with up to 150 characters of whole-sentence overlap. MiniLM ignores input after 256
tokens. Moving from 1,000 to 800 characters reduced how often that happens; some number-heavy
tables still exceed it, so the end of those chunks does not influence search.

Chunk IDs are hashes of paper, page and text. Repeated ingestion therefore creates no duplicates
and reuses existing vectors.

## Embeddings
`all-MiniLM-L6-v2` gives normalised 384-dimension vectors, so inner product equals cosine
similarity. The paper's short name is prefixed to the text that is embedded, because most chunks
never name their paper. The stored and displayed text is unchanged.

## Retrieval
Default top-k is 6 with a minimum similarity of 0.30. When a query names two or more papers, each
gets an equal share of the results, so a comparison is not filled by one paper.

## Generation
`generation/llm.py` is the only module that calls OpenAI for chat. The SDK retries temporary
failures. Errors become safe messages with stable codes; a failed call never produces a
substitute answer. If no passage passes the threshold and there is no conversation, the app
replies that the papers do not contain the answer, without calling OpenAI (`llm_called: false`).

Citation numbers that do not match a retrieved passage are removed. This proves that a cited
passage was retrieved, not that it supports the sentence; faithfulness scoring covers that.

## Memory
SQLite keeps the last four question and answer pairs per session. Older pairs are deleted in the
same transaction that adds a new one. The browser keeps the full visible transcript and marks
which exchanges are still remembered.

## Feedback
A rating and optional note are stored per answer. Within the same conversation, notes are added to
the prompt as style preferences, and answers marked not helpful are flagged in the remembered
history. Feedback never changes PDFs, embeddings, scores or citations. Clearing a conversation
stops its feedback from being used but keeps the record.

## Privacy
RAGAS usage analytics are turned off in `evaluation/llm_judges.py`.
