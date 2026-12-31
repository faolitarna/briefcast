# Setup and usage

This document explains how to install Briefcast, run it and fix common errors.

## Setup

You need [uv](https://docs.astral.sh/uv/), [ffmpeg](https://ffmpeg.org/download.html)
and an [OpenRouter](https://openrouter.ai) API key.

1. Install Python and the dependencies:

   ```bash
   uv sync
   ```

2. Create your settings file:

   ```bash
   cp .env.template .env
   ```

3. Add your OpenRouter key to `.env`. Git ignores this file.

## Usage

Give Briefcast an audio file or a YouTube address:

```bash
uv run briefcast podcast.mp3
uv run briefcast "https://www.youtube.com/watch?v=<video-id>"
```

Use only audio that you have the right to download and process. YouTube's
[terms](https://www.youtube.com/t/terms) restrict downloads.

| Option | Effect |
|---|---|
| `--lang EN`, `--lang PL` or `--lang DE` | Sets the language of the summary. The default is the language of the podcast. |
| `--trim SECONDS` | Uses only the start of the podcast. This makes a test cheaper. |
| `--verbose` | Shows technical details: models, token counts and timestamps. |

Each step shows its result, cost and time. The last lines show the total cost
and the path of the summary.

### Saved results

Briefcast saves the result of each step in `tmp/` in the root of the repository,
in one folder for each podcast. The folder where you start the command makes no
difference. A second run uses these files and does not pay again. To repeat a
step, delete its file and the files of all later steps. Repeating a paid step costs money.

Briefcast knows an audio file by its content. A renamed file uses the saved
results, and a changed file starts again.

### Settings

`.env` in the root of the repository holds the settings. An environment variable
that has the same name and a value has priority over `.env`.

| Variable | Required | Meaning |
|---|---|---|
| `OPENROUTER_API_KEY` | Yes | The key for transcription, summary and speech. Every run needs it, even if all results are already saved. |
| `LLM_MODEL` | No | The OpenRouter ID of the summary model. The default is `anthropic/claude-haiku-5.5`. The model must support reasoning and structured outputs. |

### Output

The summary is an `.m4a` file (AAC-LC, 128 kbit/s, 44.1 kHz) with a loudness of
about −16 LUFS. It has an overview, one to five chapters and a closing, with a
pause of 1.5 seconds between the parts and after each chapter title. The summary
takes about 10% of the length of the podcast, with a maximum of about five
minutes.

## Limits

- Transcription sends the podcast in one request. The limit is roughly 75
  minutes, estimated from one test.
- The code checks the structure and length of a summary. It does not check
  that the quotes are in the transcript.
- Full summaries were tested in Polish only. English and German speech was
  tested with single sentences.

## Errors

| Error | Cause | Solution |
|---|---|---|
| `File not found` | The path is wrong, or a web address has no `https://`. | Correct the path or the address. |
| `Not a YouTube URL` | The address is not a YouTube address. | Use a YouTube address or an audio file. |
| `✗ Download` with another message | YouTube or the network did not answer, or the video ID is wrong. Briefcast has already tried four times. | Check the address and your connection. If other videos also fail, update yt-dlp with `uv lock --upgrade-package yt-dlp`. |
| `ffmpeg is not installed` | Briefcast cannot find ffmpeg. | Install ffmpeg. |
| `OPENROUTER_API_KEY is not set` | `.env` has no key. | Add the key. |
| `OpenRouter answered 401` | The key is wrong. | Correct the key. |
| `OpenRouter answered 402` | Your OpenRouter account has no credits. | Add credits. |
| `OpenRouter answered` 429, 500 or a higher number | OpenRouter has a temporary problem. Briefcast has already tried four times. | Run the same command again later. |
| `✗ Transcript` with `OpenRouter did not answer`, or `OpenRouter answered` 408, 504 or 524 | The podcast can be too long. The limit is roughly 75 minutes, estimated from one test. | Use a shorter podcast, or `--trim`. |
| `✗ Audio` | ffmpeg could not make the audio file. | Read the ffmpeg message after the error, and update ffmpeg. |
| `Unsupported input language` | The podcast is not in English, Polish or German. | Use another podcast. |

## Development

Install the tools at the versions in `uv.lock`:

```bash
uv sync --locked
```

Turn on the git hooks once in each clone:

```bash
uv run prek install
```

The hooks run `./run-code-checks` and a check for private keys before each
commit. They run `uv audit` before each push. To run all checks yourself:

```bash
./run-code-checks
```

**Failed** means that a test or a rule found a problem. **Incomplete** means
that a required test or check did not run. Both block the commit. Copied code is
only advice.

`[tool.code-checks]` in `pyproject.toml` lists the required test groups and the
optional tests.

A property test runs 20 examples. For an important algorithm or a numerical
calculation, add `@important_algorithm` from `tests/property_settings.py` to run
100.

To run one test file:

```bash
uv run pytest tests/test_highlight_extractor.py -x
```
