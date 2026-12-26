# Evaluation

Ten questions in `evaluation/questions.json` cover factual, conceptual, comparative,
cross-document, retrieval, memory and unsupported cases. Q2 and Q4 are follow-ups that only make
sense with memory of Q1 and Q3.

| Mode | Needs a key | Measures |
|---|---|---|
| `retrieval` | No | Search quality only. Follow-ups are searched together with the previous question. |
| `full` | Yes | The real chat pipeline, including query rewriting, answers and judge scores. |

## Metrics (0 to 1)

| Metric | Definition | Source |
|---|---|---|
| Document recall | Share of expected papers among retrieved passages | Custom |
| Document precision | Share of retrieved passages that come from expected papers | Custom |
| Evidence recall | Share of required evidence patterns found in passages from expected papers | Custom |
| Reciprocal rank | 1 / rank of the first passage containing evidence | Custom |
| Answer correctness | Share of key facts found in the answer. For Q10, 1 if the app declines | Custom |
| Contextual awareness | Answer correctness on follow-up questions only | Custom |
| Has citations | 1 if the answer has at least one valid citation | Custom |
| Faithfulness | Share of answer claims supported by the passages | RAGAS |
| Answer relevancy | Similarity between the question and questions generated from the answer | RAGAS |
| Context precision | Whether useful passages are ranked first | RAGAS |
| Context recall | Share of the reference answer supported by the passages | RAGAS |
| Response quality | Clarity rating from 1 to 5, rescaled | OpenAI judge |

**Overall** is the mean of the available scores below. The two modes are not comparable.

- Retrieval mode: document recall, evidence recall, reciprocal rank
- Full mode: evidence recall, answer correctness, faithfulness, answer relevancy, response quality

A metric that does not apply or fails is stored as empty with the reason, never as zero.

## Limitations

- Ten questions show behaviour but are too few for statistical conclusions.
- Pattern matching can miss a correct paraphrase or accept a wrong sentence with the right words.
- The same OpenAI model writes and judges answers, which can favour its own style.
- Evidence patterns were written by the project author, not by independent reviewers.
