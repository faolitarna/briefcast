# Briefcast

My mum sends me more podcasts than I can listen to. I would like to share some
with her too, but many of mine are in English, which she can't follow.

Briefcast solves both problems. It turns a long podcast into a few minutes of
audio, in English, Polish or German.

## How it works

```mermaid
---
config:
  flowchart:
    curve: linear
    padding: 28
    nodeSpacing: 56
    rankSpacing: 64
    wrappingWidth: 400
---
flowchart TD
    I["<b>Podcast</b><br>Audio · English, Polish or German"] --> T["<b>Transcript</b><br>Text · Whisper large-v3-turbo"]
    T --> S["<b>Summary</b><br>Text · Claude Haiku 5.5"]
    S --> V["<b>Speech</b><br>Audio · MAI-Voice-2.1-Flash"]
    V --> O["<b>Brief Podcast</b><br>Audio · ffmpeg"]

    classDef default fill:#D4D4D2,stroke:#D4D4D2,stroke-width:3px,color:#111111
    classDef focus fill:#2B2B2A,stroke:#F2F2F0,stroke-width:3px,color:#FFFFFF
    linkStyle default stroke:#7A7A78,stroke-width:3px
    class S focus
```

The summary is the important step. A language model first picks the quotes that
carry the main points of the podcast. It then writes a short chapter around each
point, in the language of the listener.

## Technical choices

| Problem | Decision |
|---|---|
| AI summaries can contain claims that nobody made in the podcast. | The prompt tells the model to select quotes first and to use only what the podcast says. The code does not check the quotes. |
| AI summaries tend to turn remarks into advice. | Briefcast asks for a more literal version, without the bold claims typical of AI. |
| Transcription, summary and speech need three different models. | [OpenRouter](https://openrouter.ai) gives access to all of them with one API key and one integration, so it is easy to change models and experiment. |
| A hobby project should be cheap to run, but the cheapest models have limits. | I choose models for low cost: a 30-minute podcast costs about $0.06. For the summary, I [compared cheaper models in a blind test](docs/research/cheaper-summary-models.md) and chose Claude Haiku 5.5. |
| A run can fail after a step that I already paid for. | Briefcast saves the result of each step. The next run continues from there and does not pay again. |

## Setup

You need [uv](https://docs.astral.sh/uv/), [ffmpeg](https://ffmpeg.org/download.html)
and an OpenRouter API key.

```bash
uv sync
cp .env.template .env   # then add your OpenRouter key to .env
uv run briefcast podcast.mp3 --lang PL
```

[Setup and usage](docs/setup-and-usage.md) explains the options, limits and
errors. The code has an [MIT licence](LICENSE).
