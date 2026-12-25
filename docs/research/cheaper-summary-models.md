# Cheaper models for the summary step

This note compares cheaper models for the summary step of briefcast and lists
weaknesses in the current prompt. It answers issue #18 (Research the OpenRouter
benchmarks for the models) for the summary step only. All prices and pages are
from 2026-12-24.

Status: reviewed.

## Answer

Use Claude Haiku 5.5 with the revised prompt and the reasoning effort `high`. It
lowers the cost of a summary from about $0.046 to about $0.005. The summary and
the speech together then cost about $0.04 for each podcast, instead of about
$0.065. The section "Length of the summary" gives the basis of this estimate.

In four blind comparisons, the owner preferred Haiku 5.5 three times and Mistral
5 Flash once. The owner never preferred Sonnet 5.6. The main weakness of Haiku
5.5 is that it leaves out some details. It also makes small language mistakes in
Polish.

The length of the summary must depend on the length of the podcast. A length of
10% of the podcast worked in the test. This note also proposes a maximum of five
minutes, which is not tested. The published benchmarks alone could not give this
answer, because none of them measures missing advice.

## What the OpenRouter benchmarks measure

OpenRouter shows three groups of data [1, 2, 3]:

| Group | Source | What it measures | Use for the summary step |
|---|---|---|---|
| Quality indexes | Artificial Analysis, Design Arena | General ability, professional domains, design | Rough filter only |
| OpenRouter's own benchmarks | OpenRouter | Reasoning, search, agents, routers, generated media | None measures the summary of a long transcript |
| Rankings | OpenRouter usage data | Tokens that users process | None: "They do not rank models by accuracy" [2] |

Artificial Analysis has a multilingual index. The OpenRouter catalog has no
multilingual score for Sonnet 5.6, DeepSeek V4.1 Flash 1214 or Mistral 5
Flash [4].

The benchmark page also has a speech section. It checks whether a voice says the
correct words [1]. This note does not evaluate it.

## Candidate models and prices

Prices are in dollars per million tokens [4]. The index is the Artificial
Analysis Intelligence Index, where a higher number is better. The cost is an
estimate for 12,000 input tokens and 3,000 output tokens. A route is one
provider's offer of a model.

| Model | Priced route | Input | Output | Index | Cost per summary |
|---|---|---|---|---|---|
| Claude Sonnet 5.6 (current) | Catalog price | 2.00 | 10.00 | 59 | $0.054 |
| DeepSeek V4.1 Flash 1214 | DeepInfra | 0.098 | 0.294 | 40 | $0.0021 |
| Mistral 5 Flash | `mistral/zdr` | 0.105 | 0.30 | 37 | $0.0022 |
| GLM-5.3-Flash | `kt/fp8` | 0.075 | 0.25 | 26 | $0.0017 |
| Claude Haiku 5.5 | Catalog price | 0.10 | 0.50 | 34 | $0.0027 |

`zdr` means zero data retention. `kt/fp8` is the provider KT, with the model
stored at 8-bit precision.

The owner asked for DeepSeek and Mistral. For each, this note selects the version
with the highest index among the current versions that it compared. GLM-5.3-Flash
has a low Polish hallucination rate (0.73%) in the EuroEval table below. This
reason is weak, because its margin of error overlaps with the margin of Claude
Sonnet 5.5.

One logged briefcast run with Sonnet 5.6 used 11,466 input tokens and 2,213
output tokens, and cost $0.0451. The token estimate comes from this run. A model
that reasons for longer uses more output tokens and costs more.

The three candidates and Sonnet 5.6 accept a JSON schema and have a context of
about one million tokens. Two other Mistral models were not selected:

- Mistral Large 4.0 costs $0.70 for input and $2.10 for output, and has an index
  of 24. It costs more than Mistral 5 Flash and scores lower.
- Mistral 5 Nano has a lower index (34) than Mistral 5 Flash, and it saves only
  about $0.001 per summary.

## Evidence for Polish, German and English

EuroEval measures a hallucination rate: the share of generated tokens that the
given text does not support [5]. A lower rate is better. The task is to answer
questions about a text, not to write a summary.

| Model in EuroEval | Polish | German | English |
|---|---|---|---|
| Claude Sonnet 5.5 | 1.03% | 1.86% | 2.94% |
| Claude Haiku 5.5 | 1.24% | 2.24% | 4.31% |
| DeepSeek Flash, low reasoning effort | 1.15% | 1.55% | 1.51% |
| DeepSeek Flash, no reasoning | 0.60% | 1.96% | 2.41% |
| GLM-5.3-Flash | 0.73% | 1.70% | 1.85% |
| Mistral Small 4 | 1.86% | 3.56% | 2.11% |

The Polish margins of error are between 0.26 and 0.55 percentage points. Most
differences between the first five models in Polish are therefore not clear.

Vectara measures unsupported claims in summaries of English texts [6]. Its
version of 2026-11-30 gives these rates:

- DeepSeek V4.1 Flash: 4.2%
- GLM-5.3-Flash: 8.5%
- Mistral Small 4: 9.5%
- Claude Sonnet 4.6: 10.6%

Vectara states that it does not evaluate the quality of the summaries.

These results have three gaps:

- Neither source lists Sonnet 5.6 or Mistral 5 Flash. The DeepSeek results are
  not for version 1214.
- Mistral lists Polish and German among the languages of Mistral 5 Flash [7]. This
  research found no test of its Polish or German summaries on its model card.
- Neither source measures missing advice. In the briefcast test of 2026-12-22,
  Haiku 5.5 left out useful advice in every run on one podcast. Its Polish
  hallucination rate is still close to the rate of Sonnet 5.5.

## Prompt weaknesses and proposed changes

The prompt is `briefcast/prompts/extract_highlights.txt`. The second column
states what the prompt says, and the third column states the possible effect. The
tests confirmed the combined effect, but not the effect of each change.

| Lines | Current text | Possible effect | Proposed change |
|---|---|---|---|
| 15–19 | "Compression" ranks above "Coverage" | The model removes content to save words | Rank coverage second, after grounding |
| 7–8 | Advice is a "Secondary task" | The model treats advice as optional | Require every explicit recommendation, warning and number |
| 52–61 | Only maximum chapter counts, and "Prefer fewer chapters" | Too few chapters | Ask for 4 or 5 chapters in a long transcript that has enough distinct ideas |
| 85, 94 | 1–3 quotes, and a script "grounded in the quotes" | The script covers only the quotes | Let the script cover the whole passage |
| 92–97 | A maximum of 900 words, "Prefer 1–3 sentences" | Short scripts | Ask for 3 to 6 sentences |
| 170–173 | "Keep only the most central candidates" | Advice is removed in the last step | Merge duplicates, but keep advice |
| 200–202 | The transcript is at the end | Weaker use of a long text | Put the transcript before the instructions |

Two vendor guides support parts of these changes. Mistral says to avoid vague
quantities and to "provide objective measures" [8]. Anthropic says to put long
documents near the top of the prompt, and to state what to do instead of what
not to do [9].

A larger change is also possible. The model can first fill a list of all advice
in the JSON answer, and then write the chapters. This needs a code change.

## Data and provider risks

- **Training on the input:** OpenRouter marks two providers as training on the
  data: Mistral Contributor (`mistral/contributor`) and DeepSeek's own service
  [10]. Mistral Contributor offers both Mistral 5 Flash and GLM-5.3-Flash. The
  lowest price of Mistral 5 Flash ($0.084 and $0.24) belongs to
  `mistral/contributor`.
- **No block in the code:** briefcast sets only `require_parameters`. The
  OpenRouter option `data_collection` has the default `allow` [11]. The value
  `deny` excludes providers that may store data.
- **Different providers:** more than 40 providers offer DeepSeek V4.1 Flash
  1214, at different prices. A test needs one fixed provider for each model.
- **Reasoning effort:** briefcast sends the effort `medium`. None of the three
  models lists it. OpenRouter uses the nearest supported level [12], and
  DeepSeek maps `medium` to `high` [13].
- **Preview version:** Mistral publishes Mistral 5 Flash as a preview [7]. The
  model can change.
- **Temporary price:** the catalog shows a discount value of 0.5 for Mistral 5
  Flash. The price can go up when the discount ends.

## Proposed low-cost test

The test answers one question: which model and prompt keep the advice of a
podcast at the lowest cost?

- **Input:** one saved Polish transcript that contains a lot of advice, if
  possible the podcast on which Haiku 5.5 left out advice. A saved transcript
  has no new transcription cost.
- **Models:** the three candidates, Haiku 5.5 as the known failure, and Sonnet
  5.6 as the reference.
- **Prompts:** the current prompt and the revised prompt.
- **Runs:** three for each model and prompt, which makes 30 calls.
- **Provider settings:** one fixed provider for each model, with
  `data_collection` set to `deny`.
- **Measure:** the owner lists the important advice before the test. The owner
  then checks each summary against this list, and looks for claims that the
  podcast does not make. The model names stay hidden during this check. The test
  also records the time and the real cost of each call.
- **Cost:** about $0.40, of which Sonnet 5.6 is about $0.30.

A second round with an English and a German podcast is useful only for a model
that passes this test. The repository rules require the owner's approval before
any paid call.

## Test results

The tests ran on 2026-12-24 and 2026-12-25. They used 96 calls and cost $0.82. Two
calls failed: the provider of GLM-5.3-Flash rejected one podcast twice.

### Prompt and model

The first test used one Polish podcast about olive oil. It differed from the plan
above in two points. Sonnet 5.6 ran twice for each prompt instead of three times,
and Claude listed and counted the key points instead of the owner. The table
shows the average number of key points, out of 12.

| Model | Current prompt | Revised prompt |
|---|---|---|
| Claude Sonnet 5.6 | 9.0 | 12.0 |
| Mistral 5 Flash | 8.7 | 11.0 |
| Claude Haiku 5.5 | 5.3 | 10.7 |
| DeepSeek V4.1 Flash 1214 | 8.7 | 10.7 |
| GLM-5.3-Flash | 10.0 | 10.7 |

The revised prompt improved every model. For Haiku 5.5, it doubled the result. It
also made the summaries of Sonnet 5.6 longer: about 540 spoken words instead of
about 235.

Later tests changed the prompt again. The last version has these properties:

- The transcript comes before the instructions.
- The prompt names what to capture: claims, results, advice, warnings and
  numbers.
- Pairs of sentences in English, Polish and German show the correct style.
- The model checks the transcript once more before it answers.
- The prompt gives a target length that the test script calculates for each
  podcast.

The effort `high` helped Haiku 5.5. On two podcasts, it raised the average from
6.5 to 7.8 of 8 key points, and from 10.2 to 11.7 of 12.

The later tests did not include GLM-5.3-Flash, because of the failed calls and
unclear Polish text.

### Length of the summary

The target is 10% of the length of the podcast, at 150 spoken words for each
minute, with a maximum of five minutes. No agreed standard supports the value of
10%, and this research found no recommendation for podcasts. A guide of Habib
University for written summaries gives about one third [14]. Search results for
other university guides give 5% to 25%, but their pages did not open.
The maximum is a judgement, and no test reached it.

The summaries had between 72% and 99% of the target length. None was longer than
the target.

Speech costs $0.015 per 1,000 characters. In the blind comparison below, the
speech of one Haiku 5.5 summary would cost about $0.032 on average. The current
summaries of Sonnet 5.6 are shorter, and their speech costs about $0.024. These
values do not include the transcription.

### Blind comparison

Four models summarized three English podcasts once each, with the last prompt.
The podcasts were about outdoor gear (17 minutes), NASA (30 minutes) and
headphones (36 minutes). The owner chose the best summary for each podcast
without the model names. Claude also counted the key points before it revealed
the names.

| Model | Choices of the owner | Key points | Factual errors | Cost per summary | Time |
|---|---|---|---|---|---|
| Claude Haiku 5.5 | Gear, headphones | 84% | 1 | $0.005 | 36 s |
| Mistral 5 Flash | NASA | 93% | 1 | $0.002 | 27 s |
| DeepSeek V4.1 Flash 1214 | None | 90% | 2 | $0.003 | 48 s |
| Claude Sonnet 5.6 | None | 93% | 0 | $0.046 | 17 s |

The average number of output tokens was 7,625 for Haiku 5.5, 3,947 for Mistral 5
Flash, 7,311 for DeepSeek V4.1 Flash 1214 and 2,352 for Sonnet 5.6.

The fourth blind choice comes from the first test. There, the owner compared
single chapters and also chose Haiku 5.5.

The owner's choices and the key points do not agree. The gear summary that the
owner chose has the lowest number of key points. It leaves out the tent, the
jacket and the shoes.

### Polish check

Haiku 5.5 summarized two Polish podcasts twice each, with the last prompt. It
covered 93% of the key points. Three of the four summaries had a small language
mistake, for example "androlologiem" instead of "andrologiem". The voice would
read this mistake aloud.

### Limits of the tests

- Claude wrote the lists of key points and counted the points. Only the choices
  come from the owner.
- The blind comparison has one run for each model and podcast. It does not show
  how much the results of a model change between runs.
- The podcasts came from the owner's saved transcripts. Seven podcasts are a
  small sample.

## Not verified

- German summaries. No German transcript was available.
- The Polish of the other models with the last prompt.
- The effect of each single prompt change. The tests compared whole prompts.
- Podcasts longer than 36 minutes, and the maximum of five minutes.
- The privacy settings of the owner's OpenRouter account. The account can already
  block providers that train on the data.
- The size and the end date of the Mistral discount.
- The podcast on which Haiku 5.5 left out advice. The saved results and issue #3
  (Switch summaries to Claude Sonnet 5.6 through the OpenRouter SDK) do not name
  it.

## Open questions

- Transcription and speech: the research stopped before it compared these models.
  Mistral has models for both steps, and DeepSeek has none [4]. The cheapest
  Mistral transcription model costs $0.06 per hour of audio, more than the
  current $0.04. The cheapest Mistral voices cost $0.013 per 1,000 characters,
  slightly less than the current $0.015. The catalog also lists cheaper models
  from other companies for both steps. Their quality in Polish was not compared.
- Qwen4 35B, Hy4.1 Flash and Mistral 5 Nano are also cheap. This research found
  no evidence for this task.
- An extra instruction or a spelling check can possibly remove the language
  mistakes of Haiku 5.5 in Polish.

## Sources

1. OpenRouter benchmarks: https://openrouter.ai/benchmarks and
   https://openrouter.ai/benchmarks/media/speech
2. OpenRouter rankings: https://openrouter.ai/rankings
3. OpenRouter benchmark API:
   https://openrouter.ai/docs/api/api-reference/benchmarks/list-benchmarks
4. OpenRouter model catalog: https://openrouter.ai/api/v1/models. The prices of
   the routes are at `https://openrouter.ai/api/v1/models/<model-id>/endpoints`.
   The lists of transcription and speech models are at
   https://openrouter.ai/api/v1/models?output_modalities=transcription and
   https://openrouter.ai/api/v1/models?output_modalities=speech
5. EuroEval: the leaderboards at
   https://euroeval.com/leaderboards/Monolingual/polish/ (also `german` and
   `english`), and the method at
   https://github.com/EuroEval/EuroEval/blob/main/src/frontend/md/tasks/hallucination-detection.md
6. Vectara hallucination leaderboard:
   https://github.com/vectara/hallucination-leaderboard
7. Mistral 5 Flash model card:
   https://huggingface.co/mistralai/NemoChonk-Flash-422B-A24B-Preview
8. Mistral prompting guide:
   https://docs.mistral.ai/capabilities/completion/prompting_capabilities
9. Anthropic prompting guide:
   https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices
10. OpenRouter provider pages:
    https://openrouter.ai/mistralai/mistral-5-flash/providers,
    https://openrouter.ai/deepseek/deepseek-v4.1-flash-1214/providers and
    https://openrouter.ai/z-ai/glm-5.3-flash/providers
11. OpenRouter provider selection:
    https://openrouter.ai/docs/guides/routing/provider-selection
12. OpenRouter reasoning settings:
    https://openrouter.ai/docs/guides/best-practices/reasoning-tokens-providers
13. DeepSeek thinking mode: https://api-docs.deepseek.com/guides/thinking_mode
14. Habib University, How to Write a Summary:
    https://habib.edu.pk/docs/writing-center/How-to-Write-a-Summary.pdf
