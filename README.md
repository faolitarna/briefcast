# Briefcast

Briefcast turns a long podcast into a short audio summary. It accepts podcasts
in English, Polish and German, and it can speak the summary in any of the
three.

## Example

| | Podcast, in English | Summary, in Polish |
|---|---:|---:|
| Length | 30 min 10 s | 2 min 53 s |

The source is [How Machine Learning Helps Build Moon Maps](https://www.nasa.gov/podcasts/curious-universe/how-machine-learning-helps-build-moon-maps/),
an episode of NASA's Curious Universe. AI made the summary, and NASA did not
review it. The summary has an overview, five chapters and a closing. These are
the chapter titles, translated into English:

1. Data and the time to prepare it
2. How a foundation model works
3. Craters and traces of volcanism
4. The search for ice on the Moon
5. Open access to the models

## Models and cost

| Step | Model | Cost of the example | Reason for the choice |
|---|---|---:|---|
| Transcription | Whisper large-v3-turbo | $0.02 | Low price |
| Summary | Claude Sonnet 5.6 | $0.05 | Kept useful advice that a cheaper model left out |
| Speech | MAI-Voice-2.1-Flash | $0.03 | Low price, and one voice for all three languages |

The example cost about $0.10 in total and took 46 seconds. All models run
through [OpenRouter](https://openrouter.ai), so Briefcast needs one API key.

The cheaper model was Claude Haiku 5.5. In a small test with three podcasts, it
found 2.8 chapters on average, and Sonnet found 4.5.

## Method

```mermaid
flowchart TD
    I["<b>Podcast</b><br>audio file"] --> T["<b>Transcription</b><br>Whisper"]
    T --> S["<b>Summary</b><br>Claude selects quotes and<br>writes up to 5 chapters"]
    S --> V["<b>Speech</b><br>MAI-Voice"]
    V --> A["<b>Assembly</b><br>ffmpeg adds pauses and<br>sets an even loudness"]
    A --> O["<b>Audio summary</b><br>.m4a file"]
```

The summary step also translates. Briefcast saves the result of each step, so a
second run does not pay for the same work again.

## Limits

- Transcription sends the podcast in one request. The limit is roughly 75
  minutes, estimated from one test.
- The code checks the structure and length of a summary. It does not check
  that the quotes are in the transcript.
- Full summaries were tested in Polish only. English and German speech was
  tested with single sentences.

## Work with AI

AI agents wrote most of the code. I chose the scope, the models and the voice,
and approved the changes. The
[closed issues](https://github.com/faolitarna/briefcast/issues?q=is%3Aissue+is%3Aclosed)
show the recent decisions.

## Setup

Ask your AI agent to read [`AGENTS.md`](AGENTS.md) and set up the project. To
do it yourself, follow [Setup and usage](docs/setup-and-usage.md). The code has
an [MIT licence](LICENSE).
