# Dyno: answers for the Microsoft Store form

Copy each answer into the matching box in Partner Center.

## Name
Reserved: **Dyno Bench**

## Pricing and availability
All markets, public, **Free**.

## Properties
- **Category:** Utilities & tools
- **Does it access, collect or transmit personal information?** Yes (it opens files that can contain it, even though it never sends them to you)
- **Privacy policy:** https://iseetpanja212.github.io/dyno/privacy.html
- **Website:** https://iseetpanja212.github.io/dyno/
- **Support contact:** iseetpanja.work@gmail.com
- **Uses live generative AI?** Yes

## Age ratings
Choose the utility or productivity type. No violence, no sexual content, no gambling, no purchases, no chat between users, no sharing of location. It does generate text with an AI model, so answer yes if asked about AI content.

## Packages
Upload `Dyno.msix`. Desktop only.

**Why it needs runFullTrust:**

> This is a standard desktop app (Win32, written in Python) packaged as MSIX, so it needs runFullTrust to start. It reads the graphics card and memory size, opens AI model files people already have, and talks to AI engines running on the same computer at localhost. It installs no drivers or services and never asks for administrator rights.

## Store listing (English, United States)
**Short description**

> Will that AI model run on your PC? Find out how fast before you download it, then test it for real.

**Description**

```
To test speed, Dyno needs an app that runs AI models on your computer, such as LM Studio, Ollama or llama.cpp, with a model downloaded. Predictions and the tour work without one.

Will that AI model run on your PC? Find out before you spend an evening downloading it.

First time here? A one-minute tour reads a sample result with you, then makes a prediction for your own computer.

Know before you download
Pick an AI model file, paste a Hugging Face link or type a model's size. Dyno works out if it fits your graphics card and memory, how fast it should write, and what to change if it doesn't fit.

Put them head to head
Line up to four models or engines side by side and press Start. A dial follows each one live.

Get a straight answer
Dyno says which one to use, how long a one-page answer or a ten-page report would take, and when the difference is too small to matter.

It gets better at your computer
Each test corrects the next prediction.

Tests use live generative AI: the model you chose answers 25 built-in questions, which Dyno checks against fixed answers. Its replies appear in the report. If one is harmful, press "Report a bad AI result" in the sidebar.

Predictions are estimates, given as a range. Results depend on your computer and what else is running. NVIDIA graphics cards are found automatically, and you can set others yourself.

Tests run on your computer. Dyno only goes online when you paste a Hugging Face link. No account, no server, no tracking.

The names of engines and models belong to their owners. Dyno is independent and isn't endorsed by them.
```

**Product features** (one per box)

- Know if an AI model fits your PC before you download it
- Get an honest speed range, not a best-case number
- Put up to four models or engines head to head
- Watch every run live on the dials
- Fast and wrong is still wrong: Dyno checks the answers too
- Get a straight answer on which one to use, in plain English
- Every test makes the next prediction better
- Paste a Hugging Face link and get an answer without the big download
- New here? A one-minute tour gets you going
- Private by design: tests run on your computer, with no account

**Search terms** (one per box)

- local AI
- AI benchmark
- LLM speed
- GPU memory
- AI model test
- GGUF
- VRAM

**Screenshots**, from `store/listing`, with captions

1. `1-predict.png`: Will it run, and how fast?
2. `2-first-tour.png`: New here? Learn it in a minute
3. `3-head-to-head.png`: A clear winner, in plain English (sample numbers)
4. `4-four-models.png`: Up to four, head to head (sample numbers)
5. `5-speed.png`: See who slows down on long prompts (sample numbers)

**Store logos:** `box-art-1080x1080.png`, `poster-720x1080.png`, `logo-300x300.png`

**Copyright:** Copyright 2026 Iseet Panja

## Notes for certification

> No sign-in needed. The first launch plays a five-second intro (press "Skip" to pass it), then offers a one-minute tour that works without an AI model: press "Show me" and follow the steps. It shows a sample result, then a real prediction for the test computer. The tour shows once and can be replayed from the sidebar. Predictions: choose Predict, open "Type the numbers instead", enter 8 and press Predict. Results: choose Test and press "See a sample result". Live test: install Ollama from ollama.com, run "ollama pull qwen3:8b", press "Look again", then "Start test". The app uses live generative AI from a model the user installs on their own computer. Users can report content with "Report a bad AI result" in the sidebar, which emails me.

