# Model comparison (dev split, 91 questions)

| Model | n | Overall | Factual | Hard | Behavior | Answers w/ unsupported claim | Median s | Tokens/question | Errors |
|---|---|---|---|---|---|---|---|---|---|
| mimo-v2-6-pro | 91 | 100% | 100% | 100% | 100% | 0% | 20 | 8,924 | 0 |
| mistral-large-4 | 91 | 100% | 100% | 100% | 100% | 1% | 47 | 10,686 | 0 |
| qwen38-27b | 91 | 100% | 100% | 100% | 100% | 1% | 21 | 9,316 | 0 |
| kimi-k3-1-pro | 91 | 100% | 100% | 100% | 100% | 1% | 75 | 9,095 | 0 |
| qwen35-397b-a17b | 91 | 100% | 100% | 100% | 100% | 2% | 84 | 11,599 | 0 |
| gpt-oss-120b | 91 | 99% | 100% | 93% | 100% | 0% | 29 | 8,291 | 0 |