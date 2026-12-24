# Dyno: will this AI model run on your PC, and how fast?

[![Tests](https://github.com/IseetPanja212/dyno/actions/workflows/tests.yml/badge.svg)](https://github.com/IseetPanja212/dyno/actions/workflows/tests.yml)

Dyno predicts how a local AI model will run on your computer before you download it, tests how fast it really runs, and learns from each test so the next prediction is closer.

**[Try a prediction in your browser](https://iseetpanja212.github.io/dyno/)** or **[get the Windows app from the Microsoft Store](https://apps.microsoft.com/detail/9N5XXKQ1FF55)**.

The test is a fair, repeatable benchmark. It sends the same prompts to LM Studio, Ollama, Magnitude or a llama.cpp server, and measures:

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

It started as two tools. Headroom estimated how a model should run, and Dyno measured what actually happened. Together they can do something neither could alone: compare the two and correct the estimate.

## Predict, test, learn

![The Predict screen: a speed dial with the likely range lit up, a plain answer, and how much memory the model needs](docs/predict.png)

**Predict.** Pick a model already in LM Studio or Ollama, open a `.gguf` file, or paste a Hugging Face link. Dyno reads the first few megabytes of the file, enough to know every layer's size, and works out where the model would sit across your graphics card, memory and SSD. You get a straight answer ("Yes, with 1.3 GB of graphics memory to spare"), a likely speed range, and what to change if it doesn't fit.

**Test.** One click puts the model on the bench. Afterwards Dyno says what it guessed next to what happened. If the result is far too slow, it says so and points to the usual cause, such as GPU offload being turned down.

**Learn.** Published hardware speeds are only a starting point, so Dyno fits a small regression to your own tests:

```
log(measured / guessed) = a + b x (share of time spent off the graphics card) + c x log(GB read per token / 8)
```

It's Bayesian: it starts from "the guess is right" and moves only as far as your tests justify, so one odd run can't swing it. The range narrows as tests add up and is built to hold about 8 times in 10. On 750 unseen tests across 150 simulated computers, it held 80% of the time, and the learned guess beat the plain one 65% of the time. Real computers will vary. From three models on, Dyno hides each test, predicts it from the others and shows the average miss. If learning doesn't beat the plain guess, it isn't used. The code is in `showdown/learn.py`, with no libraries.

What it doesn't model: how fast prompts are read, SSDs slowing down when hot, and some engines' extra buffers. Graphics cards other than NVIDIA's have to be picked by hand.

Dyno only goes online when you check a Hugging Face link. Nothing about you or your files is sent.

## Windows app

![Dyno for Windows: two speed dials for LM Studio and Ollama, memory and answer counters, and a chart of speed by prompt length](docs/desktop-app.png)

**[Get Dyno from the Microsoft Store](https://apps.microsoft.com/detail/9N5XXKQ1FF55)**. It's free, and it's called Dyno Bench there. Start LM Studio's server, and Ollama, llama.cpp or Magnitude if you want to compare, with the same model loaded in each. Open the app, put up to four models on the bench (different engines, or different models in one engine), pick Quick or Full and press Start. Each one gets a dial that follows its replies live, and the dials rearrange to fit: one large, two side by side, three as two over one, four as a grid. Graphics memory shows as a fuel gauge. Every run is saved in Documents\Dyno with a full report you can open again later.

The first time you open it, a one-minute tour walks you through a sample result and a prediction for your computer. It shows once, and "Take the one-minute tour" in the sidebar brings it back.

Speed in tokens per second means little to most people, so the **What it means** tab turns it into plain language:

- **Time you can feel:** how long a one-page answer and a ten-page report take, and how that compares with reading speed.
- **A verdict:** which one to use and by how much. When two results are closer than the normal wobble between runs, it says "too close to call" instead of picking one on noise.
- **By task:** chatting, long documents and code questions, each rated from instant to slow, or right and wrong.
- **Before you trust this:** a warning when the comparison isn't fair, such as one engine running a Q4 file and the other a Q8, a model that didn't fully fit in graphics memory, or another app holding memory during the test.
- **What to try next,** such as a smaller version of the model when it's slow or nearly fills your graphics memory, or using Predict to see what else fits your card.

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

The prediction math exists twice, in JavaScript for the website and Python for the app. A shared set of 40 predictions keeps them identical, and file reading is checked against the official `gguf` package.

The tests also start fake servers that stream at known speeds, with and without token counts, some giving right answers and some wrong ones wrapped in reasoning tags. They check that the measured speed and time to first token match what the servers were set to, that every question's rule accepts a right answer and rejects a wrong one, and that every report format is written correctly. They run on every push.

## License

MIT. Built by [Iseet Panja](https://www.linkedin.com/in/iseetpanja/).
