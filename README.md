# Dyno: a fair benchmark for local AI engines

[![Tests](https://github.com/IseetPanja212/local-engine-showdown/actions/workflows/tests.yml/badge.svg)](https://github.com/IseetPanja212/local-engine-showdown/actions/workflows/tests.yml)

A fair, repeatable benchmark for local AI engines. It sends the same prompts to LM Studio, Ollama, Magnitude or a llama.cpp server, and measures:

- **Writing speed:** tokens per second once the reply starts
- **Time to first token** for short, medium and long prompts, plus how fast each engine reads a long prompt
- **Warm-up time:** how long the first request takes, including loading the model
- **Peak video memory and RAM** while the test runs
- **Answer quality** on 25 questions (math, reasoning, facts, code and following instructions), each checked by a fixed rule

It writes a report you can open in any browser, plus CSV, JSON and Excel.

![Example report, made with fake servers for the screenshot](docs/example-report.png)

*The screenshot uses fake servers from the test suite, not real measurements.*

## Why I built it

New local engines make big speed claims. [Magnitude](https://github.com/magnitudedev/magnitude), for example, runs mixture-of-experts models bigger than your RAM by streaming experts from the SSD. Its published speeds come from its makers, and the benchmarks use 2-bit files without measuring whether answer quality holds up. Speed means little if the answers get worse, and a claim means little if nobody can repeat it. This tool tests both on your own hardware, with the same prompts for every engine.

It pairs with [Headroom](https://github.com/IseetPanja212/model-fit-planner), which estimates how a model should run before you download it. This tool measures what actually happens.

## Windows app

![Dyno for Windows: two speed dials for LM Studio and Ollama, memory and answer counters, and a chart of speed by prompt length](docs/desktop-app.png)

[Download Dyno.exe](https://github.com/IseetPanja212/local-engine-showdown/releases/latest/download/Dyno.exe). Start LM Studio's server, and Ollama, llama.cpp or Magnitude if you want to compare, with the same model loaded in each. Open the app, put up to four models on the bench (different engines, or different models in one engine), pick Quick or Full and press Start. Each one gets a dial that follows its replies live, and the dials rearrange to fit: one large, two side by side, three as two over one, four as a grid. Graphics memory shows as a fuel gauge. Every run is saved in Documents\Dyno with a full report you can open again later.

Speed in tokens per second means little to most people, so the **What it means** tab turns it into plain language:

- **Time you can feel:** how long a one-page answer and a ten-page report take, and how that compares with reading speed.
- **A verdict:** which one to use and by how much. When two results are closer than the normal wobble between runs, it says "too close to call" instead of picking one on noise.
- **By task:** chatting, long documents and code questions, each rated from instant to slow, or right and wrong.
- **Before you trust this:** a warning when the comparison isn't fair, such as one engine running a Q4 file and the other a Q8, a model that didn't fully fit in graphics memory, or another app holding memory during the test.
- **What to try next,** such as a smaller version of the model when it's slow or nearly fills your graphics memory, or opening [Headroom](https://iseetpanja212.github.io/model-fit-planner/) to see what else fits your card.

How it keeps the numbers honest:

- **New prompts every run.** Engines cache prompts they have just seen, so repeating one makes the first word look instant. Each run starts with a different line.
- **One model at a time.** Before testing a model, Dyno asks LM Studio (0.4 or later) and Ollama to unload the others on the bench, so each gets the whole graphics card.
- **Thinking counts as waiting.** A model that thinks for 20 seconds before answering is ranked on when the answer is ready, not on how fast it types.
- **No hidden delay on Windows.** It connects to `127.0.0.1`, because looking up `localhost` can add about two seconds to every request.
- **Stop means stop.** Pressing Stop ends the reply being written, not just the ones after it.

You don't need to install anything, Python included.

## Use it from Python

Python 3.10 or newer. No required packages. `pip install openpyxl psutil` adds Excel output and better memory readings on Windows and Mac.

```
python -m showdown detect
```
lists the engines running on your computer and the models each one has loaded. Then:

```
python -m showdown run --auto --model qwen3-30b
```
tests every engine it found, using the model whose name contains `qwen3-30b` on each. Or name them yourself:

```
python -m showdown run --target "LM Studio@qwen3-30b-a3b" --target "Ollama@qwen3:30b-a3b" --target "Magnitude@qwen3-30b-a3b"
```

| Option | What it does |
| --- | --- |
| `--runs N` | Runs per prompt size (default 3). The report uses the median. |
| `--max-tokens N` | Reply length for the speed test (default 256) |
| `--quick` | One run, short and medium prompts only |
| `--skip-quality` | Speed only |
| `--out FOLDER` | Where the report goes (default `showdown-results`) |

Known engines and their default addresses: LM Studio `localhost:1234`, Ollama `localhost:11434`, Magnitude `localhost:10100`, llama.cpp server `localhost:8080`. If yours runs elsewhere, use `Name=http://host:port/v1@model`.

## Making the comparison fair

- Test the **same model file** in each engine where you can. LM Studio and Magnitude both read GGUF files, so you can point them at the same download. Ollama keeps its own copies, so match the quantization.
- Load one model at a time and close other heavy apps. Peak memory is measured for the whole computer.
- Every request uses temperature 0 and a fixed seed, and the speed prompts are identical across engines.
- Speed is measured from the first token to the last, so prompt reading is reported separately and doesn't blur the writing speed.
- If an engine doesn't report token counts, the tool counts streamed pieces instead, which are usually one token each. The JSON results mark when that happened.

## How quality is scored

Every question has an answer a rule can check: a number, a single word, an exact string, a JSON shape, a word count. There's no AI judge, so the same answers always get the same score, and anyone can read `showdown/quality.py` to see what counts as right. Reasoning models' thinking is stripped before grading. The report shows every answer next to its pass or fail.

## Tests

```
python -m unittest discover -s tests -v
```

The tests start fake servers that stream at known speeds, with and without token counts, some giving right answers and some wrong ones wrapped in reasoning tags. They check that the measured speed and time to first token match what the servers were set to, that every question's rule accepts a right answer and rejects a wrong one, and that every report format is written correctly. They run on every push.

## License

MIT. Built by [Iseet Panja](https://www.linkedin.com/in/iseetpanja/).
